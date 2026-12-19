/* 一、创建数据库与字符集配置 */
create database if not exists maven_fuzzy_factory
    default character set utf8mb4
    collate utf8mb4_unicode_ci;

use maven_fuzzy_factory;
set names utf8mb4;


/* 二、按主表到子表顺序创建 6 张核心业务表 */

/* 表 1：商品维度表 */
create table if not exists products (
    -- 商品唯一编号；非负大整数，必填
    product_id   bigint unsigned not null comment '商品ID（主键）',
    -- 商品上架时间；日期时间类型，必填
    created_at   datetime        not null comment '商品上架时间',
    -- 商品名称；最长 100 字符的变长字符串，必填
    product_name varchar(100)    not null comment '商品名称',
    primary key (product_id)  -- 设置主键（唯一且非空）
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='商品信息维度表';

/* 表 2：网站访问会话事实表 */
create table if not exists website_sessions (
    -- 访问会话唯一编号；非负大整数，必填
    website_session_id bigint unsigned  not null comment '会话ID（主键）',
    -- 会话开始访问时间；日期时间类型，必填
    created_at         datetime         not null comment '访问时间',
    -- 访客编号；同一用户多次访问共用此编号
    user_id            bigint unsigned  not null comment '用户ID',
    -- 是否回访（0=首次访问，1=回访）；1 字节非负微整数
    is_repeat_session  tinyint unsigned not null comment '是否回访（0=首次,1=回访）',
    -- 流量来源渠道；允许为空（原始数据含字符串 NULL 异常值）
    utm_source         varchar(50)      null     comment '流量来源渠道',
    -- 推广活动名称（如 nonbrand / brand）；允许为空
    utm_campaign       varchar(50)      null     comment '推广活动名称',
    -- 广告内容或广告位标识；允许为空
    utm_content        varchar(50)      null     comment '广告位标识',
    -- 访问设备类型（desktop / mobile）；允许为空
    device_type        varchar(20)      null     comment '设备类型（desktop/mobile）',
    -- 来路页面网址（用于还原自然搜索与直接访问）；允许为空
    http_referer       varchar(255)     null     comment '来路页面URL',
    primary key (website_session_id),
    index idx_sessions_created (created_at),
    index idx_sessions_user (user_id),
    index idx_sessions_utm (utm_source, utm_campaign),
    index idx_sessions_device (device_type)
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='网站访问会话事实表';

/* 表 3：页面点击流事实表 */
create table if not exists website_pageviews (
    -- 页面浏览记录唯一编号；非负大整数，必填
    website_pageview_id bigint unsigned not null comment '浏览记录ID（主键）',
    -- 页面浏览时间；日期时间类型，必填
    created_at          datetime        not null comment '页面浏览时间',
    -- 所属会话编号；关联网站访问会话表的外键
    website_session_id  bigint unsigned not null comment '所属会话ID（外键）',
    -- 访问页面路径（如 /home、/lander-1、/products）；必填
    pageview_url        varchar(100)    not null comment '访问页面路径',
    primary key (website_pageview_id),
    -- 会话与浏览编号联合索引，加速按访问顺序还原点击流漏斗
    index idx_pageviews_session_pv (website_session_id, website_pageview_id),
    index idx_pageviews_url (pageview_url),
    index idx_pageviews_created (created_at),
    constraint fk_pageviews_session
        foreign key (website_session_id)
        references website_sessions (website_session_id)
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='页面点击流明细事实表';

/* 表 4：订单主表 */
create table if not exists orders (
    -- 订单唯一编号；非负大整数，必填
    order_id           bigint unsigned   not null comment '订单ID（主键）',
    -- 下单成交时间；日期时间类型，必填
    created_at         datetime          not null comment '下单成交时间',
    -- 成单来源会话编号；关联会话表的外键
    website_session_id bigint unsigned   not null comment '成单来源会话ID（外键）',
    -- 下单用户编号；非负大整数，必填
    user_id            bigint unsigned   not null comment '下单用户ID',
    -- 主商品编号；关联商品维度表的外键
    primary_product_id bigint unsigned   not null comment '主商品ID（外键）',
    -- 购买商品总件数；2 字节非负小整数，必填
    items_purchased    smallint unsigned not null comment '购买商品总件数',
    -- 订单总金额（美元）；10 位定点数保留 2 位小数（避免浮点误差）
    price_usd          decimal(10, 2)    not null comment '订单总金额（美元）',
    -- 订单商品总成本（美元）；10 位定点数保留 2 位小数
    cogs_usd           decimal(10, 2)    not null comment '订单商品总成本（美元）',
    primary key (order_id),
    index idx_orders_created (created_at),
    index idx_orders_user (user_id),
    index idx_orders_session (website_session_id),
    -- 主商品编号索引，加速按主商品分组统计
    index idx_orders_primary_product (primary_product_id),
    constraint fk_orders_session
        foreign key (website_session_id)
        references website_sessions (website_session_id),
    constraint fk_orders_product
        foreign key (primary_product_id)
        references products (product_id)
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='订单主事实表';

/* 表 5：订单商品明细表 */
create table if not exists order_items (
    -- 订单商品明细唯一编号；非负大整数，必填
    order_item_id   bigint unsigned  not null comment '订单商品明细ID（主键）',
    -- 明细创建时间；日期时间类型，必填
    created_at      datetime         not null comment '明细创建时间',
    -- 所属订单编号；关联订单主表的外键
    order_id        bigint unsigned  not null comment '所属订单ID（外键）',
    -- 商品编号；关联商品维度表的外键
    product_id      bigint unsigned  not null comment '商品ID（外键）',
    -- 是否为主商品（1=主商品，0=搭售加购商品）；1 字节非负微整数
    is_primary_item tinyint unsigned not null comment '是否为主商品（1=主,0=搭售）',
    -- 单品售价（美元）；定点数精确到分
    price_usd       decimal(10, 2)   not null comment '单品售价（美元）',
    -- 单品成本（美元）；定点数精确到分
    cogs_usd        decimal(10, 2)   not null comment '单品成本（美元）',
    primary key (order_item_id),
    index idx_order_items_created (created_at),
    index idx_order_items_order (order_id),
    index idx_order_items_product (product_id),
    constraint fk_order_items_order
        foreign key (order_id)
        references orders (order_id),
    constraint fk_order_items_product
        foreign key (product_id)
        references products (product_id)
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='订单商品明细事实表';

/* 表 6：订单退款明细表 */
create table if not exists order_item_refunds (  -- 若订单退款明细表不存在则创建
    -- 退款记录唯一编号；非负大整数，必填
    order_item_refund_id bigint unsigned not null comment '退款记录ID（主键）',
    -- 退款发生时间；日期时间类型，必填
    created_at           datetime        not null comment '退款发生时间',
    -- 对应订单商品明细编号；关联订单商品明细表的外键
    order_item_id        bigint unsigned not null comment '订单商品明细ID（外键）',
    -- 对应订单编号；关联订单主表的外键
    order_id             bigint unsigned not null comment '对应订单ID（外键）',
    -- 退款金额（美元）；定点数精确到分
    refund_amount_usd    decimal(10, 2)  not null comment '退款金额（美元）',
    primary key (order_item_refund_id),  -- 设置退款记录编号为主键
    index idx_refunds_created (created_at),  -- 退款时间索引，加速月度趋势统计
    index idx_refunds_order_item (order_item_id),  -- 订单明细索引，加速单品退款计算
    index idx_refunds_order (order_id),
    constraint fk_refunds_order_item
        foreign key (order_item_id)
        references order_items (order_item_id),
    constraint fk_refunds_order
        foreign key (order_id)
        references orders (order_id)
) engine=innodb
  default charset=utf8mb4
  collate=utf8mb4_unicode_ci
  comment='订单退款明细事实表';


/* 三、校验建表结果 */
show tables;
