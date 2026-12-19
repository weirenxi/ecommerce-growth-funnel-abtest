# -*- coding: utf-8 -*-
"""搭配连带矩阵、上线前后对比。"""

from pathlib import Path

import openpyxl
from openpyxl.utils.dataframe import dataframe_to_rows
import pandas as pd
from scipy import stats
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

PRODUCT_SHORT = {
    1: "经典泰迪熊",
    2: "挚爱小熊",
    3: "生日糖果熊猫",
    4: "哈德逊迷你小熊",
}


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    orders = pd.read_csv(RAW_DIR / "orders.csv", parse_dates=["created_at"])
    order_items = pd.read_csv(RAW_DIR / "order_items.csv", parse_dates=["created_at"])
    refunds = pd.read_csv(RAW_DIR / "order_item_refunds.csv", parse_dates=["created_at"])
    products = pd.read_csv(RAW_DIR / "products.csv")
    sessions = pd.read_csv(RAW_DIR / "website_sessions.csv", parse_dates=["created_at"])
    pageviews = pd.read_csv(RAW_DIR / "website_pageviews.csv", parse_dates=["created_at"])

    # 1. 构建 4×4 交叉搭售连带矩阵
    prim_cnt = (
        orders.groupby("primary_product_id", as_index=False)["order_id"]
        .nunique()
        .rename(columns={"order_id": "primary_orders"})
    )
    cs_items = order_items[order_items["is_primary_item"] == 0].merge(
        orders[["order_id", "primary_product_id"]], on="order_id", how="inner"
    )
    cs_pairs = (
        cs_items.groupby(["primary_product_id", "product_id"], as_index=False)["order_id"]
        .nunique()
        .rename(columns={"product_id": "cross_sell_product_id", "order_id": "cross_sell_orders"})
    )

    grid = pd.MultiIndex.from_product(
        [[1, 2, 3, 4], [1, 2, 3, 4]],
        names=["primary_product_id", "cross_sell_product_id"],
    ).to_frame(index=False)
    matrix_df = (
        grid.merge(prim_cnt, on="primary_product_id", how="left")
        .merge(cs_pairs, on=["primary_product_id", "cross_sell_product_id"], how="left")
        .fillna({"cross_sell_orders": 0})
    )
    matrix_df["cross_sell_orders"] = matrix_df["cross_sell_orders"].astype(int)
    matrix_df["cross_sell_rate_pct"] = (
        matrix_df["cross_sell_orders"] * 100.0 / matrix_df["primary_orders"]
    ).round(2)
    matrix_df["primary_product_name"] = matrix_df["primary_product_id"].map(PRODUCT_SHORT)
    matrix_df["cross_sell_product_name"] = matrix_df["cross_sell_product_id"].map(PRODUCT_SHORT)
    matrix_df.to_csv(
        PROCESSED_DIR / "bi_cross_sell_matrix.csv", index=False, encoding="utf-8-sig"
    )

    # 2. 单件订单 vs 多件搭售订单经济效益对比
    oi_ref = order_items.merge(
        refunds[["order_item_id", "refund_amount_usd"]], on="order_item_id", how="left"
    )
    oi_ref["refund_amount_usd"] = oi_ref["refund_amount_usd"].fillna(0.0)
    ord_econ = oi_ref.groupby("order_id", as_index=False).agg(
        gross_rev=("price_usd", "sum"),
        refund_amt=("refund_amount_usd", "sum"),
        cogs=("cogs_usd", "sum"),
    )
    ord_econ = orders[["order_id", "items_purchased", "created_at"]].merge(
        ord_econ, on="order_id", how="inner"
    )
    ord_econ["net_margin"] = ord_econ["gross_rev"] - ord_econ["refund_amt"] - ord_econ["cogs"]
    ord_econ["is_multi"] = ord_econ["items_purchased"] > 1

    single_m = ord_econ[~ord_econ["is_multi"]]
    multi_m = ord_econ[ord_econ["is_multi"]]
    _, p_aov = stats.ttest_ind(multi_m["gross_rev"], single_m["gross_rev"], equal_var=False)
    _, p_margin = stats.ttest_ind(multi_m["net_margin"], single_m["net_margin"], equal_var=False)

    # 3. 2013-09-25 购物车交叉搭售功能上线前后 30 天对比
    cart_sessions = pageviews.loc[pageviews["pageview_url"] == "/cart", ["website_session_id", "created_at"]].drop_duplicates("website_session_id")
    pre_start, pre_end = pd.Timestamp("2013-08-25"), pd.Timestamp("2013-09-25")
    post_start, post_end = pd.Timestamp("2013-09-25"), pd.Timestamp("2013-10-26")

    rollout_rows = []
    for label, s_dt, e_dt in [
        ("Pre_Cart_CrossSell (2013-08-25~09-24)", pre_start, pre_end),
        ("Post_Cart_CrossSell (2013-09-25~10-25)", post_start, post_end),
    ]:
        c_sess = cart_sessions[(cart_sessions["created_at"] >= s_dt) & (cart_sessions["created_at"] < e_dt)]
        o_sub = orders[orders["website_session_id"].isin(c_sess["website_session_id"])]
        cart_n = len(c_sess)
        ord_n = len(o_sub)
        rollout_rows.append(
            {
                "period": label,
                "cart_sessions": cart_n,
                "orders": ord_n,
                "cart_to_order_pct": round(ord_n * 100.0 / cart_n, 2),
                "multi_item_order_pct": round((o_sub["items_purchased"] > 1).mean() * 100.0, 2),
                "avg_items_per_order": round(o_sub["items_purchased"].mean(), 3),
                "avg_order_value_usd": round(o_sub["price_usd"].mean(), 2),
                "rev_per_cart_session_usd": round(o_sub["price_usd"].sum() / cart_n, 2),
            }
        )
    rollout_df = pd.DataFrame(rollout_rows)
    rollout_df.to_csv(
        PROCESSED_DIR / "bi_cross_sell_rollout.csv", index=False, encoding="utf-8-sig"
    )

    print("=== 单件 vs 多件搭售经济对比 ===")
    print(
        f"单件订单={len(single_m):,}单, AOV=${single_m['gross_rev'].mean():.2f}, "
        f"单均净利=${single_m['net_margin'].mean():.2f}"
    )
    print(
        f"多件搭售={len(multi_m):,}单 ({len(multi_m)*100/len(ord_econ):.2f}%), "
        f"AOV=${multi_m['gross_rev'].mean():.2f} (p={p_aov:.2e}), "
        f"单均净利=${multi_m['net_margin'].mean():.2f} (p={p_margin:.2e})"
    )
    print("\n=== 2013-09-25 购物车交叉搭售上线前后对比 ===")
    print(rollout_df.to_string(index=False))

    # 4. 季度产品矩阵扩张趋势（衡量新品上线是否扩大整体篮子深度）
    oi_prod = order_items.merge(
        orders[["order_id", "created_at", "items_purchased"]], on="order_id", how="inner", suffixes=("_item", "")
    )
    oi_prod["yq"] = oi_prod["created_at"].dt.to_period("Q").astype(str)
    q_rev = (
        oi_prod.pivot_table(
            index="yq", columns="product_id", values="price_usd", aggfunc="sum", fill_value=0.0
        )
        .reset_index()
        .sort_values("yq")
    )
    q_ord = (
        orders.assign(yq=orders["created_at"].dt.to_period("Q").astype(str))
        .groupby("yq", as_index=False)
        .agg(orders=("order_id", "count"), items_per_order=("items_purchased", "mean"), aov=("price_usd", "mean"))
    )
    q_all = q_rev.merge(q_ord, on="yq", how="inner")

    # 6. 计算分端渠道竞价效率与桌面端落地页实验统计检验功效（Power）
    sess_ord = sessions.merge(
        orders[["website_session_id", "order_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )
    bid_df = (
        sess_ord[
            (sess_ord["utm_campaign"] == "nonbrand")
            & (sess_ord["utm_source"].isin(["gsearch", "bsearch"]))
        ]
        .groupby(["utm_source", "device_type"], as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            orders=("order_id", "count"),
            revenue_usd=("price_usd", "sum"),
        )
    )
    bid_df["cvr_pct"] = (bid_df["orders"] * 100.0 / bid_df["sessions"]).round(2)
    bid_df["rps_usd"] = (bid_df["revenue_usd"] / bid_df["sessions"]).round(2)
    bid_df.to_csv(
        PROCESSED_DIR / "bi_channel_bid_efficiency.csv", index=False, encoding="utf-8-sig"
    )
    print("\n=== 非品牌搜索分设备出价效率对比 ===")
    print(bid_df.to_string(index=False))

    ab_path = PROCESSED_DIR / "abtest_summary.csv"
    if ab_path.exists():
        ab_df = pd.read_csv(ab_path)
        d_row = ab_df[
            ab_df["segment"].astype(str).str.contains("Desktop", case=False, na=False)
            & ab_df["metric_name"].astype(str).str.contains("Bounce|跳出", case=False, na=False)
        ]
        if not d_row.empty:
            r0 = d_row.iloc[0]
            p_c = float(r0["control_value"]) / (100.0 if r0["control_value"] > 1 else 1.0)
            p_t = float(r0["treatment_value"]) / (100.0 if r0["treatment_value"] > 1 else 1.0)
            n_c, n_t = int(r0["control_n"]), int(r0["treatment_n"])
            es = proportion_effectsize(p_t, p_c)
            pwr = NormalIndPower().power(effect_size=abs(es), nobs1=n_c, ratio=n_t / n_c, alpha=0.05)
            print(f"\n[统计功效检验] 桌面端 /home vs /lander-1 跳出率下降检验效能 Power = {pwr:.4f} (n={n_c:,}+{n_t:,})")

    # 7. 将交叉搭售汇总表回写至 maven_bi_reporting_pack.xlsx，同步至 Power BI 数据源
    xlsx_path = PROCESSED_DIR / "maven_bi_reporting_pack.xlsx"
    if xlsx_path.exists():
        wb = openpyxl.load_workbook(xlsx_path)
        for sname, df_s in [
            ("bi_cross_sell_matrix", matrix_df),
            ("bi_cross_sell_rollout", rollout_df),
        ]:
            if sname in wb.sheetnames:
                del wb[sname]
            ws = wb.create_sheet(title=sname)
            for row in dataframe_to_rows(df_s, index=False, header=True):
                ws.append(row)
        wb.save(xlsx_path)
        print(f"[同步] 已写入 bi_cross_sell_matrix & bi_cross_sell_rollout 至 {xlsx_path.name} (Sheets={len(wb.sheetnames)})")


if __name__ == "__main__":
    main()
