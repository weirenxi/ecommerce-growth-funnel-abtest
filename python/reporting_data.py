# -*- coding: utf-8 -*-
"""补充分析工作簿中的中文展示列，并在校验后替换文件。"""

import csv
import re
from pathlib import Path

import openpyxl

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
_STRIP_NUM_PREFIX = "__STRIP_NUM__"

DISP_COL_SPECS: dict[tuple[str, str], dict[str, str] | str] = {
    ("bi_daily_overview", "device_type"): {"desktop": "桌面端", "mobile": "移动端"},
    ("bi_funnel_steps", "device_type"): {"desktop": "桌面端", "mobile": "移动端"},
    ("bi_daily_overview", "channel_group_cn"): {
        "付费搜索-GSearch非品牌": "谷歌非品牌搜索",
        "付费搜索-GSearch品牌": "谷歌品牌搜索",
        "付费搜索-BSearch非品牌": "必应非品牌搜索",
        "付费搜索-BSearch品牌": "必应品牌搜索",
        "付费社媒-SocialBook": "付费社交媒体",
    },
    ("bi_funnel_steps", "channel_group_cn"): {
        "付费搜索-GSearch非品牌": "谷歌非品牌搜索",
        "付费搜索-GSearch品牌": "谷歌品牌搜索",
        "付费搜索-BSearch非品牌": "必应非品牌搜索",
        "付费搜索-BSearch品牌": "必应品牌搜索",
        "付费社媒-SocialBook": "付费社交媒体",
    },
    ("bi_funnel_steps", "step_name"): _STRIP_NUM_PREFIX,
    ("bi_ad_creative_seasonality", "section_type"): _STRIP_NUM_PREFIX,
    ("bi_ad_creative_seasonality", "segment_label"): {
        "b_ad_1": "必应广告1",
        "b_ad_2": "必应广告2",
        "g_ad_1": "谷歌广告1",
        "g_ad_2": "谷歌广告2",
        "social_ad_1": "社媒广告1",
        "social_ad_2": "社媒广告2",
        "direct/organic": "直接与自然访问",
    },
    ("business_impact_sizing", "lever_name"): {
        "PDP 至购物车漏斗优化": "详情页至加购转化优化",
        "Gsearch Nonbrand 移动端转化追赶": "谷歌非品牌移动端追赶",
        "Paid Social 预算重配至 Search": "付费社媒预算重配至搜索",
        "生日糖果熊猫品控与退款率治理": "生日糖果熊猫品控与退款治理",
    },
    ("abtest_summary", "segment"): {
        "整体 (Overall)": "整体",
        "桌面端 (Desktop)": "桌面端",
        "移动端 (Mobile)": "移动端",
    },
    ("abtest_summary", "metric_name"): {
        "跳出率 (Bounce Rate)": "跳出率",
        "下单转化率 (CVR)": "下单转化率",
        "客单价 (AOV, USD)": "客单价(美元)",
    },
    ("billing_abtest_summary", "version"): {
        "/billing (对照组)": "旧版结账页(对照组)",
        "/billing-2 (实验组)": "新版结账页(实验组)",
    },
    ("bi_product_daily", "product_name"): {
        "The Original Mr. Fuzzy": "经典泰迪熊",
        "The Forever Love Bear": "挚爱小熊",
        "The Birthday Sugar Panda": "生日糖果熊猫",
        "The Hudson River Mini bear": "哈德逊迷你小熊",
    },
    ("bi_mobile_logit_and_refund_spike", "factor_label"): {
        "BSearch 非品牌搜索": "必应非品牌搜索",
        "付费社媒(对比GSearch非品牌)": "付费社媒(对比谷歌非品牌)",
        "老客直接访问": "回访用户直接访问",
    },
    ("bi_pnl_waterfall_refund_lag", "section_type"): _STRIP_NUM_PREFIX,
    ("bi_channel_attribution", "channel_group_cn"): {
        "GSearch 非品牌": "谷歌非品牌搜索",
        "BSearch 非品牌": "必应非品牌搜索",
    },
    ("bi_repeat_interval_ltv", "group_label"): {
        "GSearch 非品牌": "谷歌非品牌搜索",
        "BSearch 非品牌": "必应非品牌搜索",
    },
}


def _resolve_disp_mapping(
    tname: str, src_col: str, spec: dict[str, str] | str
) -> dict[str, str]:
    csv_path = PROJECT_ROOT / "data" / "processed" / f"{tname}.csv"
    uniq: list[str] = []
    if csv_path.exists():
        with csv_path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                v = row.get(src_col, "")
                if v and v not in uniq:
                    uniq.append(v)
    if spec == _STRIP_NUM_PREFIX:
        mapping = {v: re.sub(r"^\d+_", "", v) for v in uniq}
    else:
        mapping = dict(spec)
    if uniq:
        mapped_vals = [mapping.get(v, v) for v in uniq]
        assert len(mapped_vals) == len(set(mapped_vals)), (
            f"Non-bijective disp mapping: {tname}.{src_col}"
        )
    return mapping


def _sync_disp_columns_to_excel(
    wb: openpyxl.Workbook,
    sheet_name: str,
    tname: str,
    disp_entries: list[tuple[str, dict[str, str] | str]],
) -> None:
    """将展示列幂等写入对应 Excel 工作表，保障语义模型与工作簿表头一致。"""
    if not disp_entries or sheet_name not in wb.sheetnames:
        return
    ws = wb[sheet_name]
    hdrs = [
        str(ws.cell(1, c).value) if ws.cell(1, c).value is not None else ""
        for c in range(1, ws.max_column + 1)
    ]
    for src_col, spec in disp_entries:
        if src_col not in hdrs:
            continue
        disp_col = f"{src_col}_disp"
        mapping = _resolve_disp_mapping(tname, src_col, spec)
        src_idx = hdrs.index(src_col) + 1
        if disp_col in hdrs:
            disp_idx = hdrs.index(disp_col) + 1
        else:
            disp_idx = len(hdrs) + 1
            ws.cell(1, disp_idx, disp_col)
            hdrs.append(disp_col)
        for r in range(2, ws.max_row + 1):
            raw = ws.cell(r, src_idx).value
            if raw is None:
                ws.cell(r, disp_idx, "")
            else:
                s = str(raw)
                ws.cell(r, disp_idx, mapping.get(s, s))


def save_reporting_pack(workbook, target: Path) -> None:
    """在同一磁盘完成写入和校验后替换报表，避免中断损坏上次交付。"""
    import tempfile
    import zipfile

    # Windows 需要先关闭临时文件句柄，再让 openpyxl 写入。
    with tempfile.NamedTemporaryFile(
        dir=target.parent, suffix=".xlsx", delete=False
    ) as handle:
        pending = Path(handle.name)
    try:
        workbook.save(pending)
        with zipfile.ZipFile(pending) as archive:
            if archive.testzip() or "xl/workbook.xml" not in archive.namelist():
                raise ValueError("工作簿校验失败，保留旧版报表")
        pending.replace(target)
    finally:
        pending.unlink(missing_ok=True)


SHEETS = {"bi_mobile_logit_and_refund_spike": "bi_mobile_logit_refund"}


def main() -> None:
    """检查各表是否齐全，补充展示字段后原子替换工作簿。"""
    target = PROCESSED_DIR / "maven_bi_reporting_pack.xlsx"
    workbook = openpyxl.load_workbook(target)
    try:
        for table in sorted({name for name, column in DISP_COL_SPECS}):
            sheet = SHEETS.get(table, table)
            if sheet not in workbook.sheetnames:
                raise ValueError(f"缺少工作表 {sheet}")
            entries = [
                (column, spec)
                for (name, column), spec in DISP_COL_SPECS.items()
                if name == table
            ]
            _sync_disp_columns_to_excel(workbook, sheet, table, entries)
        save_reporting_pack(workbook, target)
    finally:
        workbook.close()


if __name__ == "__main__":
    main()
