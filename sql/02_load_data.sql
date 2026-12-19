/* 一、数据库与字符集 */
use maven_fuzzy_factory;
set names utf8mb4;


/* 二、清空历史数据（保证脚本可重复运行且不产生重复记录） */
set foreign_key_checks = 0;  -- 临时关闭外键检查，允许清空关联表
truncate table order_item_refunds;  -- 清空表 6：订单退款明细表
truncate table order_items;  -- 清空表 5：订单商品明细表
truncate table orders;  -- 清空表 4：订单主表
truncate table website_pageviews;  -- 清空表 3：页面点击流事实表
truncate table website_sessions;  -- 清空表 2：网站访问会话事实表
truncate table products;  -- 清空表 1：商品维度表
set foreign_key_checks = 1;


/* 三、按父表到子表顺序导入 6 张原始 CSV 文件 */

/* 导入表 1：products（共 4 行） */
-- 指定工作目录 data/raw/ 下的商品表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/products.csv'
into table products
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;

/* 导入表 2：website_sessions（共 472,871 行；保留原始 'NULL' 字符串供第 3 步质量审计） */
-- 指定工作目录 data/raw/ 下的访问会话表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/website_sessions.csv'
into table website_sessions
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;

/* 导入表 3：website_pageviews（共 1,188,124 行） */
-- 指定工作目录 data/raw/ 下的页面点击流表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/website_pageviews.csv'
into table website_pageviews
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;

/* 导入表 4：orders（共 32,313 行） */
-- 指定工作目录 data/raw/ 下的订单主表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/orders.csv'
into table orders
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;

/* 导入表 5：order_items（共 40,025 行） */
-- 指定工作目录 data/raw/ 下的订单商品明细表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/order_items.csv'
into table order_items
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;

/* 导入表 6：order_item_refunds（共 1,731 行） */
-- 指定工作目录 data/raw/ 下的订单退款明细表 CSV 路径
load data infile '/path/to/ecommerce-growth-funnel-abtest/data/raw/order_item_refunds.csv'
into table order_item_refunds
character set utf8mb4
fields terminated by ','
optionally enclosed by '"'
lines terminated by '\n'
ignore 1 rows;


/* 四、导入行数核验 */
select
    'products' as table_name,
    count(*) as actual_rows,
    4 as expected_rows,
    if(count(*) = 4, 'PASS', 'FAIL') as check_status
from products
union all
select
    'website_sessions' as table_name,
    count(*) as actual_rows,
    472871 as expected_rows,
    -- 核对实际行数是否等于预期行数
    if(count(*) = 472871, 'PASS', 'FAIL') as check_status
from website_sessions
union all
select
    'website_pageviews' as table_name,
    count(*) as actual_rows,
    1188124 as expected_rows,
    -- 核对实际行数是否等于预期行数
    if(count(*) = 1188124, 'PASS', 'FAIL') as check_status
from website_pageviews
union all
select
    'orders' as table_name,
    count(*) as actual_rows,
    32313 as expected_rows,
    -- 核对实际行数是否等于预期行数
    if(count(*) = 32313, 'PASS', 'FAIL') as check_status
from orders
union all
select
    'order_items' as table_name,
    count(*) as actual_rows,
    40025 as expected_rows,
    -- 核对实际行数是否等于预期行数
    if(count(*) = 40025, 'PASS', 'FAIL') as check_status
from order_items
union all
select
    'order_item_refunds' as table_name,
    count(*) as actual_rows,
    1731 as expected_rows,
    -- 核对实际行数是否等于预期行数
    if(count(*) = 1731, 'PASS', 'FAIL') as check_status
from order_item_refunds;  -- 查询订单退款明细表
