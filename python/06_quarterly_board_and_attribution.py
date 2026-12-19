# -*- coding: utf-8 -*-
"""十三季度轨迹、首末归因差值、回访分布。"""

from pathlib import Path
import numpy as np
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
XLSX_PATH = OUT_DIR / "maven_bi_reporting_pack.xlsx"

CHANNEL_CN_MAP = {
    "gsearch_nonbrand": "GSearch 非品牌",
    "bsearch_nonbrand": "BSearch 非品牌",
    "paid_brand_search": "付费品牌词搜索",
    "organic_search": "自然搜索",
    "direct_type_in": "直接访问",
    "paid_social": "付费社媒",
}


def map_standard_channel(df: pd.DataFrame) -> np.ndarray:
    """修复字符串 'NULL' 后映射六大标准流量渠道。"""
    src = df["utm_source"].fillna("").astype(str).str.strip().replace("NULL", "")
    cmp = df["utm_campaign"].fillna("").astype(str).str.strip().replace("NULL", "")
    ref = df["http_referer"].fillna("").astype(str).str.strip().replace("NULL", "")
    conds = [
        (src == "gsearch") & (cmp == "nonbrand"),
        (src == "bsearch") & (cmp == "nonbrand"),
        (cmp == "brand"),
        (src == "socialbook"),
        (src == "") & (ref != ""),
        (src == "") & (ref == ""),
    ]
    choices = [
        "gsearch_nonbrand",
        "bsearch_nonbrand",
        "paid_brand_search",
        "paid_social",
        "organic_search",
        "direct_type_in",
    ]
    return np.select(conds, choices, default="other")


def compute_quarterly_and_attribution():
    """基于原始会话与订单表计算季度趋势、多触点归因与回访间隔分布。"""
    sess = pd.read_csv(RAW_DIR / "website_sessions.csv", parse_dates=["created_at"])
    orders = pd.read_csv(RAW_DIR / "orders.csv", parse_dates=["created_at"])

    sess["channel_group"] = map_standard_channel(sess)
    sess["channel_group_cn"] = sess["channel_group"].map(CHANNEL_CN_MAP).fillna("其他")
    sess["year_quarter"] = sess["created_at"].dt.to_period("Q").astype(str)

    merged = sess.merge(
        orders[["website_session_id", "order_id", "price_usd", "cogs_usd"]],
        on="website_session_id",
        how="left",
    )
    merged["is_order"] = merged["order_id"].notna().astype(int)
    merged["rev_usd"] = merged["price_usd"].fillna(0.0)
    merged["margin_usd"] = (merged["price_usd"] - merged["cogs_usd"]).fillna(0.0)
    merged["is_paid_nonbrand"] = merged["channel_group"].isin(
        ["gsearch_nonbrand", "bsearch_nonbrand", "paid_social"]
    ).astype(int)
    merged["is_owned_brand"] = merged["channel_group"].isin(
        ["organic_search", "direct_type_in", "paid_brand_search"]
    ).astype(int)

    # 1. 13 个季度经营增长与自有流量占比
    q_df = (
        merged.groupby("year_quarter", as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            orders=("is_order", "sum"),
            revenue_usd=("rev_usd", "sum"),
            margin_usd=("margin_usd", "sum"),
            paid_nonbrand_sessions=("is_paid_nonbrand", "sum"),
            owned_brand_sessions=("is_owned_brand", "sum"),
        )
        .sort_values("year_quarter")
        .reset_index(drop=True)
    )
    q_df["revenue_usd"] = q_df["revenue_usd"].round(2)
    q_df["margin_usd"] = q_df["margin_usd"].round(2)
    q_df["cvr_pct"] = (q_df["orders"] / q_df["sessions"] * 100.0).round(2)
    q_df["rps_usd"] = (q_df["revenue_usd"] / q_df["sessions"]).round(2)
    q_df["aov_usd"] = (q_df["revenue_usd"] / q_df["orders"]).round(2)
    q_df["paid_nonbrand_share_pct"] = (
        q_df["paid_nonbrand_sessions"] / q_df["sessions"] * 100.0
    ).round(2)
    q_df["owned_brand_share_pct"] = (
        q_df["owned_brand_sessions"] / q_df["sessions"] * 100.0
    ).round(2)

    # 2. First-Touch vs Last-Touch 归因偏差
    sess_sorted = sess.sort_values(["user_id", "created_at", "website_session_id"]).copy()
    first_touch = (
        sess_sorted.groupby("user_id", as_index=False)
        .first()[["user_id", "channel_group"]]
        .rename(columns={"channel_group": "first_touch_channel"})
    )
    ord_attr = (
        merged[merged["is_order"] == 1][["order_id", "user_id", "channel_group", "rev_usd"]]
        .rename(columns={"channel_group": "last_touch_channel"})
        .merge(first_touch, on="user_id", how="left")
    )
    ft = (
        ord_attr.groupby("first_touch_channel", as_index=False)
        .agg(first_touch_orders=("order_id", "count"), first_touch_rev_usd=("rev_usd", "sum"))
        .rename(columns={"first_touch_channel": "channel_group"})
    )
    lt = (
        ord_attr.groupby("last_touch_channel", as_index=False)
        .agg(last_touch_orders=("order_id", "count"), last_touch_rev_usd=("rev_usd", "sum"))
        .rename(columns={"last_touch_channel": "channel_group"})
    )
    attr_df = ft.merge(lt, on="channel_group", how="outer").fillna(0)
    attr_df["channel_group_cn"] = attr_df["channel_group"].map(CHANNEL_CN_MAP).fillna("其他")
    attr_df["first_touch_orders"] = attr_df["first_touch_orders"].astype(int)
    attr_df["last_touch_orders"] = attr_df["last_touch_orders"].astype(int)
    attr_df["first_touch_rev_usd"] = attr_df["first_touch_rev_usd"].round(2)
    attr_df["last_touch_rev_usd"] = attr_df["last_touch_rev_usd"].round(2)
    attr_df["order_diff_lt_minus_ft"] = attr_df["last_touch_orders"] - attr_df["first_touch_orders"]
    attr_df["rev_diff_lt_minus_ft"] = (
        attr_df["last_touch_rev_usd"] - attr_df["first_touch_rev_usd"]
    ).round(2)
    attr_df["pct_shift"] = (
        attr_df["order_diff_lt_minus_ft"] / attr_df["first_touch_orders"].replace(0, np.nan) * 100.0
    ).round(2)
    attr_df = attr_df.sort_values("order_diff_lt_minus_ft").reset_index(drop=True)

    # 3. 新访 vs 回访效率 + 二次回访间隔天数
    sess_sorted["rn"] = sess_sorted.groupby("user_id").cumcount() + 1
    s1 = sess_sorted[sess_sorted["rn"] == 1][["user_id", "created_at"]].rename(columns={"created_at": "t1"})
    s2 = sess_sorted[sess_sorted["rn"] == 2][["user_id", "created_at"]].rename(columns={"created_at": "t2"})
    rep = s1.merge(s2, on="user_id", how="inner")
    rep["days_to_repeat"] = (rep["t2"] - rep["t1"]).dt.total_seconds() / 86400.0

    nr_df = (
        merged.groupby("is_repeat_session", as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            orders=("is_order", "sum"),
            revenue_usd=("rev_usd", "sum"),
        )
    )
    nr_df["session_type"] = np.where(nr_df["is_repeat_session"] == 0, "首次访问会话", "回访会话")
    nr_df["cvr_pct"] = (nr_df["orders"] / nr_df["sessions"] * 100.0).round(2)
    nr_df["rps_usd"] = (nr_df["revenue_usd"] / nr_df["sessions"]).round(2)
    nr_df["repeat_users_total"] = len(rep)
    nr_df["mean_days_to_repeat"] = round(float(rep["days_to_repeat"].mean()), 2)
    nr_df["median_days_to_repeat"] = round(float(rep["days_to_repeat"].median()), 2)
    nr_df["p25_days_to_repeat"] = round(float(rep["days_to_repeat"].quantile(0.25)), 2)
    nr_df["p75_days_to_repeat"] = round(float(rep["days_to_repeat"].quantile(0.75)), 2)
    nr_df["p90_days_to_repeat"] = round(float(rep["days_to_repeat"].quantile(0.90)), 2)

    return q_df, attr_df, rep, nr_df


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    q_df, attr_df, rep, nr_df = compute_quarterly_and_attribution()
    q_df.to_csv(OUT_DIR / "bi_quarterly_growth.csv", index=False, encoding="utf-8-sig")
    attr_df.to_csv(OUT_DIR / "bi_channel_attribution.csv", index=False, encoding="utf-8-sig")
    nr_df.to_csv(OUT_DIR / "repeat_journey_summary.csv", index=False, encoding="utf-8-sig")

    if XLSX_PATH.exists():
        with pd.ExcelWriter(XLSX_PATH, engine="openpyxl", mode="a", if_sheet_exists="replace") as writer:
            q_df.to_excel(writer, sheet_name="bi_quarterly_growth", index=False)
            attr_df.to_excel(writer, sheet_name="bi_channel_attribution", index=False)
        print(f"[同步] 已写入 bi_quarterly_growth 与 bi_channel_attribution 至 {XLSX_PATH}")


    print(f"       2015Q1 CVR={q_df['cvr_pct'].iloc[-1]:.2f}%, RPS=${q_df['rps_usd'].iloc[-1]:.2f}, 自有品牌占比={q_df['owned_brand_share_pct'].iloc[-1]:.2f}%")
    print(f"       GSearch 非品牌末触偏差={int(attr_df.loc[attr_df['channel_group']=='gsearch_nonbrand', 'order_diff_lt_minus_ft'].iloc[0]):,} 单")


if __name__ == "__main__":
    main()
