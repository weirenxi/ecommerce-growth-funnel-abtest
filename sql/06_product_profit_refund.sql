/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、各商品真实净毛利与退款率侵蚀评估（按 order_item_id 细粒度关联防重复） */
with product_item_agg as (  -- CTE：汇总各商品销量、营收、成本与退款
    select
        p.product_id,
        p.product_name,
        count(distinct oi.order_item_id) as items_sold,
        -- 统计作为主商品售出的件数
        sum(if(oi.is_primary_item = 1, 1, 0)) as primary_items,
        -- 统计作为搭售加购商品售出的件数
        sum(if(oi.is_primary_item = 0, 1, 0)) as cross_sell_items,
        -- 统计发生退货退款的件数
        count(distinct r.order_item_refund_id) as items_refunded,
        -- 汇总未扣退款的商品总营收（美元）
        round(sum(oi.price_usd), 2) as gross_revenue_usd,
        -- 汇总退款损失总额（美元）
        round(coalesce(sum(r.refund_amount_usd), 0), 2) as refund_amount_usd,
        -- 汇总商品销售总成本（美元）
        round(sum(oi.cogs_usd), 2) as cogs_usd
    from products p
    inner join order_items oi
        on p.product_id = oi.product_id
    left join order_item_refunds r  -- 按明细主键左连接退款表防膨胀
        on oi.order_item_id = r.order_item_id
    group by p.product_id, p.product_name
)
select
    product_id,
    product_name,
    items_sold,
    primary_items,
    cross_sell_items,
    items_refunded,  -- 退款件数
    -- 计算商品退款率（%），核对新品生日糖果熊猫达 6.04%
    round(items_refunded * 100.0 / nullif(items_sold, 0), 2) as refund_rate_pct,
    gross_revenue_usd,  -- 未扣退款总营收（美元）
    refund_amount_usd,  -- 退款金额（美元）
    -- 计算扣除退款后的净营收（美元）
    round(gross_revenue_usd - refund_amount_usd, 2) as net_revenue_usd,
    -- 计算未扣退款毛利率（%）
    round(
        (gross_revenue_usd - cogs_usd) * 100.0 / nullif(gross_revenue_usd, 0),
        2
    ) as gross_margin_pct,
    -- 计算扣除退款后的真实净毛利率（%）
    round(
        (gross_revenue_usd - refund_amount_usd - cogs_usd) * 100.0
        / nullif(gross_revenue_usd, 0),
        2
    ) as net_margin_pct,
    -- 计算退款对毛利率的侵蚀幅度（个百分点），生日糖果熊猫侵蚀 6.04 个百分点
    round(
        refund_amount_usd * 100.0 / nullif(gross_revenue_usd, 0),
        2
    ) as margin_erosion_pp,
    -- 计算真实净毛利额（美元）
    round(gross_revenue_usd - refund_amount_usd - cogs_usd, 2) as net_margin_usd,
    -- 使用窗口函数计算各商品净毛利占公司总净毛利的贡献度（%）
    round(
        (gross_revenue_usd - refund_amount_usd - cogs_usd) * 100.0
        / nullif(sum(gross_revenue_usd - refund_amount_usd - cogs_usd) over (), 0),
        2
    ) as net_margin_share_pct
from product_item_agg
order by net_margin_usd desc;


/* 三、单品月度退款率异动监控（识别质量退货波峰月份） */
with monthly_product_refund as (  -- CTE：按月与商品聚合销量与退款量
    select
        date_format(oi.created_at, '%Y-%m') as order_month,
        p.product_id,
        p.product_name,
        count(distinct oi.order_item_id) as monthly_items,
        count(distinct r.order_item_refund_id) as monthly_refunds,  -- 当月退款件数
        -- 计算当月退款率（%）
        round(
            count(distinct r.order_item_refund_id) * 100.0
            / nullif(count(distinct oi.order_item_id), 0),
            2
        ) as monthly_refund_rate_pct
    from order_items oi
    inner join products p
        on oi.product_id = p.product_id
    left join order_item_refunds r  -- 左连接退款表
        on oi.order_item_id = r.order_item_id
    group by date_format(oi.created_at, '%Y-%m'), p.product_id, p.product_name
)
select
    order_month,
    product_name,
    monthly_items,
    monthly_refunds,  -- 当月退款件数
    monthly_refund_rate_pct,  -- 当月退款率（%）
    -- 使用窗口函数计算该商品全周期月均退款率作为基准线
    round(
        avg(monthly_refund_rate_pct) over (partition by product_id),
        2
    ) as product_avg_refund_pct,
    -- 标记月度退款率大于 10% 的高风险预警月份
    if(monthly_refund_rate_pct >= 10.0, 'HIGH_RISK', 'NORMAL') as risk_flag
from monthly_product_refund  -- 读取月度退款监控 CTE
where monthly_refunds > 0  -- 仅展示发生过退款的月份
order by monthly_refund_rate_pct desc, order_month;  -- 按退款率由高到低定位最严重波峰


/* 四、主商品连带搭售贡献矩阵（Cross-Sell 分析） */
select
    p_main.product_name as primary_product_name,
    p_cross.product_name as cross_sell_product_name,
    count(distinct oi.order_item_id) as cross_sell_units,
    round(sum(oi.price_usd), 2) as cross_sell_revenue_usd,  -- 搭售增量营收（美元）
    -- 计算该搭售组合带来的增量毛利（美元）
    round(sum(oi.price_usd - oi.cogs_usd), 2) as cross_sell_gross_margin_usd
from orders o
inner join order_items oi
    on o.order_id = oi.order_id
    and oi.is_primary_item = 0
inner join products p_main
    on o.primary_product_id = p_main.product_id
inner join products p_cross
    on oi.product_id = p_cross.product_id
group by p_main.product_name, p_cross.product_name
order by cross_sell_units desc;
