# -*- coding: utf-8 -*-
"""六代落地页演进、单品漏斗。"""

from pathlib import Path
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
XLSX_PATH = OUT_DIR / "maven_bi_reporting_pack.xlsx"

PRODUCT_SHORT_MAP = {
    "/the-original-mr-fuzzy": "经典泰迪熊",
    "/the-forever-love-bear": "挚爱小熊",
    "/the-birthday-sugar-panda": "生日糖果熊猫",
    "/the-hudson-river-mini-bear": "哈德逊迷你小熊",
}


def compute_lander_and_product_funnel():
    """基于原始点击流计算六代落地页表现与四款商品商详转化漏斗。"""
    sess = pd.read_csv(RAW_DIR / "website_sessions.csv", parse_dates=["created_at"])
    pv = pd.read_csv(RAW_DIR / "website_pageviews.csv")
    orders = pd.read_csv(RAW_DIR / "orders.csv")

    # 1. 六代落地页表现
    pv_sorted = pv.sort_values(["website_session_id", "website_pageview_id"])
    lp = pv_sorted.groupby("website_session_id", as_index=False).agg(
        landing_page=("pageview_url", "first"),
        pv_cnt=("website_pageview_id", "count"),
    )
    lp = lp.merge(sess[["website_session_id", "created_at"]], on="website_session_id", how="inner") \
           .merge(orders[["website_session_id", "order_id", "price_usd"]], on="website_session_id", how="left")
    lp["is_bounce"] = (lp["pv_cnt"] == 1).astype(int)
    lp["is_order"] = lp["order_id"].notna().astype(int)
    lp["rev_usd"] = lp["price_usd"].fillna(0.0)

    lander_df = (
        lp.groupby("landing_page", as_index=False)
        .agg(
            first_seen=("created_at", "min"),
            last_seen=("created_at", "max"),
            sessions=("website_session_id", "count"),
            bounced_sessions=("is_bounce", "sum"),
            orders=("is_order", "sum"),
            revenue_usd=("rev_usd", "sum"),
        )
    )
    lander_df = lander_df[lander_df["sessions"] >= 1000].sort_values("first_seen").reset_index(drop=True)
    lander_df["gen_order"] = range(1, len(lander_df) + 1)
    lander_df["bounce_rate_pct"] = (lander_df["bounced_sessions"] / lander_df["sessions"] * 100.0).round(2)
    lander_df["cvr_pct"] = (lander_df["orders"] / lander_df["sessions"] * 100.0).round(2)
    lander_df["rps_usd"] = (lander_df["revenue_usd"] / lander_df["sessions"]).round(2)
    lander_df["first_seen"] = lander_df["first_seen"].dt.strftime("%Y-%m-%d")
    lander_df["last_seen"] = lander_df["last_seen"].dt.strftime("%Y-%m-%d")
    lander_df = lander_df[
        [
            "gen_order", "landing_page", "first_seen", "last_seen",
            "sessions", "orders", "bounce_rate_pct", "cvr_pct", "rps_usd",
        ]
    ].copy()

    # 2. 四款商品独立详情页后端漏斗
    pdp_urls = list(PRODUCT_SHORT_MAP.keys())
    pdp_first = (
        pv_sorted[pv_sorted["pageview_url"].isin(pdp_urls)]
        .groupby("website_session_id", as_index=False)
        .first()[["website_session_id", "pageview_url", "website_pageview_id"]]
        .rename(columns={"pageview_url": "pdp_url", "website_pageview_id": "pdp_pv_id"})
    )
    after_pdp = pv_sorted.merge(pdp_first, on="website_session_id", how="inner")
    after_pdp = after_pdp[after_pdp["website_pageview_id"] >= after_pdp["pdp_pv_id"]]
    flags = after_pdp.groupby(["website_session_id", "pdp_url"], as_index=False)["pageview_url"].agg(
        to_cart=lambda s: int("/cart" in set(s)),
        to_ship=lambda s: int("/shipping" in set(s)),
        to_bill=lambda s: int(bool({"/billing", "/billing-2"} & set(s))),
        to_order=lambda s: int("/thank-you-for-your-order" in set(s)),
    )
    pf = (
        flags.groupby("pdp_url", as_index=False)
        .agg(
            pdp_sessions=("website_session_id", "count"),
            cart_sessions=("to_cart", "sum"),
            ship_sessions=("to_ship", "sum"),
            bill_sessions=("to_bill", "sum"),
            orders=("to_order", "sum"),
        )
        .sort_values("pdp_sessions", ascending=False)
        .reset_index(drop=True)
    )
    pf["product_short"] = pf["pdp_url"].map(PRODUCT_SHORT_MAP)
    pf["pdp_to_cart_pct"] = (pf["cart_sessions"] / pf["pdp_sessions"] * 100.0).round(2)
    pf["cart_to_ship_pct"] = (pf["ship_sessions"] / pf["cart_sessions"] * 100.0).round(2)
    pf["ship_to_bill_pct"] = (pf["bill_sessions"] / pf["ship_sessions"] * 100.0).round(2)
    pf["bill_to_order_pct"] = (pf["orders"] / pf["bill_sessions"] * 100.0).round(2)
    pf["pdp_to_order_pct"] = (pf["orders"] / pf["pdp_sessions"] * 100.0).round(2)
    pf = pf[
        [
            "pdp_url", "product_short", "pdp_sessions", "cart_sessions",
            "orders", "pdp_to_cart_pct", "cart_to_ship_pct",
            "ship_to_bill_pct", "bill_to_order_pct", "pdp_to_order_pct",
        ]
    ].copy()
    return lander_df, pf


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    lander_df, pf = compute_lander_and_product_funnel()
    lander_df.to_csv(OUT_DIR / "bi_lander_evolution.csv", index=False, encoding="utf-8-sig")
    pf.to_csv(OUT_DIR / "bi_product_funnel.csv", index=False, encoding="utf-8-sig")

    if XLSX_PATH.exists():
        with pd.ExcelWriter(XLSX_PATH, engine="openpyxl", mode="a", if_sheet_exists="replace") as writer:
            lander_df.to_excel(writer, sheet_name="bi_lander_evolution", index=False)
            pf.to_excel(writer, sheet_name="bi_product_funnel", index=False)
        print(f"[同步] 已写入 bi_lander_evolution 与 bi_product_funnel 至 {XLSX_PATH}")

    top_l = lander_df[lander_df["landing_page"] == "/lander-5"].iloc[0]
    fuzzy = pf[pf["product_short"] == "经典泰迪熊"].iloc[0]
    print(f"       /lander-5: bounce={top_l['bounce_rate_pct']}%, cvr={top_l['cvr_pct']}%, rps=${top_l['rps_usd']}")
    print(f"       经典泰迪熊 PDP->Cart={fuzzy['pdp_to_cart_pct']}% (sessions={int(fuzzy['pdp_sessions']):,})")


if __name__ == "__main__":
    main()
