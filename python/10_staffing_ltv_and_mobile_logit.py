# -*- coding: utf-8 -*-
"""全周排班矩阵、单客累计净营收、多因素归因。"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit


PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
OUT_DIR = PROJECT_ROOT / "data" / "processed"
XLSX_PATH = OUT_DIR / "maven_bi_reporting_pack.xlsx"

WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _fit_logit_with_ci(X: np.ndarray, y: np.ndarray, l2_reg: float = 1e-4) -> tuple[np.ndarray, np.ndarray]:
    """采用 L-BFGS-B 求解逻辑回归并利用观测费雪信息矩阵逆近似标准误。"""
    n, p = X.shape  # 获取样本行数与特征维度
    w0 = np.zeros(p, dtype=np.float64)  # 零向量初始化权重

    def _loss_and_grad(w: np.ndarray) -> tuple[float, np.ndarray]:
        z = np.clip(X @ w, -25.0, 25.0)
        prob = expit(z)
        loss = -np.mean(y * np.log(np.clip(prob, 1e-9, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - prob, 1e-9, 1.0)))
        loss += 0.5 * l2_reg * float(np.sum(w[1:] ** 2))  # 仅对非截距特征施加轻微 L2 正则
        grad = (X.T @ (prob - y)) / n
        grad[1:] += l2_reg * w[1:]  # 附加 L2 正则梯度项
        return float(loss), grad

    res = minimize(_loss_and_grad, w0, jac=True, method="L-BFGS-B")
    w = res.x
    prob = expit(np.clip(X @ w, -25.0, 25.0))
    wt = prob * (1.0 - prob)  # 二阶牛顿权重向量
    fisher = (X.T * wt) @ X + np.eye(p) * (n * l2_reg)  # 计算正则化费雪信息矩阵
    cov = np.linalg.pinv(fisher)
    se = np.sqrt(np.maximum(np.diag(cov), 1e-12))
    return w, se


def compute_all_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    sess = pd.read_csv(RAW_DIR / "website_sessions.csv", parse_dates=["created_at"])
    ords = pd.read_csv(RAW_DIR / "orders.csv", parse_dates=["created_at"])
    items = pd.read_csv(RAW_DIR / "order_items.csv", parse_dates=["created_at"])
    refs = pd.read_csv(RAW_DIR / "order_item_refunds.csv", parse_dates=["created_at"])

    # 清洗字符串 'NULL' 并构造标准化六大获客渠道
    src = sess["utm_source"].fillna("").astype(str).str.strip().replace("NULL", "")
    cmp = sess["utm_campaign"].fillna("").astype(str).str.strip().replace("NULL", "")
    ref = sess["http_referer"].fillna("").astype(str).str.strip().replace("NULL", "")
    sess["channel_cn"] = np.select(
        [
            (src == "gsearch") & (cmp == "nonbrand"),
            (src == "bsearch") & (cmp == "nonbrand"),
            (cmp == "brand"),
            (src == "socialbook"),
            (src == "") & (ref != ""),
            (src == "") & (ref == ""),
        ],
        ["GSearch 非品牌", "BSearch 非品牌", "付费品牌词搜索", "付费社媒", "自然搜索", "直接访问"],
        default="其他渠道",
    )
    ord_ids = set(ords["website_session_id"])
    sess["has_ord"] = sess["website_session_id"].isin(ord_ids).astype(int)

    # 1. 周内 7 天 × 24 小时排班效率矩阵 (168 行)
    sess["dow_num"] = sess["created_at"].dt.day_of_week + 1
    sess["hour_num"] = sess["created_at"].dt.hour
    wk_hr = sess.groupby(["dow_num", "hour_num"], as_index=False).agg(
        sessions=("website_session_id", "size"),
        orders=("has_ord", "sum"),
    )
    wk_hr["weekday_cn"] = wk_hr["dow_num"].map(lambda d: WEEKDAY_NAMES[d - 1])
    wk_hr["cvr_pct"] = (wk_hr["orders"] / wk_hr["sessions"] * 100.0).round(2)
    q_hi = float(wk_hr["sessions"].quantile(0.75))  # 高峰排班阈值（上四分位）
    q_lo = float(wk_hr["sessions"].quantile(0.25))  # 夜间低谷排班阈值（下四分位）
    wk_hr["staffing_tier"] = np.where(
        wk_hr["sessions"] >= q_hi, "1_高峰加密班次",
        np.where(wk_hr["sessions"] <= q_lo, "3_夜间精简班次", "2_常规平峰班次"),
    )
    wk_hr = wk_hr[["dow_num", "weekday_cn", "hour_num", "sessions", "orders", "cvr_pct", "staffing_tier"]]
    wk_hr.to_csv(OUT_DIR / "bi_weekday_hour_staffing.csv", index=False, encoding="utf-8-sig")

    # 2. 用户二次回访 / 二次复购间隔天数生存曲线 + 渠道全周期净 LTV
    s_sorted = sess.sort_values(["user_id", "created_at", "website_session_id"])
    s_sorted["s_num"] = s_sorted.groupby("user_id").cumcount() + 1
    s1 = s_sorted[s_sorted["s_num"] == 1][["user_id", "created_at", "channel_cn"]].rename(columns={"created_at": "s1_dt"})
    s2 = s_sorted[s_sorted["s_num"] == 2][["user_id", "created_at"]].rename(columns={"created_at": "s2_dt"})
    rep_s = s1.merge(s2, on="user_id", how="inner")
    rep_s["days_s1_s2"] = (rep_s["s2_dt"] - rep_s["s1_dt"]).dt.total_seconds() / 86400.0

    o_sorted = ords.sort_values(["user_id", "created_at", "order_id"])
    o_sorted["o_num"] = o_sorted.groupby("user_id").cumcount() + 1
    o1 = o_sorted[o_sorted["o_num"] == 1][["user_id", "created_at"]].rename(columns={"created_at": "o1_dt"})
    o2 = o_sorted[o_sorted["o_num"] == 2][["user_id", "created_at"]].rename(columns={"created_at": "o2_dt"})
    rep_o = o1.merge(o2, on="user_id", how="inner")
    rep_o["days_o1_o2"] = (rep_o["o2_dt"] - rep_o["o1_dt"]).dt.total_seconds() / 86400.0

    # 核算每单扣除退款后的净营收，并按首次进站渠道聚合 LTV
    it_ref = items[["order_id", "order_item_id"]].merge(refs[["order_item_id", "refund_amount_usd"]], on="order_item_id", how="left")
    ord_ref = it_ref.groupby("order_id", as_index=False)["refund_amount_usd"].sum()
    ords_net = ords.merge(ord_ref, on="order_id", how="left")
    ords_net["net_rev"] = ords_net["price_usd"] - ords_net["refund_amount_usd"].fillna(0.0)
    u_net = ords_net.groupby("user_id", as_index=False).agg(net_rev=("net_rev", "sum"), ord_cnt=("order_id", "count"))
    u_ltv = s1.merge(u_net, on="user_id", how="left").fillna({"net_rev": 0.0, "ord_cnt": 0})

    rows_ltv: list[dict] = []
    for d_idx, day_cut in enumerate([7, 14, 30, 45, 60, 90], start=1):
        s_cum_pct = round(float((rep_s["days_s1_s2"] <= day_cut).mean() * 100.0), 2)
        o_cum_pct = round(float((rep_o["days_o1_o2"] <= day_cut).mean() * 100.0), 2)
        rows_ltv.append(
            {
                "section_type": "1_复购间隔累计曲线",
                "group_order": d_idx,
                "group_label": f"{day_cut}天内累计回访/复购(%)",
                "sample_cnt": int(len(rep_s)),
                "metric_primary": s_cum_pct,
                "metric_secondary": o_cum_pct,
                "extra_note": f"回访中位={rep_s['days_s1_s2'].median():.1f}天 | 复购中位={rep_o['days_o1_o2'].median():.1f}天",
            }
        )
    ch_agg = u_ltv.groupby("channel_cn", as_index=False).agg(
        users=("user_id", "size"),
        buyers=("ord_cnt", lambda s: int((s > 0).sum())),
        rev_per_user=("net_rev", "mean"),
        buyer_ltv=("net_rev", lambda s: float(s[s > 0].mean())),
    ).sort_values("rev_per_user", ascending=False).reset_index(drop=True)
    for c_idx, r in ch_agg.iterrows():
        rows_ltv.append(
            {
                "section_type": "2_渠道全周期净LTV",
                "group_order": int(c_idx) + 1,
                "group_label": str(r["channel_cn"]),
                "sample_cnt": int(r["users"]),
                "metric_primary": round(float(r["rev_per_user"]), 2),
                "metric_secondary": round(float(r["buyer_ltv"]), 2),
                "extra_note": f"付费转化买家 {int(r['buyers']):,} 位",
            }
        )
    df_ltv = pd.DataFrame(rows_ltv)
    df_ltv.to_csv(OUT_DIR / "bi_repeat_interval_ltv.csv", index=False, encoding="utf-8-sig")

    # 3. 多因素 Logit 独立归因 + 主力款（Mr. Fuzzy）月度退款走势追踪
    feat_cols = [
        ("device_mobile", "移动端访问(对比桌面端)", (sess["device_type"] == "mobile").astype(float)),
        ("is_repeat", "历史回访客(对比首访新客)", sess["is_repeat_session"].astype(float)),
        ("ch_brand", "付费品牌词搜索", (sess["channel_cn"] == "付费品牌词搜索").astype(float)),
        ("ch_bsearch", "BSearch 非品牌搜索", (sess["channel_cn"] == "BSearch 非品牌").astype(float)),
        ("ch_organic", "免费自然搜索", (sess["channel_cn"] == "自然搜索").astype(float)),
        ("ch_direct", "老客直接访问", (sess["channel_cn"] == "直接访问").astype(float)),
        ("ch_social", "付费社媒(对比GSearch非品牌)", (sess["channel_cn"] == "付费社媒").astype(float)),
        ("yr_2014_15", "2014-2015 成熟期(对比早期)", (sess["created_at"].dt.year >= 2014).astype(float)),
    ]
    X_mat = np.column_stack([np.ones(len(sess), dtype=np.float64)] + [col[2].to_numpy() for col in feat_cols])
    y_vec = sess["has_ord"].to_numpy(dtype=np.float64)
    w_hat, se_hat = _fit_logit_with_ci(X_mat, y_vec)

    rows_mob: list[dict] = []  # 汇聚归因优势比与退款事件双板块
    for j, (_, flabel, fseries) in enumerate(feat_cols, start=1):
        coef = float(w_hat[j])
        se = float(se_hat[j])
        or_val = float(np.exp(coef))
        ci_low = float(np.exp(coef - 1.96 * se))  # 95% 置信区间下界
        ci_high = float(np.exp(coef + 1.96 * se))  # 95% 置信区间上界
        rows_mob.append(
            {
                "section_type": "1_多因素Logit独立归因",
                "item_order": j,
                "factor_label": flabel,
                "sample_cnt": int(fseries.sum()),
                "metric_val": round(or_val, 4),
                "ci_or_ref_val": round((or_val - 1.0) * 100.0, 2),
                "highlight_flag": f"95%CI [{ci_low:.3f}, {ci_high:.3f}]",
            }
        )

    # 主力款 product_id=1 月度退款率走势（锁定 2014-08 与 2014-09 供应链质量事件）
    items["ym"] = items["created_at"].dt.to_period("M").astype(str)
    it_m = items[items["product_id"] == 1].merge(refs[["order_item_id", "refund_amount_usd"]], on="order_item_id", how="left")
    it_m["is_ref"] = it_m["refund_amount_usd"].notna().astype(int)
    m_agg = it_m.groupby("ym", as_index=False).agg(sold=("order_item_id", "size"), refs=("is_ref", "sum"))
    m_agg["refund_pct"] = (m_agg["refs"] / m_agg["sold"] * 100.0).round(2)
    for m_idx, r in m_agg.iterrows():
        rows_mob.append(
            {
                "section_type": "2_主力款月度退款走势",
                "item_order": int(m_idx) + 1,
                "factor_label": str(r["ym"]),
                "sample_cnt": int(r["sold"]),
                "metric_val": float(r["refund_pct"]),
                "ci_or_ref_val": float(r["refs"]),
                "highlight_flag": "供应商质量冲击" if r["ym"] in {"2014-08", "2014-09"} else "常规区间",
            }
        )
    df_mob = pd.DataFrame(rows_mob)
    df_mob.to_csv(OUT_DIR / "bi_mobile_logit_and_refund_spike.csv", index=False, encoding="utf-8-sig")

    return wk_hr, df_ltv, df_mob, rep_s, rep_o


def append_sheets_to_excel(wk_hr: pd.DataFrame, df_ltv: pd.DataFrame, df_mob: pd.DataFrame) -> None:
    """将第 10 步新增的 3 张排班、渠道 LTV 与设备归因表追加至汇总 Excel（升级至 19 工作表）。"""
    wb = openpyxl.load_workbook(XLSX_PATH)
    header_fill = PatternFill(start_color="14213D", end_color="14213D", fill_type="solid")
    zebra_fill = PatternFill(start_color="FAF9F6", end_color="FAF9F6", fill_type="solid")
    header_font = Font(name="微软雅黑", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="微软雅黑", size=10, color="14213D")

    for sname, df in [
        ("bi_weekday_hour_staffing", wk_hr),
        ("bi_repeat_interval_ltv", df_ltv),
        ("bi_mobile_logit_refund", df_mob),  # 第 19 张工作表：设备归因与退款走势
    ]:
        for old_name in {sname, sname[:31], "bi_mobile_logit_and_refund_spik"}:
            if sname == "bi_mobile_logit_refund" and old_name == "bi_mobile_logit_and_refund_spik" and old_name in wb.sheetnames:
                del wb[old_name]
        if sname in wb.sheetnames:  # 幂等安全覆盖已有同名工作表
            del wb[sname]  # 清理旧表防止生成重名副本
        ws = wb.create_sheet(title=sname[:31])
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
    wk_hr, df_ltv, df_mob, rep_s, rep_o = compute_all_tables()
    append_sheets_to_excel(wk_hr, df_ltv, df_mob)


if __name__ == "__main__":
    main()
