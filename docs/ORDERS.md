# 订单状态机与数据源抽象

> 更新时间：2026-12-22
> 关联文档：[README](../README.md) · [ROADMAP](ROADMAP.md)

## 1. 数据源抽象（P0 4.1）

### 1.1 结构

```
Agent / MCP 工具
      │
      ▼
providers.factory  ── DATA_SOURCE=mock ──▶ MockTicketProvider / MockTripProvider ──▶ MySQL
                   └─ DATA_SOURCE=real ──▶ RealTicketProvider / RealTripProvider ──▶ 第三方 API（占位）
```

- 协议定义在 `domain/providers/base.py`：`TicketProvider`、`RentalProvider`、`InsuranceProvider`，
  由 `TripProvider` 聚合租车与保险能力；
- 查询与库存操作都通过 Provider，MCP / Agent 层不再直接写 SQL；
- `DATA_SOURCE=real` 时返回明确的“尚未接入”错误，不伪造成功结果；
- 切换数据源只改环境变量或 `config.data_source`，Agent / MCP 代码不变。

### 1.2 验收

- `tests/test_provider_factory.py` 验证 mock / real / 未知数据源三种情况；
- 注入 Fake Provider 后，`TicketService` 查询逻辑无需修改即可工作。

## 2. 订单状态机（P1 4.6）

### 2.1 状态流转

```
CREATED ──pay_order──▶ PAID ──refund_order──▶ REFUNDED

CREATED ──cancel_order / 超时 worker──▶ CANCELLED
```

`CANCELLED` 与 `REFUNDED` 都是终态，不能再流转。

| 当前状态 | 操作 | 目标状态 | 库存处理 |
| --- | --- | --- | --- |
| CREATED | `pay_order` | PAID | 保持锁定 |
| CREATED | `cancel_order` | CANCELLED | 释放 |
| CREATED | 超时 worker | CANCELLED | 释放 |
| PAID | `refund_order` | REFUNDED | 释放 |
| PAID | `cancel_order` | 拒绝（INVALID_STATE） | 不变 |
| CANCELLED / REFUNDED | 任意 | 幂等返回或拒绝 | 不变 |

### 2.2 库存与并发

参与库存扣减的资源：

| 业务 | 库存表 | 字段 |
| --- | --- | --- |
| 火车票 | `train_tickets` | `remaining_seats` |
| 机票 | `flight_tickets` | `remaining_seats` |
| 演出票 | `concert_tickets` | `remaining_seats` |
| 租车 | `car_rentals` | `total_available` |
| 旅游团报名 | `tour_group_inventory` | `remaining_seats` |
| 保险 | —（无库存） | — |

扣减语句使用条件更新，靠 InnoDB 行锁保证原子性：

```sql
UPDATE train_tickets
SET remaining_seats = remaining_seats - %s
WHERE id = %s AND remaining_seats >= %s;
```

`rowcount != 1` 即视为库存不足，整个事务回滚（订单插入也会回滚）。

### 2.3 幂等

- `orders.idempotency_key` 有唯一索引；
- 相同幂等键的重复请求直接返回已有订单，不再扣库存；
- 并发重复提交时，后到的事务在唯一索引上等待，冲突后回滚并返回已创建订单；
- 幂等键由调用方提供；MCP 工具参数 `idempotency_key` 为可选。

### 2.4 超时取消

- 创建订单时写入 `expires_at`（默认 15 分钟，`config.order_timeout_minutes`）；
- MCP 启动时运行守护线程，每 30 秒调用一次 `expire_overdue()`；
- 扫描和关闭都在事务内完成，条件更新保证多进程重复扫描不会重复释放库存；
- 用户支付或查询订单时也会先检查本单是否超时。

### 2.5 数据库

新增两张表（非破坏性升级）：

- `scripts/sql/add_orders_and_inventory.sql`
- `scripts/sql/migrate_orders.py`
- `scripts/sql/init_tour_group_inventory.py`

```bat
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory
```

## 3. 验证结果

### 3.1 并发不超卖

`tests/test_orders_integration.py::test_concurrent_100_orders_do_not_oversell`：

- 测试车次库存：10
- 并发请求：100（100 个线程，各自唯一幂等键）
- 成功订单：10
- `OUT_OF_STOCK`：90
- 最终库存：0
- 订单表记录：10

### 3.2 其他用例

| 用例 | 结果 |
| --- | --- |
| 相同幂等键重复下单 | 只扣 1 次库存，返回同一订单号 |
| 20 并发相同幂等键 | 只生成 1 个订单，扣 1 次库存 |
| 超时未支付 | `expire_overdue()` → CANCELLED，库存恢复 |
| 支付后取消 | 拒绝，提示使用退款 |
| 支付后退款 | REFUNDED，库存恢复 |
| 保险下单 | `inventory_managed=0`，不扣库存 |
| 旅游团报名取消 | 名额扣减后释放 |

运行：

```bat
.venv\Scripts\python.exe -m unittest tests.test_orders_integration -v
.venv\Scripts\python.exe -m unittest tests.test_provider_factory -v
```

## 4. MCP 工具

票务 MCP（:8001）：

- `order_train` / `order_flight` / `order_concert`：创建订单并锁定库存，返回 CREATED；
- `pay_order` / `cancel_order` / `refund_order` / `query_order`：状态流转与查询。

行程 MCP（:8003）：

- `order_car_rental` / `order_tour_group` / `order_insurance`；
- 同样注册 `pay_order` / `cancel_order` / `refund_order` / `query_order`。

## 5. 已知边界

- 支付是模拟的，`pay_order` 直接标记 PAID，没有接入真实支付网关；
- `domain/providers/real.py` 目前是占位实现，接入真实 API 时按同样签名补全；
- 旅游团语义检索仍走 Milvus，报名库存以 MySQL 为准，查询结果会用 MySQL 余位覆盖 Milvus 展示值；
- 订单状态机覆盖 MySQL 库存资源；真实第三方占座接口需要额外的补偿事务设计。