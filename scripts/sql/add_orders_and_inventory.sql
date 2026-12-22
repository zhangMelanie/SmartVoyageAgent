-- ============================================================
-- 存量数据库升级脚本（非破坏性）
-- 新增：orders 订单表、tour_group_inventory 旅游团库存表
-- 执行：
--   mysql -uroot -p < sql\add_orders_and_inventory.sql
-- 或：
--   .venv\Scripts\python.exe sql\migrate_orders.py
-- ============================================================

USE travel_rag;

-- ==================== 订单表 ====================
CREATE TABLE IF NOT EXISTS orders (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '主键',
    order_no VARCHAR(40) NOT NULL COMMENT '订单号，对外展示',
    idempotency_key VARCHAR(80) NULL COMMENT '幂等键，唯一；NULL 不参与唯一约束',
    user_id VARCHAR(64) NOT NULL DEFAULT 'anonymous' COMMENT '用户标识',
    biz_type VARCHAR(20) NOT NULL COMMENT '业务类型：train/flight/concert/car_rental/tour_group/insurance',
    resource_type VARCHAR(40) NOT NULL COMMENT '库存表名，如 train_tickets',
    resource_id VARCHAR(64) NOT NULL COMMENT '库存主键（旅游团为 tour_id 字符串）',
    resource_name VARCHAR(200) NOT NULL COMMENT '资源名称快照',
    resource_date DATE NULL COMMENT '出行/生效日期',
    quantity INT NOT NULL COMMENT '数量',
    unit_price DECIMAL(10,2) NOT NULL COMMENT '单价快照',
    total_amount DECIMAL(12,2) NOT NULL COMMENT '总金额',
    status VARCHAR(20) NOT NULL COMMENT 'CREATED/PAID/CANCELLED/REFUNDED',
    inventory_managed TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否参与库存扣减（保险为 0）',
    request_payload JSON NULL COMMENT '下单参数快照',
    payment_ref VARCHAR(80) NULL COMMENT '模拟支付流水号',
    cancel_reason VARCHAR(200) NULL COMMENT '取消/退款原因',
    expires_at DATETIME NOT NULL COMMENT '支付截止时间',
    paid_at DATETIME NULL COMMENT '支付时间',
    closed_at DATETIME NULL COMMENT '关闭（取消/退款）时间',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_order_no (order_no),
    UNIQUE KEY uk_idempotency (idempotency_key),
    KEY idx_status_expires (status, expires_at),
    KEY idx_user_created (user_id, created_at),
    KEY idx_resource (resource_type, resource_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='订单状态机';

-- ==================== 旅游团库存表 ====================
-- RAG（Milvus）负责语义检索；真正的报名库存放在 MySQL，才能用事务扣减。
CREATE TABLE IF NOT EXISTS tour_group_inventory (
    tour_id VARCHAR(20) NOT NULL PRIMARY KEY COMMENT '团号，如 YN001',
    tour_name VARCHAR(200) NOT NULL COMMENT '团名',
    price DECIMAL(10,2) NOT NULL COMMENT '价格（元/人）',
    total_seats INT NOT NULL COMMENT '总名额',
    remaining_seats INT NOT NULL COMMENT '剩余名额',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_tour_name (tour_name),
    CONSTRAINT chk_tour_remaining CHECK (remaining_seats >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='旅游团报名库存（事务扣减用）';
-- ==================== 订单审计事件表 ====================
CREATE TABLE IF NOT EXISTS order_events (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY COMMENT '主键',
    order_no VARCHAR(40) NOT NULL COMMENT '订单号',
    from_status VARCHAR(20) NULL COMMENT '变更前状态',
    to_status VARCHAR(20) NOT NULL COMMENT '变更后状态',
    action VARCHAR(30) NOT NULL COMMENT 'CREATE/PAY/CANCEL/REFUND/EXPIRE',
    detail JSON NULL COMMENT '支付流水号、取消原因等',
    created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '事件时间',
    KEY idx_order_events_order (order_no, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='订单状态流转审计';
