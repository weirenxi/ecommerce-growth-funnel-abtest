use maven_fuzzy_factory;
set names utf8mb4;

-- 1. 广告创意素材效率与完整年度（2013-2014）月度季节性对比视图
create or replace view vw_bi_ad_creative_seasonality as
with creative_perf as (
    select
        '1_广告创意素材效率' as section_type,
        coalesce(nullif(ws.utm_content, ''), 'direct/organic') as segment_label,
        count(distinct ws.website_session_id) as sessions,
        count(distinct o.order_id) as orders,
        round(count(distinct o.order_id) / nullif(count(distinct ws.website_session_id), 0) * 100.0, 3) as cvr_pct,
        round(coalesce(sum(o.price_usd), 0.0) / nullif(count(distinct ws.website_session_id), 0), 3) as rps_usd,
        round(coalesce(sum(o.price_usd), 0.0), 2) as revenue_usd
    from website_sessions ws
    left join orders o
        on ws.website_session_id = o.website_session_id
    group by coalesce(nullif(ws.utm_content, ''), 'direct/organic')
),
full_year_month as (
    select
        '2_完整年度季节性波峰' as section_type,  -- 标识第二分段为同口径月度季节性
        concat(lpad(month(ws.created_at), 2, '0'), '月') as segment_label,
        count(distinct ws.website_session_id) as sessions,
        count(distinct o.order_id) as orders,
        round(count(distinct o.order_id) / nullif(count(distinct ws.website_session_id), 0) * 100.0, 3) as cvr_pct,
        round(coalesce(sum(o.price_usd), 0.0) / nullif(count(distinct ws.website_session_id), 0), 3) as rps_usd,
        round(coalesce(sum(o.price_usd), 0.0), 2) as revenue_usd
    from website_sessions ws  -- 仅纳入完整 12 个月的两年剔除残年偏差
    left join orders o
        on ws.website_session_id = o.website_session_id
    where year(ws.created_at) in (2013, 2014)
    group by month(ws.created_at)
)
select section_type, segment_label, sessions, orders, cvr_pct, rps_usd, revenue_usd
from creative_perf
union all  -- 合并完整年度季节性对照分布
select section_type, segment_label, sessions, orders, cvr_pct, rps_usd, revenue_usd
from full_year_month;

-- 2. 会话浏览深度、停留时长及未成交离站页面诊断视图
create or replace view vw_bi_session_dwell_and_exit as
with session_span as (
    select
        wp.website_session_id,  -- 进站会话唯一标识主键
        count(*) as pv_cnt,
        timestampdiff(second, min(wp.created_at), max(wp.created_at)) / 60.0 as dwell_min,
        substring_index(
            group_concat(wp.pageview_url order by wp.website_pageview_id desc separator '|'),
            '|',
            1
        ) as exit_url
    from website_pageviews wp
    group by wp.website_session_id  -- 按会话唯一键聚合成单行深度指标
),
session_tagged as (
    select
        s.website_session_id,
        s.pv_cnt,
        s.dwell_min,
        s.exit_url,
        case when o.order_id is not null then 1 else 0 end as is_converted
    from session_span s
    left join orders o
        on s.website_session_id = o.website_session_id
),
depth_compare as (
    select
        '1_下单与未下单深度对比' as section_type,  -- 标识第一分段为成单与流失深度对照
        case when is_converted = 1 then '已下单会话' else '未下单会话' end as segment_label,
        count(*) as sessions,  -- 统计各组样本会话量
        round(count(*) * 100.0 / nullif(sum(count(*)) over (), 0), 2) as share_pct,
        round(avg(pv_cnt), 2) as avg_pv,
        round(avg(dwell_min), 2) as avg_dwell_min
    from session_tagged
    group by is_converted
),
nonconv_exit as (
    select  -- 汇总各主要页面离站流失占比
        '2_未下单末跳页面分布' as section_type,
        exit_url as segment_label,
        count(*) as sessions,
        round(count(*) * 100.0 / nullif(sum(count(*)) over (), 0), 2) as share_pct,
        round(avg(pv_cnt), 2) as avg_pv,
        round(avg(dwell_min), 2) as avg_dwell_min
    from session_tagged
    where is_converted = 0  -- 筛选未产生下单的会话样本
    group by exit_url  -- 按最后离开页面汇总数量与占比
)
select section_type, segment_label, sessions, share_pct, avg_pv, avg_dwell_min
from depth_compare
union all
select section_type, segment_label, sessions, share_pct, avg_pv, avg_dwell_min
from nonconv_exit;

-- 3. 三年损益净毛利瀑布核算与退款时滞/售后复购留存视图
create or replace view vw_bi_pnl_waterfall_refund_lag as  -- 创建损益净毛利瀑布与退款周期视图
with pnl_totals as (  -- 按明细级汇总三年总营收、采购成本与退款支出
    select  -- 计算总营收、BOM成本、毛利、退款与净毛利
        count(distinct oi.order_item_id) as item_cnt,
        round(sum(oi.price_usd), 2) as gross_revenue_usd,
        round(sum(oi.cogs_usd), 2) as cogs_usd,
        round(sum(oi.price_usd - oi.cogs_usd), 2) as gross_margin_usd,  -- 扣退款前账面毛利额
        round(coalesce(sum(r.refund_amount_usd), 0.0), 2) as refund_usd,
        round(sum(oi.price_usd - oi.cogs_usd) - coalesce(sum(r.refund_amount_usd), 0.0), 2) as net_margin_usd
    from order_items oi
    left join order_item_refunds r  -- 关联退货退款流水扣减售后损失
        on oi.order_item_id = r.order_item_id  -- 按商品明细唯一键左连接退货表
),
refund_timing as (  -- 计算下单至申请退款经过天数并切分时滞分档
    select
        r.order_item_refund_id,
        timestampdiff(hour, oi.created_at, r.created_at) / 24.0 as lag_days  -- 下单至申请退款经过天数
    from order_item_refunds r
    inner join order_items oi
        on r.order_item_id = oi.order_item_id
),
lag_buckets as (  -- 统计四大退款周期区间占比
    select
        '2_退款受理周期分布' as section_type,
        case
            when lag_days <= 3 then '0-3天快速退款'  -- 下单三天内快速申请退货
            when lag_days <= 7 then '4-7天周内退款'
            when lag_days <= 14 then '8-14天常规退款'  -- 一至两周常规收货后退款
            else '15天以上长尾退款'
        end as item_label,
        count(*) as sample_cnt,
        0.00 as amount_usd,
        round(count(*) * 100.0 / nullif(sum(count(*)) over (), 0), 2) as share_pct
    from refund_timing  -- 分箱聚合售后退款周期特征
    group by 2
)
select '1_三年损益净毛利瀑布' as section_type, '三年商品总营收' as item_label, item_cnt as sample_cnt,
       gross_revenue_usd as amount_usd, 100.00 as share_pct from pnl_totals  -- 瀑布第一阶：总营收基准
union all
select '1_三年损益净毛利瀑布', '商品采购成本', item_cnt,
       -cogs_usd, round(-cogs_usd * 100.0 / nullif(gross_revenue_usd, 0), 2) from pnl_totals
union all
select '1_三年损益净毛利瀑布', '账面毛利额', item_cnt,
       gross_margin_usd, round(gross_margin_usd * 100.0 / nullif(gross_revenue_usd, 0), 2) from pnl_totals
union all  -- 瀑布第四阶：退款金额扣减
select '1_三年损益净毛利瀑布', '退款金额扣减', item_cnt,
       -refund_usd, round(-refund_usd * 100.0 / nullif(gross_revenue_usd, 0), 2) from pnl_totals  -- 输出售后退款扣减行
union all
select '1_三年损益净毛利瀑布', '真实净毛利额', item_cnt,
       net_margin_usd, round(net_margin_usd * 100.0 / nullif(gross_revenue_usd, 0), 2) from pnl_totals
union all  -- 拼接售后退款周期分档结构
select section_type, item_label, sample_cnt, amount_usd, share_pct from lag_buckets;
