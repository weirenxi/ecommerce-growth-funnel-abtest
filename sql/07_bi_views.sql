/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、视图 1：经营总览与渠道营销日汇总视图（支撑 Power BI 第 1、2 页） */
create or replace view vw_bi_daily_overview as  -- 若视图已存在则覆盖重建
select
    date(s.created_at) as session_date,  -- 访问日期（按日粒度聚合）
    date_format(s.created_at, '%Y-%m') as year_month_str,
    s.channel_group,
    s.channel_group_cn,
    s.is_paid_channel,
    s.device_type,
    s.is_repeat_session,
    count(distinct s.website_session_id) as sessions,
    count(distinct s.user_id) as unique_users,
    count(distinct o.order_id) as orders,
    round(coalesce(sum(o.price_usd), 0), 2) as gross_revenue_usd,  -- 订单总营收（美元）
    round(coalesce(sum(o.cogs_usd), 0), 2) as cogs_usd,  -- 商品总成本（美元）
    -- 订单毛利额（营收减成本）
    round(coalesce(sum(o.price_usd - o.cogs_usd), 0), 2) as gross_margin_usd
from vw_sessions_cleaned s
left join orders o
    on s.website_session_id = o.website_session_id
group by
    date(s.created_at),  -- 按访问日期分组
    date_format(s.created_at, '%Y-%m'),
    s.channel_group,
    s.channel_group_cn,
    s.is_paid_channel,
    s.device_type,
    s.is_repeat_session;


/* 三、视图 2：网站 7 步漏斗日汇总视图（支撑 Power BI 第 3 页） */
create or replace view vw_bi_funnel_daily as  -- 若视图已存在则覆盖重建
select
    date(s.created_at) as session_date,  -- 访问日期
    date_format(s.created_at, '%Y-%m') as year_month_str,
    s.channel_group_cn,
    s.device_type,
    sum(f.s1_landing) as s1_landing,
    sum(f.s2_products) as s2_products,
    sum(f.s3_pdp) as s3_pdp,
    sum(f.s4_cart) as s4_cart,
    sum(f.s5_shipping) as s5_shipping,
    sum(f.s6_billing) as s6_billing,
    sum(f.s7_order) as s7_order,
    -- 统计单页跳出会话数（总浏览页数等于 1）
    sum(if(f.pv_cnt = 1, 1, 0)) as bounced_sessions
from vw_sessions_cleaned s
inner join (
    select
        pv.website_session_id,
        count(*) as pv_cnt,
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
    group by pv.website_session_id
) f
    on s.website_session_id = f.website_session_id
group by
    date(s.created_at),  -- 按访问日期分组
    date_format(s.created_at, '%Y-%m'),
    s.channel_group_cn,
    s.device_type;


/* 四、视图 3：单品销售与退款日汇总视图（支撑 Power BI 第 4、6 页） */
create or replace view vw_bi_product_daily as  -- 若视图已存在则覆盖重建
select
    date(oi.created_at) as order_date,  -- 下单日期
    date_format(oi.created_at, '%Y-%m') as year_month_str,
    p.product_id,
    p.product_name,
    count(distinct oi.order_item_id) as items_sold,
    sum(if(oi.is_primary_item = 1, 1, 0)) as primary_items,
    sum(if(oi.is_primary_item = 0, 1, 0)) as cross_sell_items,
    count(distinct r.order_item_refund_id) as items_refunded,  -- 退款件数
    round(sum(oi.price_usd), 2) as gross_revenue_usd,  -- 总营收（美元）
    round(coalesce(sum(r.refund_amount_usd), 0), 2) as refund_amount_usd,  -- 退款总额
    -- 扣除退款后的净营收（美元）
    round(sum(oi.price_usd) - coalesce(sum(r.refund_amount_usd), 0), 2) as net_revenue_usd,
    round(sum(oi.cogs_usd), 2) as cogs_usd,  -- 商品总成本（美元）
    -- 扣除退款与成本后的真实净毛利（美元）
    round(
        sum(oi.price_usd) - coalesce(sum(r.refund_amount_usd), 0) - sum(oi.cogs_usd),
        2
    ) as net_margin_usd
from order_items oi
inner join products p
    on oi.product_id = p.product_id
left join order_item_refunds r  -- 按明细主键左连接退款表
    on oi.order_item_id = r.order_item_id
group by
    date(oi.created_at),  -- 按下单日期分组
    date_format(oi.created_at, '%Y-%m'),
    p.product_id,
    p.product_name;


/* 五、视图 4：用户复购与生命周期汇总视图（支撑 Power BI 第 5 页） */
create or replace view vw_bi_user_repeat as  -- 若视图已存在则覆盖重建
select
    s.user_id,  -- 用户唯一编号
    date(min(s.created_at)) as first_session_date,  -- 首次进站日期
    date_format(min(s.created_at), '%Y-%m') as first_year_month,
    count(distinct s.website_session_id) as total_sessions,
    sum(s.is_repeat_session) as repeat_sessions,
    count(distinct o.order_id) as total_orders,
    -- 是否存在回访行为（1=有回访,0=仅访问1次）
    if(count(distinct s.website_session_id) > 1, 1, 0) as is_repeat_visitor,
    -- 是否产生复购（1=下单2笔及以上,0=未复购）
    if(count(distinct o.order_id) > 1, 1, 0) as is_repeat_buyer,
    round(coalesce(sum(o.price_usd), 0), 2) as lifetime_revenue_usd
from vw_sessions_cleaned s
left join orders o
    on s.website_session_id = o.website_session_id
group by s.user_id;  -- 按用户唯一编号汇总


/* 六、视图 5：落地页 A/B 测试并发窗口明细视图（供 Python 统计检验直接读取） */
create or replace view vw_abtest_landing_sessions as  -- 若视图已存在则覆盖重建
select
    s.website_session_id,
    date(s.created_at) as session_date,  -- 访问日期
    s.created_at as session_created_at,
    s.device_type,
    lp.landing_page,
    lp.pv_cnt as session_pv_cnt,
    if(lp.pv_cnt = 1, 1, 0) as is_bounced,
    if(o.order_id is not null, 1, 0) as is_converted,
    round(coalesce(o.price_usd, 0), 2) as order_revenue_usd
from vw_sessions_cleaned s
inner join (
    select
        pv.website_session_id,
        min(pv.website_pageview_id) as first_pv_id,
        count(*) as pv_cnt,
        -- 通过最小记录编号对应的路径确定真实落地页
        substring_index(
            group_concat(pv.pageview_url order by pv.website_pageview_id asc),
            ',',
            1
        ) as landing_page
    from website_pageviews pv
    -- 严格限定在 /lander-1 上线且与 /home 并发对半切流的有效实验窗（2012-06-19 ~ 2012-07-28）
    where pv.website_pageview_id >= 23504
      and pv.created_at < '2012-07-29 00:00:00'
    group by pv.website_session_id
) lp
    on s.website_session_id = lp.website_session_id
left join orders o
    on s.website_session_id = o.website_session_id
-- 仅纳入同源 gsearch 非品牌首次访问且落在实验对照页面上的流量
where s.channel_group = 'gsearch_nonbrand'
  and s.is_repeat_session = 0
  and lp.landing_page in ('/home', '/lander-1');


/* 七、核验全部视图是否创建成功（应返回 6 张视图） */
select
    table_name as view_name,
    'CREATED' as view_status
from information_schema.views
where table_schema = 'maven_fuzzy_factory'
order by table_name;
