# -*- coding: utf-8 -*-
"""核心宽表导出、基础 Excel 工作簿。"""

from pathlib import Path

import numpy as np
import pandas as pd


project_root = Path(__file__).resolve().parent.parent
raw_dir = project_root / "data" / "raw"
processed_dir = project_root / "data" / "processed"

processed_dir.mkdir(parents=True, exist_ok=True)


# 二、数据清洗与标准渠道归因（严格对齐 SQL 口径）
def load_and_clean_tables() -> dict[str, pd.DataFrame]:
    """读取 6 张原始 CSV 并执行字符串 'NULL' 清洗与七大渠道映射。"""
    products = pd.read_csv(raw_dir / "products.csv")
    sessions = pd.read_csv(raw_dir / "website_sessions.csv", keep_default_na=False)
    pageviews = pd.read_csv(raw_dir / "website_pageviews.csv")
    orders = pd.read_csv(raw_dir / "orders.csv")
    order_items = pd.read_csv(raw_dir / "order_items.csv")
    refunds = pd.read_csv(raw_dir / "order_item_refunds.csv")

    # 1. 将字符串 'NULL' 统一转换为标准缺失值 NaN
    for col in ["utm_source", "utm_campaign", "utm_content", "http_referer"]:
        sessions[col] = sessions[col].replace("NULL", np.nan)

    # 2. 按标准化规则映射英文与中文渠道分组
    src = sessions["utm_source"]
    camp = sessions["utm_campaign"]
    ref = sessions["http_referer"]

    conditions = [
        (src == "gsearch") & (camp == "nonbrand"),
        (src == "bsearch") & (camp == "nonbrand"),
        (src == "gsearch") & (camp == "brand"),
        (src == "bsearch") & (camp == "brand"),
        (src == "socialbook"),
        src.isna() & ref.notna(),
        src.isna() & ref.isna(),
    ]
    en_choices = [
        "gsearch_nonbrand",
        "bsearch_nonbrand",
        "gsearch_brand",
        "bsearch_brand",
        "paid_social",
        "organic_search",
        "direct_type_in",
    ]
    cn_choices = [
        "付费搜索-GSearch非品牌",
        "付费搜索-BSearch非品牌",
        "付费搜索-GSearch品牌",
        "付费搜索-BSearch品牌",
        "付费社媒-SocialBook",
        "自然搜索",
        "直接访问",
    ]

    sessions["channel_group"] = np.select(conditions, en_choices, default="other")
    sessions["channel_group_cn"] = np.select(conditions, cn_choices, default="其他")
    sessions["is_paid_channel"] = src.notna().astype(int)
    sessions["created_dt"] = pd.to_datetime(sessions["created_at"])
    sessions["session_date"] = sessions["created_dt"].dt.date
    sessions["year_month_str"] = sessions["created_dt"].dt.strftime("%Y-%m")

    return {
        "products": products,
        "sessions": sessions,
        "pageviews": pageviews,
        "orders": orders,
        "order_items": order_items,
        "refunds": refunds,
    }


# 三、构建 5 张 Power BI 星型模型汇总表并导出 CSV + Excel 报表包
def build_and_export_bi_tables(tables: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """生成日历维度表及 4 张核心事实宽表，导出为 CSV 与 Excel 多工作表报表包。"""
    products = tables["products"]
    sessions = tables["sessions"]
    pageviews = tables["pageviews"]
    orders = tables["orders"]
    order_items = tables["order_items"]
    refunds = tables["refunds"]

    # 1. 日历维度表（覆盖 2012-03-19 至 2015-03-19 全周期）
    date_range = pd.date_range(
        start=sessions["created_dt"].min().normalize(),
        end=sessions["created_dt"].max().normalize(),
        freq="D",
    )
    bi_dim_date = pd.DataFrame(
        {
            "date_key": date_range.date,
            "year_num": date_range.year,
            "quarter_num": date_range.quarter,
            "year_quarter": [f"{d.year}-Q{d.quarter}" for d in date_range],
            "month_num": date_range.month,
            "year_month_str": date_range.strftime("%Y-%m"),
            "week_of_year": date_range.isocalendar().week.astype(int),
            "day_of_week": date_range.day_of_week + 1,
            "is_weekend": (date_range.day_of_week >= 5).astype(int),
        }
    )

    # 2. 经营总览与渠道营销日汇总表（对应视图 vw_bi_daily_overview）
    sess_orders = sessions.merge(
        orders[["website_session_id", "order_id", "price_usd", "cogs_usd"]],
        on="website_session_id",
        how="left",
    )
    sess_orders["gross_margin_usd"] = sess_orders["price_usd"] - sess_orders["cogs_usd"]

    bi_daily_overview = (
        sess_orders.groupby(
            [
                "session_date",
                "year_month_str",
                "channel_group",
                "channel_group_cn",
                "is_paid_channel",
                "device_type",
                "is_repeat_session",
            ],
            as_index=False,
        )
        .agg(
            sessions=("website_session_id", "nunique"),
            unique_users=("user_id", "nunique"),
            orders=("order_id", "nunique"),
            gross_revenue_usd=("price_usd", "sum"),
            cogs_usd=("cogs_usd", "sum"),
            gross_margin_usd=("gross_margin_usd", "sum"),
        )
    )
    for col in ["gross_revenue_usd", "cogs_usd", "gross_margin_usd"]:
        bi_daily_overview[col] = bi_daily_overview[col].fillna(0.0).round(2)

    # 3. 网站 7 步漏斗日汇总表（对应视图 vw_bi_funnel_daily）
    land_urls = {"/home", "/lander-1", "/lander-2", "/lander-3", "/lander-4", "/lander-5"}
    pdp_urls = {
        "/the-original-mr-fuzzy",
        "/the-forever-love-bear",
        "/the-birthday-sugar-panda",
        "/the-hudson-river-mini-bear",
    }
    bill_urls = {"/billing", "/billing-2"}

    pv_work = pageviews[["website_session_id", "pageview_url"]].copy()
    pv_work["s1_landing"] = pv_work["pageview_url"].isin(land_urls).astype(int)
    pv_work["s2_products"] = (pv_work["pageview_url"] == "/products").astype(int)
    pv_work["s3_pdp"] = pv_work["pageview_url"].isin(pdp_urls).astype(int)
    pv_work["s4_cart"] = (pv_work["pageview_url"] == "/cart").astype(int)
    pv_work["s5_shipping"] = (pv_work["pageview_url"] == "/shipping").astype(int)
    pv_work["s6_billing"] = pv_work["pageview_url"].isin(bill_urls).astype(int)
    pv_work["s7_order"] = (pv_work["pageview_url"] == "/thank-you-for-your-order").astype(int)
    pv_work["pv_cnt"] = 1

    pv_sess = pv_work.groupby("website_session_id", as_index=False).agg(
        s1_landing=("s1_landing", "max"),
        s2_products=("s2_products", "max"),
        s3_pdp=("s3_pdp", "max"),
        s4_cart=("s4_cart", "max"),
        s5_shipping=("s5_shipping", "max"),
        s6_billing=("s6_billing", "max"),
        s7_order=("s7_order", "max"),
        pv_cnt=("pv_cnt", "sum"),
    )
    pv_sess["bounced_sessions"] = (pv_sess["pv_cnt"] == 1).astype(int)

    sess_funnel = sessions[
        ["website_session_id", "session_date", "year_month_str", "channel_group_cn", "device_type"]
    ].merge(pv_sess, on="website_session_id", how="inner")

    bi_funnel_daily = (
        sess_funnel.groupby(
            ["session_date", "year_month_str", "channel_group_cn", "device_type"],
            as_index=False,
        )
        .agg(
            s1_landing=("s1_landing", "sum"),
            s2_products=("s2_products", "sum"),
            s3_pdp=("s3_pdp", "sum"),
            s4_cart=("s4_cart", "sum"),
            s5_shipping=("s5_shipping", "sum"),
            s6_billing=("s6_billing", "sum"),
            s7_order=("s7_order", "sum"),
            bounced_sessions=("bounced_sessions", "sum"),
        )
    )

    # 3b. 逆透视 7 步漏斗长表（供 Power BI 原生漏斗图按日期/渠道/设备动态筛选）
    funnel_step_map = [
        ("s1_landing", 1, "1_落地页进站"),
        ("s2_products", 2, "2_商品列表页"),
        ("s3_pdp", 3, "3_商品详情页"),
        ("s4_cart", 4, "4_购物车页"),
        ("s5_shipping", 5, "5_配送信息页"),
        ("s6_billing", 6, "6_支付结算页"),
        ("s7_order", 7, "7_下单成功页"),
    ]
    step_frames = []
    for col_key, s_no, s_name in funnel_step_map:
        sub_step = bi_funnel_daily.loc[
            bi_funnel_daily[col_key] > 0,
            ["session_date", "year_month_str", "channel_group_cn", "device_type", col_key],
        ].rename(columns={col_key: "sessions"})
        sub_step["step_no"] = s_no
        sub_step["step_name"] = s_name
        step_frames.append(sub_step)
    bi_funnel_steps = pd.concat(step_frames, ignore_index=True)[
        ["session_date", "year_month_str", "channel_group_cn", "device_type", "step_no", "step_name", "sessions"]
    ]

    # 4. 单品销售与退款日汇总表（对应视图 vw_bi_product_daily）
    oi_full = order_items.merge(products[["product_id", "product_name"]], on="product_id", how="inner")
    oi_full = oi_full.merge(
        refunds[["order_item_id", "order_item_refund_id", "refund_amount_usd"]],
        on="order_item_id",
        how="left",
    )
    oi_dt = pd.to_datetime(oi_full["created_at"])
    oi_full["order_date"] = oi_dt.dt.date
    oi_full["year_month_str"] = oi_dt.dt.strftime("%Y-%m")
    oi_full["primary_item_flag"] = (oi_full["is_primary_item"] == 1).astype(int)
    oi_full["cross_item_flag"] = (oi_full["is_primary_item"] == 0).astype(int)
    oi_full["refund_flag"] = oi_full["order_item_refund_id"].notna().astype(int)
    oi_full["refund_amount_usd"] = oi_full["refund_amount_usd"].fillna(0.0)

    bi_product_daily = (
        oi_full.groupby(["order_date", "year_month_str", "product_id", "product_name"], as_index=False)
        .agg(
            items_sold=("order_item_id", "nunique"),
            primary_items=("primary_item_flag", "sum"),
            cross_sell_items=("cross_item_flag", "sum"),
            items_refunded=("refund_flag", "sum"),
            gross_revenue_usd=("price_usd", "sum"),
            refund_amount_usd=("refund_amount_usd", "sum"),
            cogs_usd=("cogs_usd", "sum"),
        )
    )
    bi_product_daily["net_revenue_usd"] = (
        bi_product_daily["gross_revenue_usd"] - bi_product_daily["refund_amount_usd"]
    ).round(2)
    bi_product_daily["net_margin_usd"] = (
        bi_product_daily["net_revenue_usd"] - bi_product_daily["cogs_usd"]
    ).round(2)
    for col in ["gross_revenue_usd", "refund_amount_usd", "cogs_usd"]:
        bi_product_daily[col] = bi_product_daily[col].round(2)

    # 5. 用户复购生命周期表（全量明细 CSV + 月度群体汇总 Sheet）
    bi_user_repeat = (
        sess_orders.groupby("user_id", as_index=False)
        .agg(
            first_session_date=("session_date", "min"),
            first_year_month=("year_month_str", "min"),
            total_sessions=("website_session_id", "nunique"),
            repeat_sessions=("is_repeat_session", "sum"),
            total_orders=("order_id", "nunique"),
            lifetime_revenue_usd=("price_usd", "sum"),
        )
    )
    bi_user_repeat["is_repeat_visitor"] = (bi_user_repeat["total_sessions"] > 1).astype(int)
    bi_user_repeat["is_repeat_buyer"] = (bi_user_repeat["total_orders"] > 1).astype(int)
    bi_user_repeat["lifetime_revenue_usd"] = bi_user_repeat["lifetime_revenue_usd"].fillna(0.0).round(2)

    bi_user_cohort = (
        bi_user_repeat.groupby("first_year_month", as_index=False)
        .agg(
            new_users=("user_id", "nunique"),
            repeat_visitors=("is_repeat_visitor", "sum"),
            repeat_buyers=("is_repeat_buyer", "sum"),
            total_orders=("total_orders", "sum"),
            cohort_revenue_usd=("lifetime_revenue_usd", "sum"),
        )
    )

    # 导出 BI CSV 至 data/processed/
    csv_exports = {
        "bi_dim_date.csv": bi_dim_date,
        "bi_daily_overview.csv": bi_daily_overview,
        "bi_funnel_daily.csv": bi_funnel_daily,
        "bi_funnel_steps.csv": bi_funnel_steps,
        "bi_product_daily.csv": bi_product_daily,
        "bi_user_repeat.csv": bi_user_repeat,
    }
    for fname, df_out in csv_exports.items():
        df_out.to_csv(processed_dir / fname, index=False, encoding="utf-8-sig")

    abtest_csv_path = processed_dir / "abtest_summary.csv"
    abtest_summary = pd.read_csv(abtest_csv_path) if abtest_csv_path.exists() else pd.DataFrame()

    # Excel 工作簿同时作为 Power BI 数据源。
    xlsx_path = processed_dir / "maven_bi_reporting_pack.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        bi_dim_date.to_excel(writer, sheet_name="bi_dim_date", index=False)
        bi_daily_overview.to_excel(writer, sheet_name="bi_daily_overview", index=False)
        bi_funnel_daily.to_excel(writer, sheet_name="bi_funnel_daily", index=False)
        bi_funnel_steps.to_excel(writer, sheet_name="bi_funnel_steps", index=False)
        bi_product_daily.to_excel(writer, sheet_name="bi_product_daily", index=False)
        bi_user_cohort.to_excel(writer, sheet_name="bi_user_cohort", index=False)
        if not abtest_summary.empty:
            abtest_summary.to_excel(writer, sheet_name="abtest_summary", index=False)

    print(f"[导出] 已生成 6 份 BI CSV 及 7 工作表 Excel 报表包：{xlsx_path}")
    return {
        "bi_daily_overview": bi_daily_overview,
        "bi_funnel_daily": bi_funnel_daily,
        "bi_product_daily": bi_product_daily,
        "bi_user_repeat": bi_user_repeat,
    }


# 七、主执行入口
def main() -> None:
    tables = load_and_clean_tables()
    bi_tables = build_and_export_bi_tables(tables)


if __name__ == "__main__":
    main()
