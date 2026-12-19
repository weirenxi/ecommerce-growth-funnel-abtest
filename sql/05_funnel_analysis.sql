/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、全站 7 步点击流转化漏斗（基于 CTE 与窗口函数） */
with session_flags as (  -- CTE1：将会话多行点击流压缩为 0/1 标记宽表
    select
        pv.website_session_id,  -- 会话唯一编号
        -- 标记第 1 步：是否访问任意落地页（1=是,0=否）
        max(if(pv.pageview_url in (
            '/home', '/lander-1', '/lander-2',
            '/lander-3', '/lander-4', '/lander-5'
        ), 1, 0)) as s1_landing,
        -- 标记第 2 步：是否访问商品列表页 /products
        max(if(pv.pageview_url = '/products', 1, 0)) as s2_products,
        -- 标记第 3 步：是否访问任意商品详情页
        max(if(pv.pageview_url in (
            '/the-original-mr-fuzzy',
            '/the-forever-love-bear',
            '/the-birthday-sugar-panda',
            '/the-hudson-river-mini-bear'
        ), 1, 0)) as s3_pdp,
        -- 标记第 4 步：是否进入购物车页 /cart
        max(if(pv.pageview_url = '/cart', 1, 0)) as s4_cart,
        -- 标记第 5 步：是否进入配送信息页 /shipping
        max(if(pv.pageview_url = '/shipping', 1, 0)) as s5_shipping,
        -- 标记第 6 步：是否进入支付结算页 /billing 或 /billing-2
        max(if(pv.pageview_url in (
            '/billing', '/billing-2'
        ), 1, 0)) as s6_billing,
        -- 标记第 7 步：是否到达下单成功页
        max(if(pv.pageview_url = '/thank-you-for-your-order', 1, 0)) as s7_order
    from website_pageviews pv
    group by pv.website_session_id  -- 按会话主键聚合，防重复计数
),
funnel_steps as (
    select 1 as step_no, '1_落地页进站' as step_name,
        sum(s1_landing) as sessions from session_flags
    union all
    select 2 as step_no, '2_商品列表页' as step_name,
        sum(s2_products) as sessions from session_flags
    union all
    select 3 as step_no, '3_商品详情页' as step_name,
        sum(s3_pdp) as sessions from session_flags
    union all
    select 4 as step_no, '4_购物车页' as step_name,
        sum(s4_cart) as sessions from session_flags
    union all
    select 5 as step_no, '5_配送信息页' as step_name,
        sum(s5_shipping) as sessions from session_flags
    union all
    select 6 as step_no, '6_支付结算页' as step_name,
        sum(s6_billing) as sessions from session_flags
    union all
    select 7 as step_no, '7_下单成功页' as step_name,
        sum(s7_order) as sessions from session_flags
)
select
    step_no,
    step_name,
    sessions,
    -- 使用 lag 窗口函数获取上一步骤会话数（首行用当前值占位）
    coalesce(lag(sessions) over (order by step_no), sessions) as prev_step_sessions,
    -- 计算单步点击转化率（本步会话数 / 上一步会话数）
    round(
        sessions * 100.0
        / nullif(coalesce(lag(sessions) over (order by step_no), sessions), 0),
        2
    ) as step_cvr_pct,
    -- 计算单步流失率（100% - 单步转化率），定位最大流失瓶颈（商详->加购 54.83%）
    round(
        100.0 - sessions * 100.0
        / nullif(coalesce(lag(sessions) over (order by step_no), sessions), 0),
        2
    ) as step_drop_pct,
    -- 使用 first_value 窗口函数计算相对第 1 步进站的累计总转化率（最终 6.83%）
    round(
        sessions * 100.0
        / nullif(first_value(sessions) over (order by step_no), 0),
        2
    ) as cum_cvr_pct
from funnel_steps
order by step_no;


/* 三、桌面端 vs 移动端 7 步转化漏斗分端拆解 */
with session_device_flags as (
    select
        s.device_type,
        pv.website_session_id,
        max(if(pv.pageview_url in (
            '/home', '/lander-1', '/lander-2',
            '/lander-3', '/lander-4', '/lander-5'
        ), 1, 0)) as s1_landing,
        max(if(pv.pageview_url = '/products', 1, 0)) as s2_products,
        max(if(pv.pageview_url in (
            '/the-original-mr-fuzzy',
            '/the-forever-love-bear',
            '/the-birthday-sugar-panda',
            '/the-hudson-river-mini-bear'
        ), 1, 0)) as s3_pdp,
        max(if(pv.pageview_url = '/cart', 1, 0)) as s4_cart,
        max(if(pv.pageview_url = '/shipping', 1, 0)) as s5_shipping,
        max(if(pv.pageview_url in (
            '/billing', '/billing-2'
        ), 1, 0)) as s6_billing,
        max(if(pv.pageview_url = '/thank-you-for-your-order', 1, 0)) as s7_order
    from website_pageviews pv
    inner join vw_sessions_cleaned s
        on pv.website_session_id = s.website_session_id
    group by s.device_type, pv.website_session_id
),
device_funnel as (
    select device_type, 1 as step_no, '1_落地页进站' as step_name,
        sum(s1_landing) as sessions from session_device_flags group by device_type
    union all
    select device_type, 2 as step_no, '2_商品列表页' as step_name,
        sum(s2_products) as sessions from session_device_flags group by device_type
    union all
    select device_type, 3 as step_no, '3_商品详情页' as step_name,
        sum(s3_pdp) as sessions from session_device_flags group by device_type
    union all
    select device_type, 4 as step_no, '4_购物车页' as step_name,
        sum(s4_cart) as sessions from session_device_flags group by device_type
    union all
    select device_type, 5 as step_no, '5_配送信息页' as step_name,
        sum(s5_shipping) as sessions from session_device_flags group by device_type
    union all
    select device_type, 6 as step_no, '6_支付结算页' as step_name,
        sum(s6_billing) as sessions from session_device_flags group by device_type
    union all
    select device_type, 7 as step_no, '7_下单成功页' as step_name,
        sum(s7_order) as sessions from session_device_flags group by device_type
)
select
    device_type,
    step_no,
    step_name,
    sessions,
    -- 分设备按步骤顺序计算单步转化率（%）
    round(
        sessions * 100.0 / nullif(
            coalesce(
                lag(sessions) over (partition by device_type order by step_no),
                sessions
            ),
            0
        ),
        2
    ) as step_cvr_pct,
    -- 分设备按步骤顺序计算单步流失率（%）
    round(
        100.0 - sessions * 100.0 / nullif(
            coalesce(
                lag(sessions) over (partition by device_type order by step_no),
                sessions
            ),
            0
        ),
        2
    ) as step_drop_pct,
    -- 分设备计算相对进站的累计转化率（%）
    round(
        sessions * 100.0
        / nullif(first_value(sessions) over (partition by device_type order by step_no), 0),
        2
    ) as cum_cvr_pct
from device_funnel
order by device_type, step_no;


/* 四、各落地页进站跳出率概览（基于 row_number 与 count 窗口函数） */
with ranked_pageviews as (
    select
        pv.website_session_id,
        pv.pageview_url,
        -- 使用 row_number 计算每页在会话中的浏览次序（第 1 页即落地页）
        row_number() over (
            partition by pv.website_session_id
            order by pv.website_pageview_id
        ) as pv_seq,
        -- 使用 count 窗口函数计算该会话总浏览页数（等于 1 即单页跳出）
        count(*) over (
            partition by pv.website_session_id
        ) as session_pv_cnt
    from website_pageviews pv
)
select
    pageview_url as landing_page,
    count(*) as total_sessions,
    sum(if(session_pv_cnt = 1, 1, 0)) as bounced_sessions,
    -- 计算落地页跳出率（%）
    round(
        sum(if(session_pv_cnt = 1, 1, 0)) * 100.0 / nullif(count(*), 0),
        2
    ) as bounce_rate_pct
from ranked_pageviews  -- 从窗口函数 CTE 读取结果
where pv_seq = 1  -- 仅保留每次会话的第 1 个进入页面
group by pageview_url
order by total_sessions desc;
