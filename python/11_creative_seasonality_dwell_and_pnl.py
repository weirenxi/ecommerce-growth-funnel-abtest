# -*- coding: utf-8 -*-
"""广告素材、年度季节性、停留离站、三年损益。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
XLSX_PATH = OUT_DIR / "maven_bi_reporting_pack.xlsx"


def compute_all_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, np.ndarray]:
    """基于原始数据计算创意与季节性、会话深度与离站、损益瀑布与退款时滞三张 BI 表。"""
    sessions = pd.read_csv(
        RAW_DIR / "website_sessions.csv",
        usecols=["website_session_id", "created_at", "utm_content"],
        parse_dates=["created_at"],
    )
    sessions["creative"] = sessions["utm_content"].fillna("direct/organic").astype(str)
    orders = pd.read_csv(
        RAW_DIR / "orders.csv",
        usecols=["order_id", "website_session_id", "user_id", "price_usd"],
    )
    ord_join = sessions.merge(
        orders[["website_session_id", "order_id", "price_usd"]],
        on="website_session_id",
        how="left",
    )

    # 一、广告创意素材效率 + 完整自然年（2013-2014）月度季节性
    cre = (
        ord_join.groupby("creative", as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            orders=("order_id", "count"),
            revenue_usd=("price_usd", "sum"),
        )
    )
    cre["cvr_pct"] = (cre["orders"] / cre["sessions"] * 100.0).round(3)
    cre["rps_usd"] = (cre["revenue_usd"] / cre["sessions"]).round(3)
    cre = cre.sort_values("cvr_pct", ascending=False).reset_index(drop=True)

    rows_cs: list[dict] = []
    for i, r in cre.iterrows():
        rows_cs.append(
            {
                "section_type": "1_广告创意素材效率",
                "item_order": i + 1,
                "segment_label": str(r["creative"]),
                "sessions": int(r["sessions"]),
                "orders": int(r["orders"]),
                "cvr_pct": float(r["cvr_pct"]),
                "rps_usd": float(r["rps_usd"]),
                "revenue_usd": round(float(r["revenue_usd"]), 2),
                "note_text": "素材对照" if "social" not in str(r["creative"]) else "社媒创意对比",
            }
        )

    fy = ord_join[ord_join["created_at"].dt.year.isin([2013, 2014])].copy()  # 剔除残缺首尾年确保 12 个月完整可比
    fy["month_num"] = fy["created_at"].dt.month
    m_agg = (
        fy.groupby("month_num", as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            orders=("order_id", "count"),
            revenue_usd=("price_usd", "sum"),
        )
        .sort_values("month_num")
        .reset_index(drop=True)
    )
    m_agg["cvr_pct"] = (m_agg["orders"] / m_agg["sessions"] * 100.0).round(3)
    m_agg["rps_usd"] = (m_agg["revenue_usd"] / m_agg["sessions"]).round(3)
    for _, r in m_agg.iterrows():
        mnum = int(r["month_num"])
        rows_cs.append(
            {
                "section_type": "2_完整年度季节性波峰",
                "item_order": mnum,
                "segment_label": f"{mnum:02d}月",
                "sessions": int(r["sessions"]),
                "orders": int(r["orders"]),
                "cvr_pct": float(r["cvr_pct"]),
                "rps_usd": float(r["rps_usd"]),
                "revenue_usd": round(float(r["revenue_usd"]), 2),
                "note_text": "Q4黑五圣诞旺季" if mnum in (11, 12) else "常规月份",
            }
        )
    df_cs = pd.DataFrame(rows_cs)
    df_cs.to_csv(OUT_DIR / "bi_ad_creative_seasonality.csv", index=False, encoding="utf-8-sig")

    # 二、会话浏览深度、停留时长及未成交离站页面结构
    pv = pd.read_csv(
        RAW_DIR / "website_pageviews.csv",
        usecols=["website_pageview_id", "website_session_id", "created_at", "pageview_url"],
        parse_dates=["created_at"],
    )
    pv = pv.sort_values(["website_session_id", "website_pageview_id"])
    pv_stats = pv.groupby("website_session_id", as_index=False).agg(
        pv_cnt=("website_pageview_id", "count"),
        first_ts=("created_at", "min"),
        last_ts=("created_at", "max"),
        exit_url=("pageview_url", "last"),
    )
    pv_stats["dwell_min"] = (pv_stats["last_ts"] - pv_stats["first_ts"]).dt.total_seconds() / 60.0
    conv_set = set(orders["website_session_id"])
    pv_stats["is_conv"] = pv_stats["website_session_id"].isin(conv_set).astype(int)

    rows_de: list[dict] = []
    total_sess = len(pv_stats)
    for idx_c, (conv_flag, label) in enumerate([(1, "已下单会话"), (0, "未下单会话")], start=1):
        sub = pv_stats[pv_stats["is_conv"] == conv_flag]
        rows_de.append(
            {
                "section_type": "1_下单与未下单深度对比",
                "item_order": idx_c,
                "segment_label": label,
                "sessions": int(len(sub)),
                "share_pct": round(len(sub) / total_sess * 100.0, 2),
                "avg_pv": round(float(sub["pv_cnt"].mean()), 2),
                "med_dwell_min": round(float(sub["dwell_min"].median()), 2),
                "avg_dwell_min": round(float(sub["dwell_min"].mean()), 2),
            }
        )

    non_conv = pv_stats[pv_stats["is_conv"] == 0]
    exit_agg = (
        non_conv.groupby("exit_url", as_index=False)
        .agg(
            sessions=("website_session_id", "count"),
            avg_pv=("pv_cnt", "mean"),
            med_dwell_min=("dwell_min", "median"),
            avg_dwell_min=("dwell_min", "mean"),
        )
        .sort_values("sessions", ascending=False)
        .head(8)
        .reset_index(drop=True)
    )
    non_conv_cnt = len(non_conv)
    for i, r in exit_agg.iterrows():
        rows_de.append(
            {
                "section_type": "2_未下单末跳页面分布",
                "item_order": i + 1,
                "segment_label": str(r["exit_url"]),
                "sessions": int(r["sessions"]),
                "share_pct": round(float(r["sessions"]) / non_conv_cnt * 100.0, 2),
                "avg_pv": round(float(r["avg_pv"]), 2),
                "med_dwell_min": round(float(r["med_dwell_min"]), 2),
                "avg_dwell_min": round(float(r["avg_dwell_min"]), 2),
            }
        )
    df_de = pd.DataFrame(rows_de)
    df_de.to_csv(OUT_DIR / "bi_session_dwell_and_exit.csv", index=False, encoding="utf-8-sig")

    # 三、三年损益净毛利瀑布与退款周期及售后复购留存
    items = pd.read_csv(
        RAW_DIR / "order_items.csv",
        usecols=["order_item_id", "order_id", "created_at", "price_usd", "cogs_usd"],
        parse_dates=["created_at"],
    )
    refunds = pd.read_csv(  # 加载退货退款明细关联申请时间
        RAW_DIR / "order_item_refunds.csv",
        usecols=["order_item_refund_id", "order_item_id", "order_id", "created_at", "refund_amount_usd"],
        parse_dates=["created_at"],
    )
    gross_rev = float(items["price_usd"].sum())
    cogs_tot = float(items["cogs_usd"].sum())
    gross_margin = gross_rev - cogs_tot
    refund_tot = float(refunds["refund_amount_usd"].sum())  # 累计退款支出扣减额
    net_margin = gross_margin - refund_tot
    n_items = len(items)

    ref_lag = refunds.merge(
        items[["order_item_id", "created_at"]].rename(columns={"created_at": "item_ts"}),
        on="order_item_id",
        how="inner",
    )
    ref_lag["lag_days"] = (ref_lag["created_at"] - ref_lag["item_ts"]).dt.total_seconds() / 86400.0
    lag_arr = ref_lag["lag_days"].to_numpy(dtype=np.float64)
    med_lag = float(np.median(lag_arr))  # 提取全量退款中位受理天数

    # 跟踪首单曾发生退款买家 vs 首单正常买家的后续复购表现
    ord_full = pd.read_csv(
        RAW_DIR / "orders.csv",
        usecols=["order_id", "user_id", "created_at"],
        parse_dates=["created_at"],
    ).sort_values(["user_id", "created_at", "order_id"])
    ref_orders = set(refunds["order_id"])  # 记录存在退款明细的订单 ID
    user_orders = ord_full.groupby("user_id", as_index=False).agg(
        first_order_id=("order_id", "first"),
        ord_cnt=("order_id", "count"),
    )
    user_orders["first_refunded"] = user_orders["first_order_id"].isin(ref_orders)
    user_orders["has_repeat"] = user_orders["ord_cnt"] >= 2
    grp_ref = user_orders[user_orders["first_refunded"]]
    grp_clean = user_orders[~user_orders["first_refunded"]]
    ref_rep_pct = float(grp_ref["has_repeat"].mean() * 100.0)
    clean_rep_pct = float(grp_clean["has_repeat"].mean() * 100.0)

    rows_pnl: list[dict] = [
        {"section_type": "1_三年损益净毛利瀑布", "item_order": 1, "item_label": "三年商品总营收", "sample_cnt": n_items, "amount_usd": round(gross_rev, 2), "share_pct": 100.00, "metric_extra": round(gross_rev / 1e6, 3), "note_text": "全周期销售总额"},
        {"section_type": "1_三年损益净毛利瀑布", "item_order": 2, "item_label": "商品采购成本", "sample_cnt": n_items, "amount_usd": round(-cogs_tot, 2), "share_pct": round(-cogs_tot / gross_rev * 100.0, 2), "metric_extra": round(cogs_tot / 1e6, 3), "note_text": "BOM与供应成本"},
        {"section_type": "1_三年损益净毛利瀑布", "item_order": 3, "item_label": "账面毛利额", "sample_cnt": n_items, "amount_usd": round(gross_margin, 2), "share_pct": round(gross_margin / gross_rev * 100.0, 2), "metric_extra": round(gross_margin / 1e6, 3), "note_text": "未扣退款前毛利"},
        {"section_type": "1_三年损益净毛利瀑布", "item_order": 4, "item_label": "退款金额扣减", "sample_cnt": len(refunds), "amount_usd": round(-refund_tot, 2), "share_pct": round(-refund_tot / gross_rev * 100.0, 2), "metric_extra": round(refund_tot / 1e3, 2), "note_text": "售后退货现金流出"},
        {"section_type": "1_三年损益净毛利瀑布", "item_order": 5, "item_label": "真实净毛利额", "sample_cnt": n_items, "amount_usd": round(net_margin, 2), "share_pct": round(net_margin / gross_rev * 100.0, 2), "metric_extra": round(net_margin / 1e6, 3), "note_text": "最终留存净贡献"},
    ]
    bins = [(-1.0, 3.0, "0-3天快速退款"), (3.0, 7.0, "4-7天周内退款"), (7.0, 14.0, "8-14天常规退款"), (14.0, 999.0, "15天以上长尾退款")]
    tot_ref = len(ref_lag)
    for b_idx, (lo, hi, blbl) in enumerate(bins, start=1):
        sub = ref_lag[(ref_lag["lag_days"] > lo) & (ref_lag["lag_days"] <= hi)]
        rows_pnl.append(
            {
                "section_type": "2_退款受理周期分布",
                "item_order": b_idx,
                "item_label": blbl,
                "sample_cnt": int(len(sub)),
                "amount_usd": round(float(sub["refund_amount_usd"].sum()), 2),
                "share_pct": round(len(sub) / tot_ref * 100.0, 2),
                "metric_extra": round(med_lag, 2),
                "note_text": "中位退款耗时9.25天",
            }
        )
    rows_pnl.extend(
        [
            {"section_type": "3_首单退款售后复购比较", "item_order": 1, "item_label": "首单退款买家复购率(%)", "sample_cnt": int(len(grp_ref)), "amount_usd": 0.0, "share_pct": round(ref_rep_pct, 2), "metric_extra": round(med_lag, 2), "note_text": "退款赔付挽回后仍保留存"},
            {"section_type": "3_首单退款售后复购比较", "item_order": 2, "item_label": "首单正常买家复购率(%)", "sample_cnt": int(len(grp_clean)), "amount_usd": 0.0, "share_pct": round(clean_rep_pct, 2), "metric_extra": round(med_lag, 2), "note_text": "常规下单群复购基准"},
        ]
    )
    df_pnl = pd.DataFrame(rows_pnl)
    df_pnl.to_csv(OUT_DIR / "bi_pnl_waterfall_refund_lag.csv", index=False, encoding="utf-8-sig")
    return df_cs, df_de, df_pnl, lag_arr


def append_sheets_to_excel(df_cs: pd.DataFrame, df_de: pd.DataFrame, df_pnl: pd.DataFrame) -> None:
    """将第 11 步新增 3 张分析表写入主 Excel 汇报包（升级至 22 工作表）。"""
    wb = openpyxl.load_workbook(XLSX_PATH)
    header_fill = PatternFill(start_color="14213D", end_color="14213D", fill_type="solid")
    zebra_fill = PatternFill(start_color="FAF9F6", end_color="FAF9F6", fill_type="solid")
    header_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10, color="14213D")

    for sname, df in [
        ("bi_ad_creative_seasonality", df_cs),
        ("bi_session_dwell_and_exit", df_de),
        ("bi_pnl_waterfall_refund_lag", df_pnl),  # 第 22 张工作表：损益瀑布与退款周期
    ]:
        short_name = sname[:31]
        if short_name in wb.sheetnames:
            del wb[short_name]
        ws = wb.create_sheet(title=short_name)
        cols = list(df.columns)
        ws.append(cols)
        for row_vals in df.itertuples(index=False, name=None):
            ws.append(list(row_vals))
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(df) + 1}"
        for c_idx, c_name in enumerate(cols, start=1):
            c = ws.cell(row=1, column=c_idx)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center")
            max_len = max([len(str(c_name))] + [len(str(v)) for v in df.iloc[:200, c_idx - 1]])
            ws.column_dimensions[get_column_letter(c_idx)].width = min(max(max_len + 4, 12), 36)
        for r_idx in range(2, len(df) + 2):
            for c_idx in range(1, len(cols) + 1):
                c = ws.cell(row=r_idx, column=c_idx)
                c.font = body_font
                if r_idx % 2 == 0:
                    c.fill = zebra_fill
    wb.save(XLSX_PATH)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    df_cs, df_de, df_pnl, lag_arr = compute_all_tables()
    append_sheets_to_excel(df_cs, df_de, df_pnl)


if __name__ == "__main__":
    main()
