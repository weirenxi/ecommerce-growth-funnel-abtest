# 电商渠道、转化漏斗与增长分析

[一页简报](assets/executive_summary.pdf) · [分析报告](docs/business_report.md) · [数据说明](data/README.md) · [指标字典](data/metric_dictionary.md) · [Power BI 报表](powerbi/maven_growth_dashboard.pbix)

## 一、核心经营结论

**建议保留原首页，先在桌面端复验新版落地页。**

4,645 次会话中，跳出率从 58.56% 降至 53.15%。下单率从 3.22% 变为 4.00%，但 p = 0.157，尚不能确认成交改善。

---

## 二、数据来源与分析范围

**数据范围**　2012 年 3 月至 2015 年 3 月，Maven Fuzzy Factory 的 6 张业务表记录了 394,318 位访客的 472,871 次会话、1,188,124 次页面浏览和 32,313 笔订单。

**分析方法**　用 MySQL 还原访问来源，按会话重建七步购物漏斗。用 Python 比较新旧页面的跳出率和下单率，再按商品核算 40,025 件售出商品及 1,731 笔退货记录对应的毛利。

**复核依据**　[SQL 明细口径](sql/05_funnel_analysis.sql) · [分析代码](python/01_abtest_landing_page.py) · 结果表 `data/processed/abtest_summary.csv`

---

## 三、关键分析结果

**落地页实验**　桌面端下单率由 3.95% 升至 4.65%。移动端两组分别只有 5 笔和 10 笔订单，样本不足以支持全面放量。

![落地页实验](assets/fig01_abtest_bounce_rate.png)

**购物漏斗**　210,214 次商品详情页访问中，94,953 次进入购物车，流失率为 54.83%。优先检查详情页的加购入口。

![购物漏斗](assets/fig04_seven_step_funnel.png)

**利润测算**　按 2014 年 108,182 次详情页会话测算，若加购率提高 3.5 个百分点，预计新增毛利 52,746 美元，尚未扣除实施成本。

![利润测算](assets/fig08_business_impact_sizing.png)

---

## 四、业务决策与试点方案

**首页改版**　建议由增长产品、数据分析共同评估。以下为拟议试点，尚未上线。

```mermaid
flowchart LR
    A["核对分流与会话口径"] --> B["比较跳出率与下单率"] --> C["核验每次访问营收"] --> D["决定首页发布范围"]
```

**决策依据**　新版落地页的跳出率下降 5.41 个百分点，下单率差异的 p 值为 0.157。建议先在桌面端开展小流量复验。

**验证与回退条件**　产品团队按用户随机分组。只有跳出率下降、下单率差值的置信区间下限高于预设非劣界值，且每次访问营收达标，才扩大流量。

[查看方案对比](docs/business_report.md#首页改版的发布条件) · [查看试点分组、指标与复盘规则](docs/business_report.md#试点复盘记录)

---

## 五、项目目录与分析流程

```text
├── assets/    分析图表与管理层简报
├── data/      数据说明、指标字典与复算规则
├── docs/      正式报告与交互看板
├── powerbi/   PBIX 报表与刷新说明
├── python/    数据处理、建模与工作簿导出
└── sql/       建表、清洗与业务查询
```

[查看数据流与核验节点](assets/analysis_flow.svg)

---

## 六、查看与复现

**查看结果**　下载仓库后，用浏览器打开 [交互看板](docs/index.html)，或在 Power BI Desktop 中打开 [PBIX 报表](powerbi/maven_growth_dashboard.pbix)。查看已有结果无需安装 Python 或 MySQL。

**重新计算**　按[数据说明](data/README.md)准备 6 份 CSV，放入 `data/raw/`。在项目根目录运行以下命令。

```bash
python -m pip install -r requirements.txt
python python/run_all.py --check-only
python python/run_all.py
```

结果写入 `data/processed/`。按[报表说明](powerbi/README.md)刷新工作簿连接。图表、简报和网页保留发布时的分析结果。

**MySQL 8.4（可选）**　在独立数据库中执行，先核对导入路径和已有表。按编号执行 01 至 14。

### 数据与许可

代码与文档采用 [MIT License](LICENSE)。分析使用 Maven Fuzzy Factory 公开数据，使用条件见[数据说明](data/README.md)。试点方案与情景测算均基于历史样本，实际效果需经线上验证。
