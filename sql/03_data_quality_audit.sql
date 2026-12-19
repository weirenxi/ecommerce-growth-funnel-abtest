/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、清洗字符串 'NULL' 异常流量来源（幂等可执行） */
set sql_safe_updates = 0;

-- 将伪空值字符串 'NULL' 批量转换为标准 SQL 空值 null
update website_sessions
set
    -- 若来源渠道为字符串 'NULL' 则转为 null，否则保留原值
    utm_source   = nullif(utm_source, 'NULL'),
    -- 若推广活动为字符串 'NULL' 则转为 null，否则保留原值
    utm_campaign = nullif(utm_campaign, 'NULL'),
    -- 若广告位为字符串 'NULL' 则转为 null，否则保留原值
    utm_content  = nullif(utm_content, 'NULL'),
    -- 若来路网址为字符串 'NULL' 则转为 null，否则保留原值
    http_referer = nullif(http_referer, 'NULL')
-- 仅更新包含字符串 'NULL' 的记录，重复执行时自动跳过已清洗数据
where utm_source = 'NULL'
   or utm_campaign = 'NULL'
   or utm_content = 'NULL'
   or http_referer = 'NULL';

set sql_safe_updates = 1;


/* 三、建立标准化会话清洗与渠道归因视图 */
-- 若视图已存在则覆盖重建，保证逻辑更新可重跑
create or replace view vw_sessions_cleaned as
select
    ws.website_session_id,
    ws.created_at,
    ws.user_id,
    ws.is_repeat_session,
    ws.utm_source,
    ws.utm_campaign,
    ws.utm_content,
    ws.device_type,
    ws.http_referer,
    -- 根据来源参数与来路网址还原英文标准化渠道分组
    case
        -- 谷歌付费非品牌词搜索
        when ws.utm_source = 'gsearch' and ws.utm_campaign = 'nonbrand'
            then 'gsearch_nonbrand'
        -- 必应付费非品牌词搜索
        when ws.utm_source = 'bsearch' and ws.utm_campaign = 'nonbrand'
            then 'bsearch_nonbrand'
        -- 谷歌付费品牌词搜索
        when ws.utm_source = 'gsearch' and ws.utm_campaign = 'brand'
            then 'gsearch_brand'
        -- 必应付费品牌词搜索
        when ws.utm_source = 'bsearch' and ws.utm_campaign = 'brand'
            then 'bsearch_brand'
        -- 社交平台付费广告投放
        when ws.utm_source = 'socialbook'
            then 'paid_social'
        -- 无推广参数但有搜索引擎来路：归为自然搜索
        when ws.utm_source is null and ws.http_referer is not null
            then 'organic_search'
        -- 无推广参数且无来路网址：归为直接访问
        when ws.utm_source is null and ws.http_referer is null
            then 'direct_type_in'
        else 'other'
    end as channel_group,  -- 标准化渠道分组（英文口径）
    -- 对应生成中文业务渠道名称，供 BI 看板与管理层报表直接展示
    case
        -- 谷歌付费非品牌词搜索中文名
        when ws.utm_source = 'gsearch' and ws.utm_campaign = 'nonbrand'
            then '付费搜索-GSearch非品牌'
        -- 必应付费非品牌词搜索中文名
        when ws.utm_source = 'bsearch' and ws.utm_campaign = 'nonbrand'
            then '付费搜索-BSearch非品牌'
        -- 谷歌付费品牌词搜索中文名
        when ws.utm_source = 'gsearch' and ws.utm_campaign = 'brand'
            then '付费搜索-GSearch品牌'
        -- 必应付费品牌词搜索中文名
        when ws.utm_source = 'bsearch' and ws.utm_campaign = 'brand'
            then '付费搜索-BSearch品牌'
        -- 社交平台付费广告中文名
        when ws.utm_source = 'socialbook'
            then '付费社媒-SocialBook'
        -- 自然搜索流量中文名
        when ws.utm_source is null and ws.http_referer is not null
            then '自然搜索'
        -- 直接访问流量中文名
        when ws.utm_source is null and ws.http_referer is null
            then '直接访问'
        else '其他'
    end as channel_group_cn,  -- 标准化渠道分组（中文口径）
    -- 标记是否属于付费推广渠道（1=付费投放，0=免费自然/直接流量）
    if(ws.utm_source is not null, 1, 0) as is_paid_channel
from website_sessions ws;


/* 四、跨表数据质量综合体检（全部返回 PASS 为通过） */
select
    -- 体检项目 1：校验会话表是否仍残留字符串 'NULL'
    '1_residual_literal_null_count' as check_item,
    count(*) as metric_value,
    '0' as expected_rule,
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from website_sessions
where utm_source = 'NULL'
   or utm_campaign = 'NULL'
   or utm_content = 'NULL'
   or http_referer = 'NULL'

union all

select
    -- 体检项目 2：核验被还原的免费流量总数（83,328 条，占比 17.62%）
    '2_restored_non_paid_sessions' as check_item,
    count(*) as metric_value,
    '83328' as expected_rule,
    if(count(*) = 83328, 'PASS', 'FAIL') as check_status
from vw_sessions_cleaned
where utm_source is null

union all

select
    -- 体检项目 3：核验渠道归因覆盖率（是否存在未识别的 other 流量）
    '3_unclassified_channel_count' as check_item,
    count(*) as metric_value,
    '0' as expected_rule,  -- 预期 100% 归因（0 行落入 other）
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from vw_sessions_cleaned
where channel_group = 'other'

union all

select
    -- 体检项目 4：核验订单主表是否存在无关联会话的孤立订单
    '4_orphan_orders_count' as check_item,
    count(*) as metric_value,
    '0' as expected_rule,  -- 预期为 0（外键一致）
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from orders o
left join website_sessions ws
    on o.website_session_id = ws.website_session_id
where ws.website_session_id is null

union all

select
    -- 体检项目 5：跨表金额核对（订单主表总金额 vs 订单商品明细汇总金额）
    '5_order_item_amount_mismatch' as check_item,
    count(*) as metric_value,
    '0' as expected_rule,
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from (
    select
        o.order_id,
        o.price_usd as order_price,
        sum(oi.price_usd) as items_price
    from orders o
    inner join order_items oi
        on o.order_id = oi.order_id
    group by o.order_id, o.price_usd
    having abs(o.price_usd - sum(oi.price_usd)) > 0.01
) t_amt

union all

select
    -- 体检项目 6：核验退款金额是否异常超出对应商品售价
    '6_refund_exceeds_price_count' as check_item,
    count(*) as metric_value,  -- 统计超额退款记录数
    '0' as expected_rule,  -- 预期为 0
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from order_item_refunds r
inner join order_items oi
    on r.order_item_id = oi.order_item_id
where r.refund_amount_usd > oi.price_usd  -- 退款金额大于原商品售价视为异常

union all

select
    -- 体检项目 7：业务时间先后逻辑核验（下单不早于访问，退款不早于下单）
    '7_temporal_logic_violations' as check_item,
    -- 统计下单早于访问会话的异常订单数 + 退款早于下单的异常退款数
    (
        select count(*)
        from orders o
        inner join website_sessions ws
            on o.website_session_id = ws.website_session_id
        where o.created_at < ws.created_at
    ) + (
        select count(*)
        from order_item_refunds r
        inner join orders o
            on r.order_id = o.order_id
        where r.created_at < o.created_at  -- 退款时间早于下单时间
    ) as metric_value,
    '0' as expected_rule,  -- 预期时间逻辑冲突为 0
    -- 判断异常总数是否为 0
    if(
        (
            select count(*)
            from orders o
            inner join website_sessions ws
                on o.website_session_id = ws.website_session_id
            where o.created_at < ws.created_at
        ) + (
            select count(*)
            from order_item_refunds r
            inner join orders o
                on r.order_id = o.order_id
            where r.created_at < o.created_at
        ) = 0,
        'PASS',
        'FAIL'
    ) as check_status

union all

select
    -- 体检项目 8：数值合理性核验（单价<=0、成本<0 或购买件数<=0）
    '8_invalid_price_cost_qty' as check_item,
    count(*) as metric_value,
    '0' as expected_rule,  -- 预期为 0
    if(count(*) = 0, 'PASS', 'FAIL') as check_status
from orders
where price_usd <= 0  -- 订单实付金额必须大于 0
   or cogs_usd < 0  -- 商品成本不能为负数
   or items_purchased <= 0;  -- 购买件数必须大于 0
