# -*- coding: utf-8 -*-
"""按依赖顺序执行数据分析与工作簿导出。"""

from __future__ import annotations

from pathlib import Path
import argparse
import csv
import json
import subprocess
import sys
import time


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PY_DIR = Path(__file__).resolve().parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"

REQUIRED_RAW_CSVS = (
    "products.csv",
    "website_sessions.csv",
    "website_pageviews.csv",
    "orders.csv",
    "order_items.csv",
    "order_item_refunds.csv",
)

PIPELINE_STEPS: list[tuple[str, str]] = [
    ("01_abtest_landing_page.py", "首页改版并发对照实验检验"),
    ("02_export_analysis_tables.py", "核心宽表导出、基础 Excel 工作簿"),
    ("04_advanced_cohort_billing_roi.py", "结账页实验、月度留存、分时热度、收益测算"),
    ("05_cross_sell_and_launch_impact.py", "搭配连带矩阵、上线前后对比"),
    ("06_quarterly_board_and_attribution.py", "十三季度轨迹、首末归因差值、回访分布"),
    ("07_product_funnel_and_landing_pages.py", "六代落地页演进、单品漏斗"),
    ("10_staffing_ltv_and_mobile_logit.py", "全周排班矩阵、单客累计净营收、多因素归因"),
    ("11_creative_seasonality_dwell_and_pnl.py", "广告素材、年度季节性、停留离站、三年损益"),
    ("reporting_data.py", "校验汇总工作簿并补充中文展示列"),
]


def verify_raw_data_ready() -> None:
    """运行前核查 data/raw/ 下全部 6 张原始 CSV 是否齐全且非空。"""
    missing = [fn for fn in REQUIRED_RAW_CSVS if not (RAW_DIR / fn).exists()]
    if missing:
        msg = (
            f"[错误] 原始数据目录 {RAW_DIR} 缺少 {len(missing)} 张必需 CSV：{', '.join(missing)}\n"
            "缺少完整的 6 张原始 CSV。"
        )
        raise SystemExit(msg)
    empty = [fn for fn in REQUIRED_RAW_CSVS if (RAW_DIR / fn).stat().st_size <= 100]
    if empty:
        raise SystemExit(f"[错误] 以下原始 CSV 文件体积异常偏小：{', '.join(empty)}")


def validate_inputs(raw_dir: Path, schema_path: Path) -> None:
    """按公开样本的字段顺序、记录宽度和总行数核验输入。"""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    if set(schema) != set(REQUIRED_RAW_CSVS):  # 防止清单漏掉分析入口依赖的表
        raise ValueError("输入清单与运行脚本不一致")
    for name, spec in schema.items():
        path = raw_dir / name
        with path.open(encoding="utf-8-sig", newline="") as stream:  # 兼容带 BOM 的表头，保留引号内的换行
            rows = csv.reader(stream, strict=True)  # 严格解析引号，避免截断的末行被吞并
            columns = spec["columns"]
            if next(rows, None) != columns:  # 按顺序比较，防止按位置导入时字段错配
                raise ValueError(f"{name} 表头或字段顺序不符")
            count = 0
            for row in rows:
                if not row:  # 跳过空行，保留仅含空字段的记录
                    continue
                if len(row) != len(columns):
                    raise ValueError(f"{name} 第 {rows.line_num} 行字段数异常")
                count += 1
            if count != spec["rows"]:
                raise ValueError(f"{name} 应有 {spec['rows']} 条记录，实际 {count} 条")
            print(f"[核验通过] {name} 共 {count:,} 条记录")


def check_inputs() -> None:
    """在分析开始前报告输入异常。"""
    try:
        validate_inputs(RAW_DIR, PROJECT_ROOT / "data" / "input_schema.json")
    except (OSError, ValueError, csv.Error) as exc:
        raise SystemExit(f"原始数据核验失败，详见 data/README.md。{exc}") from exc


def main() -> None:
    """按依赖顺序执行分析脚本并统计单步与总耗时。"""
    t_all = time.perf_counter()
    verify_raw_data_ready()
    total = len(PIPELINE_STEPS)
    print(f"电商渠道、转化漏斗与增长分析")

    for idx, (script_name, desc) in enumerate(PIPELINE_STEPS, start=1):
        script_path = PY_DIR / script_name
        if not script_path.exists():
            raise SystemExit(f"[错误] 未找到编号脚本：{script_path}")
        print(f"\n[{idx}/{total}] 开始执行 {script_name} - {desc}")
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(PROJECT_ROOT),
            check=False,
        )
        elapsed = time.perf_counter() - t0
        if proc.returncode != 0:
            raise SystemExit(
                f"[中断] 第 {idx}/{total} 步 {script_name} 执行失败（退出码 {proc.returncode}，耗时 {elapsed:.2f} 秒）。"
            )
        print(f"[通过] 第 {idx}/{total} 步 {script_name} 完成（耗时 {elapsed:.2f} 秒）")

    total_elapsed = time.perf_counter() - t_all
    print(f"分析完成，共 {total} 步，耗时 {total_elapsed:.1f} 秒。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="只核验本地公开样本，不下载或写入结果")
    if parser.parse_args().check_only:
        check_inputs()
    else:
        # 操作系统在进程退出时自动释放文件锁，避免并行覆盖工作簿。
        import os
        from pathlib import Path
        import tempfile
        import hashlib
        # 按项目路径区分不同副本，锁只写入系统临时目录。
        key = hashlib.sha256(str(Path(__file__).resolve()).encode()).hexdigest()
        # 保留锁文件，防止不同进程锁住两个同名文件。
        with (Path(tempfile.gettempdir()) / f"analysis-{key}.lock").open("a+b") as lock:
            try:
                if os.name == "nt":
                    import msvcrt
                    lock.seek(0)  # Windows 从当前偏移量开始锁定，统一使用首字节。
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    # Linux 和 macOS 使用非阻塞的整文件排他锁。
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise SystemExit(f"无法锁定输出目录，可能已有分析进程或目录权限不足。{exc}")
            main()
