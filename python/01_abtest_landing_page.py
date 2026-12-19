# -*- coding: utf-8 -*-
"""首页改版并发对照实验检验。"""

import os
from pathlib import Path

import pandas as pd
from scipy import stats
from sqlalchemy import URL, create_engine
from statsmodels.stats.proportion import (
    proportion_confint,
    proportions_ztest,
)


project_root = Path(__file__).resolve().parent.parent
raw_data_dir = project_root / "data" / "raw"
processed_dir = project_root / "data" / "processed"

processed_dir.mkdir(parents=True, exist_ok=True)


# 二、数据加载函数（优先支持 MySQL 视图，默认直读原始 CSV 保证零配置可复现）
def load_abtest_sessions() -> pd.DataFrame:
    """加载并发对半切流实验窗内的 /home 与 /lander-1 会话级明细数据。"""
    mysql_pwd = os.getenv("MYSQL_PASSWORD", "")

    if mysql_pwd:
        mysql_user = os.getenv("MYSQL_USER", "root")
        mysql_host = os.getenv("MYSQL_HOST", "localhost")
        mysql_port = os.getenv("MYSQL_PORT", "3306")
        # 逐项传入连接参数，避免密码中的特殊字符被当作地址分隔符。
        conn_url = URL.create(
            "mysql+pymysql", username=mysql_user, password=mysql_pwd,
            host=mysql_host, port=int(mysql_port), database="maven_fuzzy_factory",
            query={"charset": "utf8mb4"},
        )
        engine = create_engine(conn_url)
        query = "select * from vw_abtest_landing_sessions;"
        df = pd.read_sql(query, engine)
        print(f"[数据源] 已从 MySQL 视图读取实验会话 {len(df):,} 条")
        return df

    # 未设置数据库密码时，按完全一致的口径从 data/raw/ 提取实验数据
    sessions = pd.read_csv(
        raw_data_dir / "website_sessions.csv",
        keep_default_na=False,  # 保留原始 'NULL' 字符串便于严格过滤
    )
    pageviews = pd.read_csv(
        raw_data_dir / "website_pageviews.csv",
        usecols=["website_pageview_id", "created_at", "website_session_id", "pageview_url"],
    )
    orders = pd.read_csv(
        raw_data_dir / "orders.csv",
        usecols=["order_id", "website_session_id", "price_usd"],
    )

    # 严格限定在 /lander-1 上线且并发对半切流的有效时间窗（2012-06-19 ~ 2012-07-28）
    window_pv = pageviews[
        (pageviews["website_pageview_id"] >= 23504)
        & (pageviews["created_at"] < "2012-07-29 00:00:00")
    ].sort_values(["website_session_id", "website_pageview_id"])

    # 按会话聚合：提取首次落地页路径与总浏览页数
    lp_summary = window_pv.groupby("website_session_id", as_index=False).agg(
        landing_page=("pageview_url", "first"),
        session_pv_cnt=("website_pageview_id", "count"),
    )

    # 筛选 gsearch 非品牌首次访问且落在实验对照页面上的会话
    target_sessions = sessions[
        (sessions["utm_source"] == "gsearch")
        & (sessions["utm_campaign"] == "nonbrand")
        & (sessions["is_repeat_session"] == 0)
    ][["website_session_id", "created_at", "device_type"]]

    merged = target_sessions.merge(lp_summary, on="website_session_id", how="inner")
    merged = merged[merged["landing_page"].isin(["/home", "/lander-1"])].copy()
    merged = merged.merge(orders, on="website_session_id", how="left")

    merged["is_bounced"] = (merged["session_pv_cnt"] == 1).astype(int)
    merged["is_converted"] = merged["order_id"].notna().astype(int)
    merged["order_revenue_usd"] = merged["price_usd"].fillna(0.0)  # 订单金额缺失补 0
    merged["session_date"] = pd.to_datetime(merged["created_at"]).dt.date
    print(f"[数据源] 已从原始 CSV 提取并发实验窗会话 {len(merged):,} 条")
    return merged


# 三、SRM 分流比例校验（卡方拟合优度检验）
def run_srm_check(df: pd.DataFrame) -> pd.DataFrame:
    """检验对照组（/home）与实验组（/lander-1）是否符合 50:50 随机分流。"""
    scopes = [
        ("整体 (Overall)", df),
        ("桌面端 (Desktop)", df[df["device_type"] == "desktop"]),
        ("移动端 (Mobile)", df[df["device_type"] == "mobile"]),
    ]
    rows = []
    for label, sub_df in scopes:
        n_ctrl = int((sub_df["landing_page"] == "/home").sum())  # 对照组会话数
        n_treat = int((sub_df["landing_page"] == "/lander-1").sum())
        n_total = n_ctrl + n_treat  # 总样本量
        expected = [n_total / 2.0, n_total / 2.0]
        chi2_stat, p_val = stats.chisquare([n_ctrl, n_treat], f_exp=expected)
        rows.append(
            {
                "segment": label,
                "control_n": n_ctrl,  # /home 样本量
                "treatment_n": n_treat,  # /lander-1 样本量
                "control_share_pct": round(n_ctrl / n_total * 100, 2),  # 对照组占比
                "treatment_share_pct": round(n_treat / n_total * 100, 2),  # 实验组占比
                "chi2_stat": round(float(chi2_stat), 4),
                "srm_p_value": round(float(p_val), 4),
                "srm_status": "PASS" if p_val > 0.01 else "FAIL",  # p>0.01 无分流异常
            }
        )
    return pd.DataFrame(rows)


# 四、核心指标与护栏指标统计检验（双样本比例 Z 检验 + Welch t 检验）
def run_ab_hypothesis_tests(df: pd.DataFrame) -> pd.DataFrame:
    """计算跳出率（主指标）与转化率/客单价（护栏指标）的统计显著性与置信区间。"""
    scopes = [
        ("整体 (Overall)", df),
        ("桌面端 (Desktop)", df[df["device_type"] == "desktop"]),
        ("移动端 (Mobile)", df[df["device_type"] == "mobile"]),
    ]
    results = []

    for label, sub_df in scopes:
        ctrl = sub_df[sub_df["landing_page"] == "/home"]  # 对照组切片
        treat = sub_df[sub_df["landing_page"] == "/lander-1"]

        # 1. 比例指标检验：主指标跳出率（is_bounced）与护栏指标转化率（is_converted）
        prop_metrics = [
            ("跳出率 (Bounce Rate)", "主指标", "is_bounced"),
            ("下单转化率 (CVR)", "护栏指标", "is_converted"),
        ]
        for metric_name, metric_role, col in prop_metrics:
            c_cnt = int(ctrl[col].sum())  # 对照组发生次数
            t_cnt = int(treat[col].sum())
            c_n = len(ctrl)  # 对照组总会话数
            t_n = len(treat)

            c_rate = c_cnt / c_n  # 对照组转化/跳出比例
            t_rate = t_cnt / t_n
            diff_pp = (t_rate - c_rate) * 100  # 绝对变化幅度（百分点 pp）
            rel_lift = (t_rate - c_rate) / c_rate * 100 if c_rate else 0.0

            # 双侧两样本比例 Z 检验
            z_stat, p_val = proportions_ztest([t_cnt, c_cnt], [t_n, c_n])
            c_low, c_high = proportion_confint(c_cnt, c_n, alpha=0.05, method="normal")
            t_low, t_high = proportion_confint(t_cnt, t_n, alpha=0.05, method="normal")

            results.append(
                {
                    "segment": label,
                    "metric_name": metric_name,
                    "metric_role": metric_role,
                    "control_n": c_n,
                    "treatment_n": t_n,
                    "control_value": round(c_rate * 100, 2),
                    "treatment_value": round(t_rate * 100, 2),
                    "diff_abs": round(diff_pp, 2),
                    "rel_lift_pct": round(rel_lift, 2),
                    "ctrl_ci_half_width": round((c_high - c_low) / 2 * 100, 2),
                    "treat_ci_half_width": round((t_high - t_low) / 2 * 100, 2),
                    "stat_test": "Two-sample Z-test",
                    "test_stat": round(float(z_stat), 4),
                    "p_value": float(p_val),
                    "is_significant": "是 (p < 0.05)" if p_val < 0.05 else "否 (n.s.)",
                }
            )

        # 2. 连续型护栏指标检验：成交订单客单价 AOV（Welch 异方差 t 检验）
        c_aov = ctrl.loc[ctrl["is_converted"] == 1, "order_revenue_usd"]
        t_aov = treat.loc[treat["is_converted"] == 1, "order_revenue_usd"]
        c_mean = float(c_aov.mean())
        t_mean = float(t_aov.mean())
        # 实验期内为单品销售，订单金额均为 49.99（零方差时避免浮点误差警告）
        if c_aov.std(ddof=1) < 1e-9 and t_aov.std(ddof=1) < 1e-9:
            t_stat, p_val_aov = 0.0, 1.0
        else:
            t_stat, p_val_aov = stats.ttest_ind(t_aov, c_aov, equal_var=False)

        results.append(
            {
                "segment": label,
                "metric_name": "客单价 (AOV, USD)",
                "metric_role": "护栏指标",
                "control_n": len(c_aov),
                "treatment_n": len(t_aov),
                "control_value": round(c_mean, 2),
                "treatment_value": round(t_mean, 2),
                "diff_abs": round(t_mean - c_mean, 2),
                "rel_lift_pct": round((t_mean - c_mean) / c_mean * 100, 2),
                "ctrl_ci_half_width": round(float(c_aov.sem() * 1.96), 2),
                "treat_ci_half_width": round(float(t_aov.sem() * 1.96), 2),
                "stat_test": "Welch t-test",
                "test_stat": round(float(t_stat), 4),
                "p_value": float(p_val_aov),
                "is_significant": "是 (p < 0.05)" if p_val_aov < 0.05 else "否 (n.s.)",
            }
        )

    return pd.DataFrame(results)


# 七、主执行入口
def main() -> None:
    df = load_abtest_sessions()  # 步骤 1：加载并发实验数据
    srm_df = run_srm_check(df)  # 步骤 2：SRM 分流校验
    ab_df = run_ab_hypothesis_tests(df)

    # 合并输出结构化汇总表（UTF-8-SIG 编码，Excel 打开中文不乱码）
    summary_path = processed_dir / "abtest_summary.csv"
    ab_df.to_csv(summary_path, index=False, encoding="utf-8-sig")

    srm_path = processed_dir / "abtest_srm_check.csv"
    srm_df.to_csv(srm_path, index=False, encoding="utf-8-sig")


    print("\n=== SRM 分流校验结果 ===")
    print(srm_df.to_string(index=False))
    print("\n=== A/B 测试主指标与护栏指标假设检验结果 ===")
    display_cols = [
        "segment",
        "metric_name",
        "metric_role",
        "control_value",
        "treatment_value",
        "diff_abs",
        "p_value",
        "is_significant",
    ]
    print(ab_df[display_cols].to_string(index=False))
    print(f"\n[完成] 汇总表已保存至：{summary_path}")


if __name__ == "__main__":
    main()
