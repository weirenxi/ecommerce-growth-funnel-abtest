# 电商渠道、转化漏斗与增长分析 · Power BI

## 一、查看与刷新

直接打开 [maven_growth_dashboard.pbix](./maven_growth_dashboard.pbix) 查看已保存的数据。

更新数据时，在项目根目录运行 `python python/run_all.py`。在 Power BI Desktop 的「数据源设置」中选择 `data/processed/maven_bi_reporting_pack.xlsx`，然后单击「刷新」。

### 关键指标核对

报表中的「年化净利增量」指按毛利口径估算的改善额，未扣实施成本和期间费用。CSV 包含 TOTAL 合计行，工作簿只导出四项明细，核对时不能重复累加。

1. 清除页面筛选和图表联动选择。先核对经营总览中的 472,871 次会话和 32,313 笔订单，再进入转化漏斗定位流失步骤。
2. 用 `data/processed/abtest_summary.csv` 交叉核对专题结果。全站 6.83% 与实验组 4.00% 使用不同人群。不要直接比较两个数字来评价改版。
3. 如果结果仍有偏差，回到导入表检查样本。原版 2,295 次，新版 2,350 次。若合计超过 4,645，先查是否把多次浏览当成多次访问。

## 二、模型与指标

语义模型共包含 23 张表：其中 22 张为来自 Excel 工作簿的业务与专题汇总表，另加 1 张专用度量值表 `核心指标`（包含 88 项中文度量值公式，无任何孤立表）。四张日粒度事实表通过一对多单向关系连接至统一日期维度表 `bi_dim_date`：

- `bi_dim_date[date_key]`（一侧）关联至 `bi_daily_overview[session_date]`（多侧）
- `bi_dim_date[date_key]`（一侧）关联至 `bi_funnel_daily[session_date]`（多侧）
- `bi_dim_date[date_key]`（一侧）关联至 `bi_funnel_steps[session_date]`（多侧）
- `bi_dim_date[date_key]`（一侧）关联至 `bi_product_daily[order_date]`（多侧）

其余 17 张专题汇总表（`abtest_summary`、`billing_abtest_summary`、`cohort_retention_matrix`、`business_impact_sizing`、`bi_cross_sell_matrix`、`bi_cross_sell_rollout`、`bi_quarterly_growth`、`bi_channel_attribution`、`bi_lander_evolution`、`bi_product_funnel`、`bi_weekday_hour_staffing`、`bi_repeat_interval_ltv`、`bi_mobile_logit_and_refund_spike`、`bi_ad_creative_seasonality`、`bi_session_dwell_and_exit`、`bi_pnl_waterfall_refund_lag`、`bi_user_cohort`）连同 1 张日期维度表 `bi_dim_date` 各自精准支撑对应页面图表或核心度量值，实现全模型零孤立表。

PBIX 的「核心指标」表内全部主要中文指标清单：

### 2.1 经营总盘、渠道与转化漏斗指标

```dax
总会话数 = SUM('bi_daily_overview'[sessions])
独立访客数 = SUM('bi_daily_overview'[unique_users])
总订单数 = SUM('bi_daily_overview'[orders])
整体转化率 = DIVIDE([总订单数], [总会话数], 0)
总营收(美元) = SUM('bi_daily_overview'[gross_revenue_usd])
付费渠道营收 = CALCULATE([总营收(美元)], 'bi_daily_overview'[is_paid_channel] = 1)
免费渠道营收 = CALCULATE([总营收(美元)], 'bi_daily_overview'[is_paid_channel] = 0)
客单价(美元) = DIVIDE([总营收(美元)], [总订单数], 0)
单次访问营收(美元) = DIVIDE([总营收(美元)], [总会话数], 0)
桌面端转化率 = CALCULATE([整体转化率], 'bi_daily_overview'[device_type] = "desktop")
移动端转化率 = CALCULATE([整体转化率], 'bi_daily_overview'[device_type] = "mobile")
商详至加购流失率 = 1 - DIVIDE([漏斗4_购物车], [漏斗3_商品详情], 0)
网站跳出率 = DIVIDE(SUM('bi_funnel_daily'[bounced_sessions]), [漏斗1_进站会话], 0)
结账实验转化率 = DIVIDE(SUM('billing_abtest_summary'[orders]), SUM('billing_abtest_summary'[billing_sessions]), 0)
结账实验单会话营收 = DIVIDE(SUM('billing_abtest_summary'[total_revenue_usd]), SUM('billing_abtest_summary'[billing_sessions]), 0)
```

### 2.2 商品盈利、搭售扩品与客户复购指标

```dax
售出总件数 = SUM('bi_product_daily'[items_sold])
主销商品件数 = SUM('bi_product_daily'[primary_items])
交叉搭售件数 = SUM('bi_product_daily'[cross_sell_items])
退款总件数 = SUM('bi_product_daily'[items_refunded])
商品退款率 = DIVIDE([退款总件数], [售出总件数], 0)
商品总营收 = SUM('bi_product_daily'[gross_revenue_usd])
商品退款总额 = SUM('bi_product_daily'[refund_amount_usd])
商品净营收 = SUM('bi_product_daily'[net_revenue_usd])
商品总成本 = SUM('bi_product_daily'[cogs_usd])
毛利率(未扣退款) = DIVIDE([商品总营收] - [商品总成本], [商品总营收], 0)
真实净毛利额 = SUM('bi_product_daily'[net_margin_usd])
真实净毛利率 = DIVIDE([真实净毛利额], [商品总营收], 0)
退款降低毛利(个百分点) = ([毛利率(未扣退款)] - [真实净毛利率]) * 100
搭售上线后客单价 = CALCULATE(DIVIDE(SUMX('bi_cross_sell_rollout', 'bi_cross_sell_rollout'[orders] * 'bi_cross_sell_rollout'[avg_order_value_usd]), SUM('bi_cross_sell_rollout'[orders]), 0), 'bi_cross_sell_rollout'[period] = "Post_Cart_CrossSell (2013-09-25~10-25)")
基准年化净利增量 = SUM('business_impact_sizing'[base_net_margin_usd])
新增客户总数 = SUM('bi_user_cohort'[new_users])
回访客户占比 = DIVIDE([回访客户数], [新增客户总数], 0)
复购客户占比 = DIVIDE([复购客户数], [新增客户总数], 0)
第1月留存(%) = DIVIDE(SUMX('cohort_retention_matrix', 'cohort_retention_matrix'[cohort_users] * 'cohort_retention_matrix'[M1_pct]), SUM('cohort_retention_matrix'[cohort_users]), 0)
第2月留存(%) = DIVIDE(SUMX('cohort_retention_matrix', 'cohort_retention_matrix'[cohort_users] * 'cohort_retention_matrix'[M2_pct]), SUM('cohort_retention_matrix'[cohort_users]), 0)
第3月留存(%) = DIVIDE(SUMX('cohort_retention_matrix', 'cohort_retention_matrix'[cohort_users] * 'cohort_retention_matrix'[M3_pct]), SUM('cohort_retention_matrix'[cohort_users]), 0)
第4月留存(%) = DIVIDE(SUMX('cohort_retention_matrix', 'cohort_retention_matrix'[cohort_users] * 'cohort_retention_matrix'[M4_pct]), SUM('cohort_retention_matrix'[cohort_users]), 0)
```

### 2.3 专题归因、排班、创意素材与损益指标

```dax
分时段总会话数 = SUM('bi_weekday_hour_staffing'[sessions])
分时段转化率(%) = DIVIDE([分时段总订单数], [分时段总会话数], 0) * 100
渠道单客累计净营收(美元) = CALCULATE(AVERAGE('bi_repeat_interval_ltv'[metric_secondary]), 'bi_repeat_interval_ltv'[section_type] = "2_渠道全周期净LTV")
多因素独立影响倍数 = CALCULATE(AVERAGE('bi_mobile_logit_and_refund_spike'[metric_val]), 'bi_mobile_logit_and_refund_spike'[section_type] = "1_多因素Logit独立归因")
创意转化率(%) = DIVIDE(SUM('bi_ad_creative_seasonality'[orders]) * 100, SUM('bi_ad_creative_seasonality'[sessions]), 0)
创意单会话营收 = DIVIDE(SUM('bi_ad_creative_seasonality'[revenue_usd]), SUM('bi_ad_creative_seasonality'[sessions]), 0)
未成单离站页会话数 = CALCULATE(SUM('bi_session_dwell_and_exit'[sessions]), 'bi_session_dwell_and_exit'[section_type] = "2_未下单末跳页面分布")
损益构成金额(美元) = SUM('bi_pnl_waterfall_refund_lag'[amount_usd])
损益净占比(%) = AVERAGE('bi_pnl_waterfall_refund_lag'[share_pct])
退款周期平均天数 = AVERAGE('bi_pnl_waterfall_refund_lag'[metric_extra])
最新季度转化率 = CALCULATE([季度转化率(%)], 'bi_quarterly_growth'[year_quarter] = "2015Q1")
最新季度单会话营收 = CALCULATE([季度单会话营收], 'bi_quarterly_growth'[year_quarter] = "2015Q1")
最新季度自有品牌占比 = CALCULATE(DIVIDE(SUM('bi_quarterly_growth'[owned_brand_sessions]) * 100, SUM('bi_quarterly_growth'[sessions]), 0), 'bi_quarterly_growth'[year_quarter] = "2015Q1")
归因净偏差订单数 = SUM('bi_channel_attribution'[order_diff_lt_minus_ft])
第五代落地页转化率 = CALCULATE([落地页转化率(%)], 'bi_lander_evolution'[landing_page] = "/lander-5")
```

其余辅助度量值（如保守与乐观年化净利增量、各步骤漏斗会话数、首触与末触订单数、高峰班次占比、主力款与轻量款加购率、30 天内累计回访、会话平均浏览页数与中位停留分钟等）均统一收口在 `核心指标` 表内，合计共 88 项中文度量值。

---

## 三、报表页面

全部 7 个页面均采用左侧垂直页面导航栏配合全局筛选器，右侧释放完整宽幅区域展示重点指标卡片、核心对比图表与中文明细表：

| 页序 | 页面名称 | 左侧筛选条件 | 核心指标卡与可视化组件 |
| :---: | :--- | :--- | :--- |
| 第 1 页 | 经营总览 | 年份、渠道 | 5 张重点指标卡（总访问次数、整体转化率、总订单数、商品总销售额、年化净利增量）、月度访问量与转化率趋势组合图、各优化措施年化净利增量排名条形图、分年度核心经营指标汇总表、各渠道销售额排行条形图。 |
| 第 2 页 | 渠道分析 | 年份、设备类型 | 4 张重点指标卡（筛选范围访问量、桌面端转化率、移动端转化率、单次访问营收）、各渠道访问量分布条形图、各渠道桌面端与移动端转化率对比柱状图、广告素材与年度季节性明细表、周一至周日转化率分布条形图。 |
| 第 3 页 | 转化漏斗 | 年份、渠道、设备类型 | 4 张重点指标卡（进站访问次数、最终成单次数、全站单页跳出率、商详至加购流失率）、全站点击流转化漏斗、结账页改版前后转化率对比柱状图、未下单访问离站页面分布条形图、落地页改版前后对照汇总表。 |
| 第 4 页 | 商品盈利 | 年份、商品 | 4 张重点指标卡（商品总销售额、扣退款后净毛利、扣退款后净毛利率、搭售上线后客单价）、各商品毛利率与扣退后净毛利率对比柱状图、各商品主销与搭售销量对比条形图、商品盈利与退款核算明细表、各商品作为搭售配件销量排行条形图。 |
| 第 5 页 | 客户复购 | 首次访问月份 | 4 张重点指标卡（独立访客总数、回访用户占比、多单复购客户占比、客户累计销售额）、月度新增访客与回访人数面积趋势图、各获客渠道单客累计净营收排行条形图、首访客户前四个月留存率明细表、分月首访客户次月与第三月留存率折线图。 |
| 第 6 页 | 退款监控 | 年份、商品 | 4 张重点指标卡（售出商品总件数、退款商品总件数、综合商品退款率、累计退款金额）、各商品月度退款率趋势折线图、月度退款金额趋势面积图、损益构成与退款周期汇总表、下单转化独立影响因素倍数排行条形图。 |
| 第 7 页 | 增长归因 | 季度、落地页 | 4 张重点指标卡（2015 年第一季度转化率、单次访问营收、自有流量占比、第五代落地页转化率）、分季度单次访问营收与转化率趋势组合图、渠道订单统计口径差值对比条形图、各商品详情页后续转化明细表、各版本落地页下单转化率排行条形图。 |

---
