/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、查询 1：13 个季度经营增长与流量结构演进（2012Q1 至 2015Q1） */
with session_clean as (
    select
        ws.website_session_id,  -- 会话唯一编号
        ws.user_id,  -- 用户唯一编号
        ws.created_at,
        concat(year(ws.created_at), 'Q', quarter(ws.created_at)) as year_quarter,
        ws.is_repeat_session,
        case
            when ws.utm_source = 'gsearch' and ws.utm_campaign = 'nonbrand' then 'gsearch_nonbrand'
            when ws.utm_source = 'bsearch' and ws.utm_campaign = 'nonbrand' then 'bsearch_nonbrand'
            when ws.utm_campaign = 'brand' then 'paid_brand_search'
            when ws.utm_source = 'socialbook' then 'paid_social'
            when (ws.utm_source is null or trim(ws.utm_source) in ('', 'NULL'))
                 and ws.http_referer is not null
                 and trim(ws.http_referer) not in ('', 'NULL') then 'organic_search'
            when (ws.utm_source is null or trim(ws.utm_source) in ('', 'NULL'))
                 and (ws.http_referer is null or trim(ws.http_referer) in ('', 'NULL')) then 'direct_type_in'
            else 'other'
        end as channel_group
    from website_sessions ws
)
select
    sc.year_quarter,
    count(sc.website_session_id) as sessions,
    count(o.order_id) as orders,
    round(count(o.order_id) * 100.0 / nullif(count(sc.website_session_id), 0), 2) as cvr_pct,
    round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd,  -- 季度总营收（美元）
    round(coalesce(sum(o.price_usd - o.cogs_usd), 0), 2) as margin_usd,  -- 季度毛利额（美元）
    round(coalesce(sum(o.price_usd), 0) / nullif(count(sc.website_session_id), 0), 2) as rps_usd,  -- 单次会话营收 RPS（美元）
    round(coalesce(sum(o.price_usd), 0) / nullif(count(o.order_id), 0), 2) as aov_usd,  -- 客单价 AOV（美元）
    sum(case when sc.channel_group in ('gsearch_nonbrand', 'bsearch_nonbrand', 'paid_social') then 1 else 0 end) as paid_nonbrand_sessions,
    sum(case when sc.channel_group in ('organic_search', 'direct_type_in', 'paid_brand_search') then 1 else 0 end) as owned_brand_sessions,
    round(
        sum(case when sc.channel_group in ('organic_search', 'direct_type_in', 'paid_brand_search') then 1 else 0 end) * 100.0
        / nullif(count(sc.website_session_id), 0),
        2
    ) as owned_brand_share_pct  -- 自有及品牌流量占比（%）
from session_clean sc
left join orders o
    on sc.website_session_id = o.website_session_id
group by sc.year_quarter
order by sc.year_quarter;


/* 三、查询 2：首触归因（First-Touch）与末触归因（Last-Touch）订单及营收偏差对比 */
with session_clean as (
    select
        ws.website_session_id,
        ws.user_id,
        ws.created_at,
        case
            when ws.utm_source = 'gsearch' and ws.utm_campaign = 'nonbrand' then 'gsearch_nonbrand'
            when ws.utm_source = 'bsearch' and ws.utm_campaign = 'nonbrand' then 'bsearch_nonbrand'
            when ws.utm_campaign = 'brand' then 'paid_brand_search'
            when ws.utm_source = 'socialbook' then 'paid_social'
            when (ws.utm_source is null or trim(ws.utm_source) in ('', 'NULL'))
                 and ws.http_referer is not null
                 and trim(ws.http_referer) not in ('', 'NULL') then 'organic_search'
            when (ws.utm_source is null or trim(ws.utm_source) in ('', 'NULL'))
                 and (ws.http_referer is null or trim(ws.http_referer) in ('', 'NULL')) then 'direct_type_in'
            else 'other'
        end as channel_group
    from website_sessions ws
),
user_first_touch as (  -- 利用窗口函数识别每位用户的历史首次获客渠道
    select
        website_session_id,  -- 会话唯一主键
        user_id,  -- 独立访客唯一编号
        channel_group as last_touch_channel,
        first_value(channel_group) over (
            partition by user_id  -- 按用户编号切分生命周期窗口
            order by created_at asc, website_session_id asc
        ) as first_touch_channel
    from session_clean
),
order_attribution as (
    select
        o.order_id,
        o.price_usd,  -- 订单实付金额（美元）
        uft.first_touch_channel,
        uft.last_touch_channel
    from orders o
    inner join user_first_touch uft  -- 按会话编号关联渠道归因宽表
        on o.website_session_id = uft.website_session_id
),
ft_agg as (
    select
        first_touch_channel as channel_group,
        count(*) as first_touch_orders,  -- 首触归因总订单数
        round(sum(price_usd), 2) as first_touch_rev_usd  -- 首触归因总营收（美元）
    from order_attribution  -- 基于订单归因视图聚合
    group by first_touch_channel
),
lt_agg as (
    select
        last_touch_channel as channel_group,
        count(*) as last_touch_orders,  -- 末触归因总订单数
        round(sum(price_usd), 2) as last_touch_rev_usd  -- 末触归因总营收（美元）
    from order_attribution  -- 基于订单归因视图聚合
    group by last_touch_channel
)
select
    coalesce(f.channel_group, l.channel_group) as channel_group,
    coalesce(f.first_touch_orders, 0) as first_touch_orders,  -- 首触归因订单数
    coalesce(f.first_touch_rev_usd, 0) as first_touch_rev_usd,  -- 首触归因营收（美元）
    coalesce(l.last_touch_orders, 0) as last_touch_orders,  -- 末触归因订单数
    coalesce(l.last_touch_rev_usd, 0) as last_touch_rev_usd,  -- 末触归因营收（美元）
    coalesce(l.last_touch_orders, 0) - coalesce(f.first_touch_orders, 0) as order_diff_lt_minus_ft,  -- 末触减首触订单偏差
    round(
        (coalesce(l.last_touch_orders, 0) - coalesce(f.first_touch_orders, 0)) * 100.0
        / nullif(f.first_touch_orders, 0),
        2
    ) as pct_shift
from ft_agg f
left join lt_agg l
    on f.channel_group = l.channel_group
order by first_touch_orders desc;


/* 四、查询 3：新访客与回访客转化效率及首次至二次回访间隔天数统计 */
select
    case
        when ws.is_repeat_session = 0 then '0_首次访问会话'
        else '1_回访会话'
    end as session_type,
    count(ws.website_session_id) as sessions,
    count(o.order_id) as orders,
    round(count(o.order_id) * 100.0 / nullif(count(ws.website_session_id), 0), 2) as cvr_pct,
    round(coalesce(sum(o.price_usd), 0) / nullif(count(ws.website_session_id), 0), 2) as rps_usd  -- 单次会话营收（美元）
from website_sessions ws
left join orders o
    on ws.website_session_id = o.website_session_id
group by ws.is_repeat_session
order by ws.is_repeat_session;

with ranked_sessions as (
    select
        user_id,  -- 独立访客唯一编号
        created_at,
        row_number() over (partition by user_id order by created_at asc, website_session_id asc) as rn
    from website_sessions
),
repeat_gap as (
    select
        s1.user_id,
        timestampdiff(second, s1.created_at, s2.created_at) / 86400.0 as days_to_second_session
    from ranked_sessions s1  -- 左表锁定首次进站会话
    inner join ranked_sessions s2
        on s1.user_id = s2.user_id
       and s1.rn = 1  -- 仅取第一次进站
       and s2.rn = 2  -- 仅取第二次进站
)
select
    count(*) as repeat_users,
    round(avg(days_to_second_session), 2) as avg_days_to_repeat,
    round(min(days_to_second_session), 2) as min_days_to_repeat,
    round(max(days_to_second_session), 2) as max_days_to_repeat
from repeat_gap;
