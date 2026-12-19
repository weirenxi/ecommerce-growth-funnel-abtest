/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、首次访问 vs 回访会话转化效率对比 */
select
    -- 标记首次访问与回访会话类型
    if(s.is_repeat_session = 0, '1_首次访问', '2_回访会话') as session_type,
    count(distinct s.website_session_id) as sessions,
    count(distinct s.user_id) as unique_users,  -- 去重访客数
    count(distinct o.order_id) as orders,
    -- 计算会话转化率（%）
    round(
        count(distinct o.order_id) * 100.0
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as cvr_pct,
    round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd,  -- 贡献总营收（美元）
    -- 计算单次会话营收（美元）
    round(
        coalesce(sum(o.price_usd), 0)
        / nullif(count(distinct s.website_session_id), 0),
        2
    ) as rev_per_session_usd
from vw_sessions_cleaned s
left join orders o
    on s.website_session_id = o.website_session_id
group by s.is_repeat_session
order by s.is_repeat_session;


/* 三、用户回访来源渠道分布（识别自然回流与品牌搜索占比） */
with repeat_channel_agg as (
    select
        s.channel_group_cn,
        s.is_paid_channel,
        count(distinct s.website_session_id) as repeat_sessions,
        count(distinct o.order_id) as repeat_orders,
        round(coalesce(sum(o.price_usd), 0), 2) as repeat_revenue_usd
    from vw_sessions_cleaned s
    left join orders o
        on s.website_session_id = o.website_session_id
    where s.is_repeat_session = 1
    group by s.channel_group_cn, s.is_paid_channel
)
select
    channel_group_cn,
    if(is_paid_channel = 1, '付费回访', '免费自然回流') as traffic_nature,
    repeat_sessions,
    -- 使用窗口函数计算各渠道占全部回访会话的百分比
    round(repeat_sessions * 100.0 / nullif(sum(repeat_sessions) over (), 0), 2) as repeat_share_pct,
    repeat_orders,
    -- 计算该渠道回访转化率（%）
    round(repeat_orders * 100.0 / nullif(repeat_sessions, 0), 2) as repeat_cvr_pct,
    repeat_revenue_usd  -- 回访总营收（美元）
from repeat_channel_agg
order by repeat_sessions desc;


/* 四、用户首次访问至第二次回访间隔天数统计（CTE + row_number/lead 窗口函数） */
with ordered_sessions as (
    select
        s.user_id,  -- 用户唯一编号
        s.created_at as current_session_at,
        -- 按访问时间先后排序，1 代表首次进站
        row_number() over (
            partition by s.user_id
            order by s.created_at, s.website_session_id
        ) as session_seq,
        -- 使用 lead 窗口函数直接向后取第 2 次访问时间
        lead(s.created_at) over (
            partition by s.user_id
            order by s.created_at, s.website_session_id
        ) as next_session_at
    from vw_sessions_cleaned s
)
select
    count(*) as repeat_user_cnt,
    -- 计算首次到第二次访问的最小间隔天数
    min(datediff(next_session_at, current_session_at)) as min_days_to_second,
    -- 计算平均回访间隔天数
    round(avg(datediff(next_session_at, current_session_at)), 2) as avg_days_to_second,
    -- 计算最大回访间隔天数
    max(datediff(next_session_at, current_session_at)) as max_days_to_second
from ordered_sessions
where session_seq = 1  -- 仅取用户首次访问记录
  and next_session_at is not null;


/* 五、月度新客群体（Cohort）留存率矩阵（M0 至 M6 跨月回访留存） */
with user_first_month as (  -- CTE1：锁定每名用户的首次进站月份
    select
        user_id,  -- 用户唯一编号
        -- 提取首次进站所在月月初日期（用于计算月龄差）
        date_format(min(created_at), '%Y-%m-01') as cohort_month_date,
        date_format(min(created_at), '%Y-%m') as cohort_month
    from vw_sessions_cleaned
    group by user_id
),
user_active_months as (
    select distinct
        user_id,
        date_format(created_at, '%Y-%m-01') as active_month_date
    from vw_sessions_cleaned
),
cohort_retention as (
    select
        f.cohort_month,
        -- 计算活跃月与首次月相差的月数（0 表示首月，1 表示次月）
        timestampdiff(
            month,
            str_to_date(f.cohort_month_date, '%Y-%m-%d'),
            str_to_date(a.active_month_date, '%Y-%m-%d')
        ) as month_offset,
        count(distinct a.user_id) as active_users
    from user_first_month f
    inner join user_active_months a
        on f.user_id = a.user_id
    group by f.cohort_month, month_offset
)
select
    cohort_month,
    max(if(month_offset = 0, active_users, 0)) as m0_users,  -- 首月新客基准人数
    -- 计算第 1 个月留存率（M1 %）
    round(
        max(if(month_offset = 1, active_users, 0)) * 100.0
        / nullif(max(if(month_offset = 0, active_users, 0)), 0),
        2
    ) as m1_retention_pct,
    -- 计算第 2 个月留存率（M2 %）
    round(
        max(if(month_offset = 2, active_users, 0)) * 100.0
        / nullif(max(if(month_offset = 0, active_users, 0)), 0),
        2
    ) as m2_retention_pct,
    -- 计算第 3 个月留存率（M3 %）
    round(
        max(if(month_offset = 3, active_users, 0)) * 100.0
        / nullif(max(if(month_offset = 0, active_users, 0)), 0),
        2
    ) as m3_retention_pct,
    -- 计算第 6 个月留存率（M6 %）
    round(
        max(if(month_offset = 6, active_users, 0)) * 100.0
        / nullif(max(if(month_offset = 0, active_users, 0)), 0),
        2
    ) as m6_retention_pct
from cohort_retention
where cohort_month <= '2014-09'  -- 保留至少完整观察 6 个月的群体
group by cohort_month
order by cohort_month;
