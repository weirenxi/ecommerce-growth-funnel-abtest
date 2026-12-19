/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、查询 1：六代落地页全周期迭代演进对比（会话量 >= 1,000） */
with session_landing as (
    select
        wp.website_session_id,  -- 会话唯一编号
        substring_index(
            group_concat(wp.pageview_url order by wp.website_pageview_id asc),
            ',',
            1
        ) as landing_page,
        count(*) as pv_cnt
    from website_pageviews wp
    group by wp.website_session_id
)
select
    sl.landing_page,
    min(ws.created_at) as first_seen,
    max(ws.created_at) as last_seen,
    count(*) as sessions,
    round(sum(case when sl.pv_cnt = 1 then 1 else 0 end) * 100.0 / nullif(count(*), 0), 2) as bounce_rate_pct,
    round(count(o.order_id) * 100.0 / nullif(count(*), 0), 2) as cvr_pct,
    round(coalesce(sum(o.price_usd), 0) / nullif(count(*), 0), 2) as rps_usd  -- 单次会话营收（美元）
from session_landing sl
inner join website_sessions ws
    on sl.website_session_id = ws.website_session_id
left join orders o
    on sl.website_session_id = o.website_session_id
group by sl.landing_page
having count(*) >= 1000  -- 剔除小样本实验噪音
order by first_seen asc;


/* 三、查询 2：四款商品独立详情页（PDP）至下单成功分步转化漏斗 */
with pdp_first_hit as (  -- 锁定会话内首次浏览具体商品详情页的时间点与商品页面
    select
        wp.website_session_id,
        min(wp.website_pageview_id) as pdp_pv_id
    from website_pageviews wp
    where wp.pageview_url in (
        '/the-original-mr-fuzzy',
        '/the-forever-love-bear',
        '/the-birthday-sugar-panda',
        '/the-hudson-river-mini-bear'
    )
    group by wp.website_session_id  -- 每会话仅取首次进商详页事件
),
pdp_url_tag as (
    select
        pf.website_session_id,  -- 会话唯一标识
        wp.pageview_url as pdp_url,
        pf.pdp_pv_id
    from pdp_first_hit pf
    inner join website_pageviews wp
        on pf.pdp_pv_id = wp.website_pageview_id
),
session_after_pdp as (
    select
        pu.website_session_id,
        pu.pdp_url,
        max(case when wp.pageview_url = '/cart' then 1 else 0 end) as to_cart,
        max(case when wp.pageview_url = '/shipping' then 1 else 0 end) as to_ship,
        max(case when wp.pageview_url in ('/billing', '/billing-2') then 1 else 0 end) as to_bill,
        max(case when wp.pageview_url = '/thank-you-for-your-order' then 1 else 0 end) as to_order
    from pdp_url_tag pu
    inner join website_pageviews wp
        on pu.website_session_id = wp.website_session_id
       and wp.website_pageview_id >= pu.pdp_pv_id
    group by pu.website_session_id, pu.pdp_url
)
select
    pdp_url,
    count(*) as pdp_sessions,
    round(sum(to_cart) * 100.0 / nullif(count(*), 0), 2) as pdp_to_cart_pct,
    round(sum(to_ship) * 100.0 / nullif(sum(to_cart), 0), 2) as cart_to_ship_pct,
    round(sum(to_bill) * 100.0 / nullif(sum(to_ship), 0), 2) as ship_to_bill_pct,
    round(sum(to_order) * 100.0 / nullif(sum(to_bill), 0), 2) as bill_to_order_pct,
    round(sum(to_order) * 100.0 / nullif(count(*), 0), 2) as pdp_to_order_pct
from session_after_pdp
group by pdp_url
order by pdp_sessions desc;
