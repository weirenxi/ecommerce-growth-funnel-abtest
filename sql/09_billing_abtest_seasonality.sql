/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、支付结算页改版 A/B 测试（/billing vs /billing-2 并发窗口对比） */
with billing_sessions as (  -- CTE：提取并发窗口内进入支付页的会话
    select
        pv.website_session_id,
        pv.pageview_url as billing_version,
        o.order_id,
        coalesce(o.price_usd, 0) as order_revenue_usd  -- 成单实付金额（未成单为 0）
    from website_pageviews pv
    left join orders o
        on pv.website_session_id = o.website_session_id
    -- 严格限定在 /billing-2 上线并与 /billing 并发对半切流的有效窗口（2012-09-10 ~ 2013-01-05）
    where pv.website_pageview_id >= 53550
      and pv.created_at <= '2013-01-05 20:53:22'
      and pv.pageview_url in ('/billing', '/billing-2')
)
select
    billing_version,
    count(distinct website_session_id) as billing_sessions,
    count(distinct order_id) as orders,
    -- 计算支付页转化率（%）：/billing-2 由 45.10% 提升至 62.10%（+17.00 个百分点）
    round(
        count(distinct order_id) * 100.0
        / nullif(count(distinct website_session_id), 0),
        2
    ) as billing_cvr_pct,
    round(sum(order_revenue_usd), 2) as total_revenue_usd,  -- 支付页贡献总营收（美元）
    -- 计算单次支付页访问营收（美元）：由 22.55 美元提升至 31.04 美元（+8.49 美元）
    round(
        sum(order_revenue_usd)
        / nullif(count(distinct website_session_id), 0),
        2
    ) as rev_per_billing_session_usd
from billing_sessions
group by billing_version
order by billing_version;  -- 基准版在前，改版在后


/* 三、分季度经营规模增长与同比增长率（YoY %） */
with quarterly_agg as (
    select
        year(s.created_at) as yr,
        quarter(s.created_at) as qtr,
        concat(year(s.created_at), '-Q', quarter(s.created_at)) as year_quarter,
        count(distinct s.website_session_id) as sessions,
        count(distinct o.order_id) as orders,
        round(coalesce(sum(o.price_usd), 0), 2) as revenue_usd  -- 季度总营收（美元）
    from vw_sessions_cleaned s
    left join orders o
        on s.website_session_id = o.website_session_id
    group by year(s.created_at), quarter(s.created_at), year_quarter
)
select
    year_quarter,
    sessions,
    orders,
    -- 计算季度会话转化率（%）
    round(orders * 100.0 / nullif(sessions, 0), 2) as cvr_pct,
    revenue_usd,  -- 季度营收（美元）
    -- 使用 lag(..., 4) 窗口函数取去年同季度营收计算同比增长率（YoY %）
    round(
        (revenue_usd - lag(revenue_usd, 4) over (order by yr, qtr)) * 100.0
        / nullif(lag(revenue_usd, 4) over (order by yr, qtr), 0),
        2
    ) as yoy_revenue_growth_pct,
    -- 计算单次会话营收（美元）
    round(revenue_usd / nullif(sessions, 0), 2) as rev_per_session_usd
from quarterly_agg
order by yr, qtr;


/* 四、星期 × 小时（24 小时）日均访问流量热力矩阵（用于客服排班与分时竞价） */
with daily_hourly as (
    select
        date(created_at) as visit_date,  -- 具体访问日期
        weekday(created_at) as wk_day,
        hour(created_at) as visit_hour,
        count(distinct website_session_id) as sessions
    from vw_sessions_cleaned
    group by date(created_at), weekday(created_at), hour(created_at)
)
select
    visit_hour as hr,
    round(avg(if(wk_day = 0, sessions, null)), 1) as mon_avg,
    round(avg(if(wk_day = 1, sessions, null)), 1) as tue_avg,
    round(avg(if(wk_day = 2, sessions, null)), 1) as wed_avg,
    round(avg(if(wk_day = 3, sessions, null)), 1) as thu_avg,
    round(avg(if(wk_day = 4, sessions, null)), 1) as fri_avg,
    round(avg(if(wk_day = 5, sessions, null)), 1) as sat_avg,
    round(avg(if(wk_day = 6, sessions, null)), 1) as sun_avg
from daily_hourly
group by visit_hour
order by visit_hour;
