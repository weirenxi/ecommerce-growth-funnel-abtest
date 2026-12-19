# -*- coding: utf-8 -*-
"""结账页实验、月度留存、分时热度、收益测算。"""

from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest


def load_raw_data(raw_dir: Path) -> dict[str, pd.DataFrame]:
    """从 data/raw/ 读取原始业务 CSV 文件，并统一清理 NULL 字符串与时间类型。"""
    sessions = pd.read_csv(
        raw_dir / "website_sessions.csv",
        keep_default_na=False,
    )
    for col in ["utm_source", "utm_campaign", "utm_content", "http_referer"]:
        sessions[col] = sessions[col].replace({"NULL": np.nan, "": np.nan})
    sessions["created_at"] = pd.to_datetime(sessions["created_at"])

    pageviews = pd.read_csv(raw_dir / "website_pageviews.csv")
    pageviews["created_at"] = pd.to_datetime(pageviews["created_at"])

    orders = pd.read_csv(raw_dir / "orders.csv")
    orders["created_at"] = pd.to_datetime(orders["created_at"])

    order_items = pd.read_csv(raw_dir / "order_items.csv")
    order_items["created_at"] = pd.to_datetime(order_items["created_at"])

    refunds = pd.read_csv(raw_dir / "order_item_refunds.csv")
    refunds["created_at"] = pd.to_datetime(refunds["created_at"])

    products = pd.read_csv(raw_dir / "products.csv")
    products["created_at"] = pd.to_datetime(products["created_at"])

    return {
        "sessions": sessions,
        "pageviews": pageviews,
        "orders": orders,
        "order_items": order_items,
        "refunds": refunds,
        "products": products,
    }


def analyze_billing_abtest(
    pageviews: pd.DataFrame,
    orders: pd.DataFrame,
    out_dir: Path,
) -> dict:
    """分析 /billing 与 /billing-2 并行测试期的转化率与单会话收入差异。"""
    # 锁定 2012-09-10 (/billing-2 上线) 至 2013-01-05 有效并发分流窗口
    test_pv = pageviews[
        (pageviews["website_pageview_id"] >= 53550)
        & (pageviews["created_at"] <= pd.Timestamp("2013-01-05 20:53:22"))
        & (pageviews["pageview_url"].isin(["/billing", "/billing-2"]))
    ][["website_session_id", "pageview_url"]].drop_duplicates()

    merged = test_pv.merge(
        orders[["website_session_id", "order_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )
    merged["has_order"] = merged["order_id"].notna().astype(int)
    merged["revenue_usd"] = merged["price_usd"].fillna(0.0)

    ctrl = merged[merged["pageview_url"] == "/billing"]
    trt = merged[merged["pageview_url"] == "/billing-2"]

    n_ctrl, n_trt = len(ctrl), len(trt)
    o_ctrl, o_trt = int(ctrl["has_order"].sum()), int(trt["has_order"].sum())
    cvr_ctrl, cvr_trt = o_ctrl / n_ctrl, o_trt / n_trt

    # SRM 分流均衡性卡方检验 (预期 50% vs 50%)
    srm_chi2, srm_p = stats.chisquare([n_ctrl, n_trt])

    # 结账转化率双比例 Z 检验与 95% 置信区间
    z_stat, p_cvr = proportions_ztest([o_trt, o_ctrl], [n_trt, n_ctrl])
    se_ctrl = np.sqrt(cvr_ctrl * (1 - cvr_ctrl) / n_ctrl)
    se_trt = np.sqrt(cvr_trt * (1 - cvr_trt) / n_trt)
    se_diff = np.sqrt(se_ctrl**2 + se_trt**2)
    cvr_diff = cvr_trt - cvr_ctrl
    ci_ctrl = 1.96 * se_ctrl
    ci_trt = 1.96 * se_trt
    ci_diff_low = cvr_diff - 1.96 * se_diff
    ci_diff_high = cvr_diff + 1.96 * se_diff

    # 单结账会话贡献收入 Welch t 检验与 95% 置信区间
    rps_ctrl = float(ctrl["revenue_usd"].mean())
    rps_trt = float(trt["revenue_usd"].mean())
    rps_diff = rps_trt - rps_ctrl
    t_stat, p_rps = stats.ttest_ind(
        trt["revenue_usd"], ctrl["revenue_usd"], equal_var=False
    )
    se_rps_diff = np.sqrt(
        trt["revenue_usd"].var(ddof=1) / n_trt
        + ctrl["revenue_usd"].var(ddof=1) / n_ctrl
    )
    rps_ci_low = rps_diff - 1.96 * se_rps_diff
    rps_ci_high = rps_diff + 1.96 * se_rps_diff

    summary_df = pd.DataFrame(
        [
            {
                "version": "/billing (对照组)",
                "billing_sessions": n_ctrl,
                "orders": o_ctrl,
                "checkout_cvr": round(cvr_ctrl, 6),
                "cvr_ci95_halfwidth": round(ci_ctrl, 6),
                "total_revenue_usd": round(float(ctrl["revenue_usd"].sum()), 2),
                "rev_per_billing_session_usd": round(rps_ctrl, 2),
                "srm_p_value": round(float(srm_p), 6),
                "cvr_diff_vs_ctrl": 0.0,
                "cvr_z_stat": np.nan,
                "cvr_p_value": np.nan,
                "rps_diff_usd": 0.0,
                "rps_p_value": np.nan,
            },
            {
                "version": "/billing-2 (实验组)",
                "billing_sessions": n_trt,
                "orders": o_trt,
                "checkout_cvr": round(cvr_trt, 6),
                "cvr_ci95_halfwidth": round(ci_trt, 6),
                "total_revenue_usd": round(float(trt["revenue_usd"].sum()), 2),
                "rev_per_billing_session_usd": round(rps_trt, 2),
                "srm_p_value": round(float(srm_p), 6),
                "cvr_diff_vs_ctrl": round(cvr_diff, 6),
                "cvr_z_stat": round(float(z_stat), 4),
                "cvr_p_value": float(p_cvr),
                "rps_diff_usd": round(rps_diff, 2),
                "rps_p_value": float(p_rps),
            },
        ]
    )
    summary_df.to_csv(
        out_dir / "billing_abtest_summary.csv", index=False, encoding="utf-8-sig"
    )

    return {
        "n_ctrl": n_ctrl,
        "n_trt": n_trt,
        "o_ctrl": o_ctrl,
        "o_trt": o_trt,
        "cvr_ctrl": cvr_ctrl,
        "cvr_trt": cvr_trt,
        "ci_ctrl": ci_ctrl,
        "ci_trt": ci_trt,
        "cvr_diff": cvr_diff,
        "ci_diff_low": ci_diff_low,
        "ci_diff_high": ci_diff_high,
        "z_stat": float(z_stat),
        "p_cvr": float(p_cvr),
        "rps_ctrl": rps_ctrl,
        "rps_trt": rps_trt,
        "rps_diff": rps_diff,
        "rps_ci_low": float(rps_ci_low),
        "rps_ci_high": float(rps_ci_high),
        "t_stat": float(t_stat),
        "p_rps": float(p_rps),
        "srm_chi2": float(srm_chi2),
        "srm_p": float(srm_p),
    }


def analyze_cohort_retention(
    sessions: pd.DataFrame,
    orders: pd.DataFrame,
    out_dir: Path,
) -> dict:
    """计算首访用户同期群留存矩阵 (2013-07 至 2014-09, M0-M6) 及全局复购指标。"""
    total_users = int(sessions["user_id"].nunique())
    repeat_visitors = int(
        sessions.loc[sessions["is_repeat_session"] == 1, "user_id"].nunique()
    )

    order_counts = orders.groupby("user_id")["order_id"].nunique()
    total_buyers = int(len(order_counts))
    repeat_buyers = int((order_counts >= 2).sum())

    # 提取每个用户的首次访问月份，并与所有活跃月份配对
    user_first = (
        sessions.groupby("user_id", as_index=False)["created_at"]
        .min()
        .rename(columns={"created_at": "first_at"})
    )
    user_first["cohort_year"] = user_first["first_at"].dt.year
    user_first["cohort_month_num"] = user_first["first_at"].dt.month
    user_first["cohort_label"] = user_first["first_at"].dt.strftime("%Y-%m")

    user_active = sessions[["user_id", "created_at"]].copy()
    user_active["active_year"] = user_active["created_at"].dt.year
    user_active["active_month_num"] = user_active["created_at"].dt.month
    user_active = user_active[
        ["user_id", "active_year", "active_month_num"]
    ].drop_duplicates()

    paired = user_active.merge(
        user_first[
            ["user_id", "cohort_year", "cohort_month_num", "cohort_label"]
        ],
        on="user_id",
        how="inner",
    )
    paired["month_offset"] = (
        (paired["active_year"] - paired["cohort_year"]) * 12
        + (paired["active_month_num"] - paired["cohort_month_num"])
    )

    # 锁定具备完整 M0-M6 观测窗口的主干同期群 (2013-07 至 2014-09)
    valid_cohorts = [
        f"{y}-{m:02d}"
        for y in (2013, 2014)
        for m in range(1, 13)
        if "2013-07" <= f"{y}-{m:02d}" <= "2014-09"
    ]
    sub = paired[
        paired["cohort_label"].isin(valid_cohorts)
        & paired["month_offset"].between(0, 6)
    ]

    counts = (
        sub.groupby(["cohort_label", "month_offset"])["user_id"]
        .nunique()
        .unstack(fill_value=0)
        .reindex(index=valid_cohorts, columns=range(0, 7), fill_value=0)
    )
    cohort_sizes = counts[0]
    retention_pct = counts.div(cohort_sizes, axis=0) * 100.0

    export_df = pd.DataFrame({"cohort_month": cohort_sizes.index})
    export_df["cohort_users"] = cohort_sizes.values
    for offset in range(0, 7):
        export_df[f"M{offset}_pct"] = retention_pct[offset].round(2).values
    export_df.to_csv(
        out_dir / "cohort_retention_matrix.csv", index=False, encoding="utf-8-sig"
    )

    return {
        "total_users": total_users,
        "repeat_visitors": repeat_visitors,
        "repeat_visitor_rate": repeat_visitors / total_users,
        "total_buyers": total_buyers,
        "repeat_buyers": repeat_buyers,
        "repeat_buyer_rate": repeat_buyers / total_buyers,
        "cohort_sizes": cohort_sizes,
        "retention_pct": retention_pct,
    }


def analyze_hourly_seasonality(sessions: pd.DataFrame) -> pd.DataFrame:
    """计算 2014 全年 7x24 小时维度的日均独立会话流量矩阵。"""
    s2014 = sessions[
        (sessions["created_at"] >= pd.Timestamp("2014-01-01"))
        & (sessions["created_at"] < pd.Timestamp("2015-01-01"))
    ].copy()
    s2014["date"] = s2014["created_at"].dt.date
    s2014["dow"] = s2014["created_at"].dt.day_of_week
    s2014["hour"] = s2014["created_at"].dt.hour

    daily_hourly = (
        s2014.groupby(["date", "dow", "hour"], as_index=False)["website_session_id"]
        .nunique()
        .rename(columns={"website_session_id": "sessions"})
    )
    matrix = (
        daily_hourly.groupby(["dow", "hour"])["sessions"]
        .mean()
        .unstack(fill_value=0.0)
        .reindex(index=range(0, 7), columns=range(0, 24), fill_value=0.0)
    )
    matrix.index = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    return matrix


def analyze_financial_impact_sizing(
    sessions: pd.DataFrame,
    pageviews: pd.DataFrame,
    orders: pd.DataFrame,
    order_items: pd.DataFrame,
    refunds: pd.DataFrame,
    products: pd.DataFrame,
    out_dir: Path,
) -> pd.DataFrame:
    """以 2014 年为基准，估算四项措施的年化毛利增量。"""
    start_14 = pd.Timestamp("2014-01-01")
    end_14 = pd.Timestamp("2015-01-01")

    s14 = sessions[
        (sessions["created_at"] >= start_14) & (sessions["created_at"] < end_14)
    ].copy()
    pv14 = pageviews[
        (pageviews["created_at"] >= start_14) & (pageviews["created_at"] < end_14)
    ].copy()
    o14 = orders[
        (orders["created_at"] >= start_14) & (orders["created_at"] < end_14)
    ].copy()
    oi14 = order_items[
        (order_items["created_at"] >= start_14) & (order_items["created_at"] < end_14)
    ].copy()
    r14 = refunds[
        (refunds["created_at"] >= start_14) & (refunds["created_at"] < end_14)
    ].copy()

    # 2014 整站基线客单价与毛利率
    total_rev_14 = float(o14["price_usd"].sum())
    total_cogs_14 = float(o14["cogs_usd"].sum())
    margin_pct_14 = (total_rev_14 - total_cogs_14) / total_rev_14
    aov_14 = float(o14["price_usd"].mean())

    # 措施 1: Gsearch Nonbrand 移动端体验与落地页转化追赶
    gs_nb = s14[
        (s14["utm_source"] == "gsearch") & (s14["utm_campaign"] == "nonbrand")
    ].merge(
        o14[["website_session_id", "order_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )
    desk = gs_nb[gs_nb["device_type"] == "desktop"]
    mob = gs_nb[gs_nb["device_type"] == "mobile"]
    cvr_desk = float(desk["order_id"].notna().mean())
    cvr_mob = float(mob["order_id"].notna().mean())
    mob_sessions = len(mob)
    mob_aov = float(mob.loc[mob["order_id"].notna(), "price_usd"].mean())
    gap_mob = cvr_desk - cvr_mob

    l1_cons = mob_sessions * (gap_mob * 0.20) * mob_aov * margin_pct_14
    l1_base = mob_sessions * (gap_mob * 0.35) * mob_aov * margin_pct_14
    l1_opt = mob_sessions * (gap_mob * 0.50) * mob_aov * margin_pct_14

    # 措施 2: 商品详情页 (PDP) 至购物车漏斗流失修复
    pdp_urls = [
        "/the-original-mr-fuzzy",
        "/the-forever-love-bear",
        "/the-birthday-sugar-panda",
        "/the-hudson-river-mini-bear",
    ]
    pdp_sess_ids = set(
        pv14.loc[pv14["pageview_url"].isin(pdp_urls), "website_session_id"]
    )
    cart_sess_ids = set(
        pv14.loc[pv14["pageview_url"] == "/cart", "website_session_id"]
    )
    pdp_to_cart_ids = pdp_sess_ids & cart_sess_ids
    cart_orders = o14[o14["website_session_id"].isin(pdp_to_cart_ids)]
    cart_to_order_cvr = len(cart_orders) / len(pdp_to_cart_ids)
    pdp_count = len(pdp_sess_ids)
    pdp_to_cart_rate = len(pdp_to_cart_ids) / pdp_count

    l2_cons = pdp_count * 0.020 * cart_to_order_cvr * aov_14 * margin_pct_14
    l2_base = pdp_count * 0.035 * cart_to_order_cvr * aov_14 * margin_pct_14
    l2_opt = pdp_count * 0.050 * cart_to_order_cvr * aov_14 * margin_pct_14

    # 退款减少额按等额毛利改善估算，未扣品控成本。
    panda_id = int(
        products.loc[
            products["product_name"].str.contains("Sugar Panda", case=False),
            "product_id",
        ].iloc[0]
    )
    panda_items = oi14[oi14["product_id"] == panda_id]
    panda_refunds = panda_items.merge(
        r14[["order_item_id", "refund_amount_usd"]],
        on="order_item_id",
        how="inner",
    )
    panda_refund_loss = float(panda_refunds["refund_amount_usd"].sum())
    panda_refund_rate = len(panda_refunds) / len(panda_items)

    l3_cons = panda_refund_loss * 0.25
    l3_base = panda_refund_loss * 0.40
    l3_opt = panda_refund_loss * 0.60

    # 措施 4: Paid Social 低单产流量预算再分配至高单产 Search 渠道
    social = s14[s14["utm_source"] == "socialbook"].merge(
        o14[["website_session_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )
    social_sessions = len(social)
    rps_social = float(social["price_usd"].fillna(0.0).mean())
    search_nb = s14[
        s14["utm_source"].isin(["gsearch", "bsearch"])
        & (s14["utm_campaign"] == "nonbrand")
    ].merge(
        o14[["website_session_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )
    rps_search = float(search_nb["price_usd"].fillna(0.0).mean())
    rps_uplift = rps_search - rps_social

    l4_cons = social_sessions * 0.30 * rps_uplift * margin_pct_14
    l4_base = social_sessions * 0.50 * rps_uplift * margin_pct_14
    l4_opt = social_sessions * 0.70 * rps_uplift * margin_pct_14

    rows = [
        {
            "priority": "P0",
            "lever_name": "Gsearch Nonbrand 移动端转化追赶",
            "baseline_metric": (
                f"移动端 {mob_sessions:,} 会话 | 转化率 {cvr_mob*100:.2f}% 对比桌面端 {cvr_desk*100:.2f}%"
            ),
            "assumption_base": f"缩小桌面与移动端 {gap_mob*100:.2f}个百分点差距的 20%/35%/50%",
            "conservative_net_margin_usd": round(l1_cons, 0),
            "base_net_margin_usd": round(l1_base, 0),
            "optimistic_net_margin_usd": round(l1_opt, 0),
        },
        {
            "priority": "P0",
            "lever_name": "PDP 至购物车漏斗优化",
            "baseline_metric": (
                f"PDP {pdp_count:,} 会话 | PDP→Cart {pdp_to_cart_rate*100:.2f}%"
            ),
            "assumption_base": "加购率提升 +2.0 / +3.5 / +5.0个百分点",
            "conservative_net_margin_usd": round(l2_cons, 0),
            "base_net_margin_usd": round(l2_base, 0),
            "optimistic_net_margin_usd": round(l2_opt, 0),
        },
        {
            "priority": "P1",
            "lever_name": "Paid Social 预算重配至 Search",
            "baseline_metric": (
                f"社媒 {social_sessions:,} 会话 | 单次访问营收 {rps_social:.2f}美元 对比搜索 {rps_search:.2f}美元"
            ),
            "assumption_base": "迁移 30%/50%/70% Social 预算至 Search",
            "conservative_net_margin_usd": round(l4_cons, 0),
            "base_net_margin_usd": round(l4_base, 0),
            "optimistic_net_margin_usd": round(l4_opt, 0),
        },
        {
            "priority": "P1",
            "lever_name": "生日糖果熊猫品控与退款率治理",
            "baseline_metric": (
                f"退款率 {panda_refund_rate*100:.2f}% | 2014 退款 {panda_refund_loss:,.0f}美元"
            ),
            "assumption_base": "压缩品控退款损失 25% / 40% / 60%",
            "conservative_net_margin_usd": round(l3_cons, 0),
            "base_net_margin_usd": round(l3_base, 0),
            "optimistic_net_margin_usd": round(l3_opt, 0),
        },
    ]

    sizing_df = pd.DataFrame(rows).sort_values(
        "base_net_margin_usd", ascending=False
    )
    total_row = pd.DataFrame(
        [
            {
                "priority": "TOTAL",
                "lever_name": "四项增长抓手年化增量净利润合计",
                "baseline_metric": (
                    f"2014 营收 {total_rev_14:,.0f}美元 | 毛利率 {margin_pct_14*100:.2f}%"
                ),
                "assumption_base": "保守 / 基准 / 乐观情景汇总",
                "conservative_net_margin_usd": sizing_df[
                    "conservative_net_margin_usd"
                ].sum(),
                "base_net_margin_usd": sizing_df["base_net_margin_usd"].sum(),
                "optimistic_net_margin_usd": sizing_df[
                    "optimistic_net_margin_usd"
                ].sum(),
            }
        ]
    )
    out_df = pd.concat([sizing_df, total_row], ignore_index=True)
    out_df.to_csv(
        out_dir / "business_impact_sizing.csv", index=False, encoding="utf-8-sig"
    )
    return out_df


def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    raw_dir = base_dir / "data" / "raw"
    out_dir = base_dir / "data" / "processed"
    out_dir.mkdir(parents=True, exist_ok=True)

    data = load_raw_data(raw_dir)

    ab_res = analyze_billing_abtest(
        data["pageviews"], data["orders"], out_dir
    )
    cohort_res = analyze_cohort_retention(
        data["sessions"], data["orders"], out_dir
    )
    hourly_df = analyze_hourly_seasonality(data["sessions"])
    sizing_df = analyze_financial_impact_sizing(
        data["sessions"],
        data["pageviews"],
        data["orders"],
        data["order_items"],
        data["refunds"],
        data["products"],
        out_dir,
    )


    # 同步将 3 张拓展分析结果表写入 Power BI 数据源工作簿
    xlsx_path = out_dir / "maven_bi_reporting_pack.xlsx"
    if xlsx_path.exists():
        billing_sheet = pd.read_csv(out_dir / "billing_abtest_summary.csv")
        cohort_sheet = pd.read_csv(out_dir / "cohort_retention_matrix.csv")
        sizing_sheet = sizing_df[sizing_df["priority"] != "TOTAL"].copy()
        with pd.ExcelWriter(
            xlsx_path, engine="openpyxl", mode="a", if_sheet_exists="replace"
        ) as writer:
            billing_sheet.to_excel(
                writer, sheet_name="billing_abtest_summary", index=False
            )
            cohort_sheet.to_excel(
                writer, sheet_name="cohort_retention_matrix", index=False
            )
            sizing_sheet.to_excel(
                writer, sheet_name="business_impact_sizing", index=False
            )
        print(f"[同步] 已追加 3 张拓展分析表至 Power BI 工作簿：{xlsx_path}")

    print("=== 1. Billing A/B Test (/billing vs /billing-2) ===")
    print(
        f"/billing  : {ab_res['o_ctrl']:,} / {ab_res['n_ctrl']:,} "
        f"({ab_res['cvr_ctrl']*100:.2f}%), RPS=${ab_res['rps_ctrl']:.2f}"
    )
    print(
        f"/billing-2: {ab_res['o_trt']:,} / {ab_res['n_trt']:,} "
        f"({ab_res['cvr_trt']*100:.2f}%), RPS=${ab_res['rps_trt']:.2f}"
    )
    print(
        f"Lift: +{ab_res['cvr_diff']*100:.2f}pp "
        f"(95% CI [{ab_res['ci_diff_low']*100:.2f}pp, {ab_res['ci_diff_high']*100:.2f}pp]), "
        f"z={ab_res['z_stat']:.2f}, p_cvr={ab_res['p_cvr']:.3e}"
    )
    print(
        f"RPS Lift: +${ab_res['rps_diff']:.2f} "
        f"(95% CI [${ab_res['rps_ci_low']:.2f}, ${ab_res['rps_ci_high']:.2f}]), "
        f"t={ab_res['t_stat']:.2f}, p_rps={ab_res['p_rps']:.3e}, "
        f"SRM p={ab_res['srm_p']:.4f}"
    )

    print("\n=== 2. Cohort & Repeat Summary ===")
    print(
        f"Users={cohort_res['total_users']:,}, "
        f"Repeat Visitors={cohort_res['repeat_visitors']:,} "
        f"({cohort_res['repeat_visitor_rate']*100:.2f}%)"
    )
    print(
        f"Buyers={cohort_res['total_buyers']:,}, "
        f"Repeat Buyers={cohort_res['repeat_buyers']:,} "
        f"({cohort_res['repeat_buyer_rate']*100:.2f}%)"
    )
    print(cohort_res["retention_pct"].round(2).to_string())

    print("\n=== 3. 2014 Business Impact Sizing (USD) ===")
    print(sizing_df.to_string(index=False))


if __name__ == "__main__":
    main()
