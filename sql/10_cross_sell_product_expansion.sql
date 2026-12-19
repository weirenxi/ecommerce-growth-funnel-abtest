/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、查询 1：4×4 主商品与交叉搭售商品连带率矩阵 */
with primary_orders as (
    select
        o.primary_product_id,  -- 订单归因主商品编号
        count(distinct o.order_id) as primary_order_cnt
    from orders o
    group by o.primary_product_id
),
cross_sell_pairs as (
    select
        o.primary_product_id,
        oi.product_id as cross_sell_product_id,
        count(distinct o.order_id) as cross_sell_orders
    from orders o
    inner join order_items oi
        on o.order_id = oi.order_id
       and oi.is_primary_item = 0  -- 仅保留交叉加购明细行
    group by o.primary_product_id, oi.product_id
)
select
    po.primary_product_id,
    p1.product_name as primary_product_name,
    po.primary_order_cnt,
    cs.cross_sell_product_id,
    p2.product_name as cross_sell_product_name,
    coalesce(cs.cross_sell_orders, 0) as cross_sell_orders,
    round(
        coalesce(cs.cross_sell_orders, 0) * 100.0 / nullif(po.primary_order_cnt, 0),
        2
    ) as cross_sell_rate_pct
from primary_orders po
inner join products p1
    on po.primary_product_id = p1.product_id
left join cross_sell_pairs cs
    on po.primary_product_id = cs.primary_product_id
left join products p2
    on cs.cross_sell_product_id = p2.product_id
order by po.primary_product_id, cs.cross_sell_product_id;


/* 三、查询 2：单件订单与多件搭售订单客单价及真实净毛利对比 */
with order_economics as (  -- 按订单归并商品总件数、实收、成本与退款
    select
        o.order_id,  -- 订单唯一编号
        o.items_purchased,
        round(sum(oi.price_usd), 2) as order_gross_rev_usd,  -- 订单未扣退款总营收
        round(coalesce(sum(r.refund_amount_usd), 0), 2) as order_refund_usd,  -- 订单退款额
        round(sum(oi.cogs_usd), 2) as order_cogs_usd
    from orders o
    inner join order_items oi
        on o.order_id = oi.order_id
    left join order_item_refunds r
        on oi.order_item_id = r.order_item_id
    group by o.order_id, o.items_purchased
)
select
    case
        when items_purchased = 1 then '1_单件独立订单'
        else '2_多件搭售订单'
    end as basket_type,
    count(*) as order_cnt,
    round(count(*) * 100.0 / nullif(sum(count(*)) over (), 0), 2) as order_share_pct,  -- 订单占比（%）
    round(avg(items_purchased), 2) as avg_items_per_order,
    round(avg(order_gross_rev_usd), 2) as avg_order_value_usd,  -- 客单价 AOV（美元）
    round(avg(order_gross_rev_usd - order_refund_usd - order_cogs_usd), 2) as avg_net_margin_usd,  -- 单均真实净毛利（美元）
    round(sum(order_refund_usd) * 100.0 / nullif(sum(order_gross_rev_usd), 0), 2) as revenue_refund_rate_pct  -- 金额退款率（%）
from order_economics
group by
    case
        when items_purchased = 1 then '1_单件独立订单'
        else '2_多件搭售订单'
    end
order by basket_type;


/* 四、查询 3：多商品矩阵扩张季度趋势与防蚕食检验 */
select
    concat(year(o.created_at), '-Q', quarter(o.created_at)) as year_quarter,
    count(distinct o.order_id) as total_orders,
    round(avg(o.items_purchased), 3) as items_per_order,
    round(avg(o.price_usd), 2) as aov_usd,  -- 季度客单价（美元）
    round(sum(case when o.primary_product_id = 1 then o.price_usd else 0 end) * 100.0 / nullif(sum(o.price_usd), 0), 2) as p1_share_pct,  -- 主商品 Mr. Fuzzy 营收占比（%）
    round(sum(case when o.primary_product_id = 2 then o.price_usd else 0 end) * 100.0 / nullif(sum(o.price_usd), 0), 2) as p2_share_pct,  -- Forever Bear 占比（%）
    round(sum(case when o.primary_product_id = 3 then o.price_usd else 0 end) * 100.0 / nullif(sum(o.price_usd), 0), 2) as p3_share_pct,  -- Sugar Panda 占比（%）
    round(sum(case when o.primary_product_id = 4 then o.price_usd else 0 end) * 100.0 / nullif(sum(o.price_usd), 0), 2) as p4_share_pct  -- Mini Bear 占比（%）
from orders o
group by concat(year(o.created_at), '-Q', quarter(o.created_at))
order by year_quarter;
