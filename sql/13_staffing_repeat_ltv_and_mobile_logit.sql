/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、BI 视图 1：星期 × 小时流量排班与转化效率矩阵视图 */
create or replace view vw_bi_weekday_hour_staffing as
select
    weekday(s.created_at) + 1 as dow_num,
    case weekday(s.created_at)
        when 0 then '周一'
        when 1 then '周二'
        when 2 then '周三'
        when 3 then '周四'
        when 4 then '周五'
        when 5 then '周六'
        else '周日'
    end as weekday_cn,
    hour(s.created_at) as hour_num,  -- 一天内小时段（0 至 23 点）
    count(*) as sessions,
    count(o.order_id) as orders,
    round(count(o.order_id) * 100.0 / nullif(count(*), 0), 2) as cvr_pct
from vw_sessions_cleaned s
left join orders o
    on s.website_session_id = o.website_session_id
group by 1, 2, 3
order by 1, 3;


/* 三、BI 视图 2：首访渠道全生命周期净 LTV 与回访周期统计视图 */
create or replace view vw_bi_repeat_interval_ltv as
with first_touch as (
    select
        user_id,  -- 用户唯一编号
        channel_group as acq_channel  -- 首次归因获取渠道
    from (
        select
            user_id,
            channel_group,
            row_number() over (partition by user_id order by created_at asc, website_session_id asc) as rn
        from vw_sessions_cleaned
    ) t
    where rn = 1  -- 仅保留首位进站记录
),
order_net_rev as (  -- 计算每笔订单扣除退款后的真实净营收
    select
        o.user_id,
        o.order_id,
        o.price_usd - coalesce(sum(r.refund_amount_usd), 0) as net_rev_usd  -- 净营收（毛营收减退款）
    from orders o
    left join order_item_refunds r  -- 左连接退款表扣减退货损失
        on o.order_id = r.order_id
    group by o.user_id, o.order_id, o.price_usd  -- 锁定每笔订单唯一粒度防止重复累加
),
user_ltv as (
    select
        ft.user_id,
        ft.acq_channel,
        coalesce(sum(onr.net_rev_usd), 0) as user_net_rev,  -- 该用户累计净贡献营收（美元）
        count(distinct onr.order_id) as user_orders
    from first_touch ft  -- 以全部首次进站用户为分母
    left join order_net_rev onr
        on ft.user_id = onr.user_id
    group by ft.user_id, ft.acq_channel
)
select
    acq_channel as channel_group,
    count(*) as acquired_users,
    sum(case when user_orders > 0 then 1 else 0 end) as converted_buyers,
    round(avg(user_net_rev), 2) as net_rev_per_user_usd,  -- 单用户平均净营收（美元）
    round(avg(case when user_orders > 0 then user_net_rev end), 2) as buyer_net_ltv_usd  -- 付费买家平均净 LTV（美元）
from user_ltv
group by acq_channel
order by net_rev_per_user_usd desc;


/* 四、BI 视图 3：设备端转化差值与核心主推款（Mr. Fuzzy）月度退款走势监控视图 */
create or replace view vw_bi_mobile_refund_drivers as
select
    date_format(oi.created_at, '%Y-%m') as year_month_str,
    oi.product_id,  -- 商品唯一编号（1=主推款 Mr. Fuzzy）
    count(*) as sold_items,
    count(r.order_item_refund_id) as refunded_items,  -- 当月退货退款件数
    round(count(r.order_item_refund_id) * 100.0 / nullif(count(*), 0), 2) as refund_rate_pct  -- 月度退款率(%)
from order_items oi
left join order_item_refunds r  -- 左连接退款表追踪单件退货
    on oi.order_item_id = r.order_item_id
where oi.product_id = 1
group by 1, 2
order by 1;
