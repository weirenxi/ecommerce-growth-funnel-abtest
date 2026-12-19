/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、全站整体经营大盘总览（核对整体转化率 6.83%） */
select
    -- 统计全站总访问会话数（472,871）
    count(distinct s.website_session_id) as total_sessions,
    -- 统计去重独立访客数
    count(distinct s.user_id) as unique_users,
    -- 统计全站总成交订单数（32,313）
    count(distinct o.order_id) as total_orders,
    -- 计算整体会话转化率百分比（预期 6.83%）
    round(
        count(distinct o.order_id) * 100.0
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as overall_cvr_pct,
    -- 汇总全站商品销售总营收（美元）
    round(coalesce(sum(o.price_usd), 0), 2) as total_revenue_usd,
    -- 计算客单价（总营收 / 总订单数）
    round(
        coalesce(sum(o.price_usd), 0)
        / nullif(count(distinct o.order_id), 0),
        2
    ) as aov_usd,
    -- 计算单次会话营收（总营收 / 总会话数）
    round(
        coalesce(sum(o.price_usd), 0)
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as rev_per_session_usd
from vw_sessions_cleaned s
left join orders o  -- 左连接订单主表保留未成单会话
    on s.website_session_id = o.website_session_id;


/* 三、七大标准化渠道效率与单次会话营收对比 */
with channel_agg as (
    select
        s.channel_group,
        s.channel_group_cn,
        s.is_paid_channel,
        -- 统计该渠道访问会话数
        count(distinct s.website_session_id) as sessions,
        -- 统计该渠道成交订单数
        count(distinct o.order_id) as orders,
        -- 汇总该渠道订单总营收（美元）
        round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd
    from vw_sessions_cleaned s
    left join orders o
        on s.website_session_id = o.website_session_id
    -- 按渠道编码、中文名称及付费标识分组
    group by s.channel_group, s.channel_group_cn, s.is_paid_channel
)
select
    channel_group_cn,
    if(is_paid_channel = 1, '付费', '免费') as traffic_type,
    sessions,
    -- 计算该渠道会话数占全站总流量的百分比（使用窗口函数求和）
    round(sessions * 100.0 / nullif(sum(sessions) over (), 0), 2) as session_share_pct,
    orders,
    -- 计算渠道会话转化率（%）
    round(orders * 100.0 / nullif(sessions, 0), 2) as cvr_pct,
    revenue_usd,  -- 订单总营收（美元）
    -- 计算客单价（美元）
    round(revenue_usd / nullif(orders, 0), 2) as aov_usd,
    -- 计算单次会话营收（美元），衡量单流量变现效率
    round(revenue_usd / nullif(sessions, 0), 2) as rev_per_session_usd
from channel_agg
order by sessions desc;


/* 四、桌面端 vs 移动端转化鸿沟对比（全站口径 & 核心渠道 gsearch_nonbrand） */
with device_scope_agg as (
    -- 第一部分：全站所有渠道分设备统计
    select
        '1_全站汇总' as analysis_scope,
        s.device_type,
        -- 统计设备会话数
        count(distinct s.website_session_id) as sessions,
        -- 统计设备订单数
        count(distinct o.order_id) as orders,
        -- 汇总设备营收（美元）
        round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd
    from vw_sessions_cleaned s
    left join orders o
        on s.website_session_id = o.website_session_id
    group by s.device_type

    union all  -- 纵向拼接核心主投渠道口径

    -- 第二部分：核心主投渠道 gsearch_nonbrand 分设备统计（核对 3.18% vs 8.22%）
    select
        '2_核心渠道(gsearch_nonbrand)' as analysis_scope,
        s.device_type,
        -- 统计该渠道分设备会话数
        count(distinct s.website_session_id) as sessions,
        -- 统计该渠道分设备订单数
        count(distinct o.order_id) as orders,
        -- 汇总该渠道分设备营收（美元）
        round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd
    from vw_sessions_cleaned s
    left join orders o
        on s.website_session_id = o.website_session_id
    -- 仅筛选占全站流量近六成的核心主投渠道
    where s.channel_group = 'gsearch_nonbrand'
    group by s.device_type
)
select
    analysis_scope,
    device_type,
    sessions,
    orders,
    -- 计算当前设备转化率（%），核心渠道移动端 3.18% vs 桌面端 8.22%
    round(orders * 100.0 / nullif(sessions, 0), 2) as cvr_pct,
    -- 使用窗口函数计算同范围下各设备与桌面端的转化率差值（个百分点）
    round(
        orders * 100.0 / nullif(sessions, 0)
        - max(
            if(
                device_type = 'desktop',
                orders * 100.0 / nullif(sessions, 0),
                null
            )
        ) over (partition by analysis_scope),
        2
    ) as diff_vs_desktop_pp,
    -- 计算单次会话营收（美元）
    round(revenue_usd / nullif(sessions, 0), 2) as rev_per_session_usd
from device_scope_agg
order by analysis_scope, device_type;


/* 五、渠道与设备端交叉效率矩阵（辅助识别各渠道移动端流失重点） */
select
    s.channel_group_cn,
    s.device_type,
    count(distinct s.website_session_id) as sessions,
    count(distinct o.order_id) as orders,
    -- 计算交叉分组转化率（%）
    round(
        count(distinct o.order_id) * 100.0
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as cvr_pct,
    -- 计算交叉分组单次会话营收（美元）
    round(
        coalesce(sum(o.price_usd), 0)
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as rev_per_session_usd
from vw_sessions_cleaned s
left join orders o
    on s.website_session_id = o.website_session_id
group by s.channel_group_cn, s.device_type
order by sessions desc;
