# SmartVoyage 项目上下文

## 项目定位

基于 **A2A + MCP + RAG** 的多 Agent 旅游助手，目标是从"跑通"逐步演进为可写进简历的工程实践。
决策记录与路线图见 [docs/ROADMAP.md](docs/ROADMAP.md)，迁移记录见 [docs/MIGRATION.md](docs/MIGRATION.md)。

## 快速命令

```bat
cd SmartVoyage

REM 首次运行：复制环境变量模板并填写真实值（.env 不提交）
copy .env.example .env

REM 一键启动全部服务（Milvus、3 个 MCP、3 个 A2A、FastAPI）
.venv\Scripts\python.exe -m scripts.run_all

REM 只启动 Milvus Lite
scripts\start_milvus.bat

REM 重新初始化旅游团向量（会 DROP 并重建 tour_groups）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag

REM RAG 评测（需先启动 Milvus；--modes 可只跑部分策略）
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval

REM 已有数据库升级：orders / tour_group_inventory（非破坏性）
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory

REM 订单并发/幂等/超时测试
.venv\Scripts\python.exe -m unittest tests.test_orders_integration -v

REM 查看最近的 trace / 还原指定调用链
.venv\Scripts\python.exe -m infra.observability.inspect_trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>

REM 网页
http://127.0.0.1:8080
```

## 架构

```
浏览器 → FastAPI :8080 → ChatService（意图识别/路由/规划/汇总）
                              │ A2A
              ┌───────────────┼────────────────┐
              ▼               ▼                ▼
        WeatherAgent      TicketAgent       TripAgent
           :5005             :5006            :5007
              │               │                │
              ▼               ▼                ▼
        mcp_weather        mcp_ticket       mcp_trip
           :8002             :8001            :8003
              │               │                ├── MySQL（租车/保险）
              ▼               ▼                └── Milvus（旅游团 RAG）
         和风天气 API        MySQL
```

## 关键文件

| 文件 | 作用 |
| --- | --- |
| `app/config.py` | 全局配置（`.env`）；MySQL 连接池；`get_milvus_connection()` |
| `app/api.py` | FastAPI 入口（网页 + `/api/chat` + SSE） |
| `app/chat.py` | 主助手：意图识别、路由、Planning + ReAct、SSE |
| `app/prompts.py` | 所有 Prompt 模板 |
| `app/memory.py` | 短期记忆、用户偏好、任务上下文（MySQL 持久化） |
| `agents/a2a_*.py` | 三个 A2A 子代理（天气 / 票务 / 行程） |
| `agents/mcp_*.py` | 三个 MCP 工具服务；`agents/order_tools.py` 注册订单管理工具 |
| `domain/providers/` | 数据源抽象：`mock.py`（MySQL）/ `real.py`（占位）/ `factory.py` |
| `domain/orders/` | 订单状态机：乐观锁扣库存、幂等、超时 worker |
| `infra/observability/` | trace/span、LLM token 回调、JSONL 日志、`inspect_trace` CLI |
| `infra/mcp_tools.py` | MCP → LangChain 多参数 `StructuredTool` 转换（**修复版**） |
| `domain/rag/tour_catalog.py` | 旅游团知识库唯一数据源（21 条） |
| `domain/rag/retrieval.py` | 向量 / BM25 / RRF 混合 / gte-rerank 检索统一入口 |
| `domain/rag/metrics.py` | Recall@5 / MRR / NDCG@5 指标函数 |
| `scripts/evaluation/rag_eval.py` | 50 条评测集，四种策略对比 |
| `scripts/sql/init_tour_group_rag.py` | 创建 `tour_groups` 集合并写入 21 条旅游团向量 |
| `scripts/sql/add_orders_and_inventory.sql` | 存量库升级：`orders` + `tour_group_inventory` |
| `scripts/sql/init_tour_group_inventory.py` | 把 21 条旅游团库存同步到 MySQL |
| `scripts/sql/migrate_orders.py` | 执行存量库升级脚本 |
| `scripts/run_all.py` | 本地一键启动器 |
| `docs/ORDERS.md` | 订单状态图、并发结果、幂等与边界说明 |
| `docs/OBSERVABILITY.md` | trace 字段、跨进程传播、调用链示例与边界 |

## 已知坑（改代码前先看）

1. **不要改回 `from python_a2a import to_langchain_tool`。**
   `python-a2a 0.5.4` 自带实现会把多参数 MCP 工具压成单参数 `input`，导致
   `query_tour_group(query_text, city)` 报 `unexpected keyword argument 'input'`。
   项目统一使用 `infra/mcp_tools.py`。
2. **Milvus Lite 同一数据目录只允许一个进程。** 端口 `19530`，数据在 `data/milvus/`；
   重复启动会报数据目录被锁。先确认 `milvus_lite` 没有残留进程。
3. **示例业务数据日期集中在 2027-01-01。** 查其他日期返回 `no_data` 是正常的。
4. **MySQL 连接信息从 `.env` 读取**：`MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD / MYSQL_DATABASE`，库默认 `travel_rag`。
5. **`DASHSCOPE_API_KEY` 从 `.env` 或系统环境变量读取**；LLM 与 Embedding 都依赖它。`.env.example` 是模板，`.env` 不提交。
6. **`scripts/sql/create_all_tables.sql` 会 DROP DATABASE。** 已有数据时不要重复执行。
7. **PyCharm/VSCode 解释器选 `.venv\Scripts\python.exe`**，不要用全局 Python。
8. **旅游团数据只改 `domain/rag/tour_catalog.py`**，改完必须重跑
   `python -m scripts.sql.init_tour_group_rag`，否则向量库与 BM25 语料不一致；
   评测集里的 `tour_id` 也依赖这份数据。
9. **`hybrid` 在 Milvus 不可用时自动降级 BM25**；改检索逻辑后同步跑
   `python -m scripts.evaluation.rag_eval` 并更新 ROADMAP 指标。
10. **订单依赖 `orders` / `tour_group_inventory` 两张表。** 已有库先跑
    `python -m scripts.sql.migrate_orders` 和 `python -m scripts.sql.init_tour_group_inventory`，
    不要重新执行 `create_all_tables.sql`（会 DROP DATABASE）。
11. **支付是模拟的。** 下单只到 `CREATED`，必须显式 `pay_order`；未支付订单由
    MCP 进程内的守护线程每 30 秒扫描取消，`DISABLE_ORDER_EXPIRY_WORKER=1` 可关闭。
12. **trace 跨进程靠约定传播**：ChatService 把 `trace_id/parent_span_id` 放进
    `Task.metadata`；A2A server 用 `extract_task_trace(task)` 恢复；MCP 用
    `X-Trace-ID / X-Parent-Span-ID`。新增 A2A/MCP 服务时不要漏掉这两步，否则链路会断。
13. **trace 日志在 `logs/traces.jsonl`**，每行一个 span；用
    `python -m infra.observability.inspect_trace <trace_id>` 还原调用树。

## 当前状态

- 天气：真实和风天气 API
- 票务/租车/保险：MySQL 模拟数据
- 旅游团：Milvus + BM25 混合检索（默认 `hybrid`，可切 `vector` / `bm25` / `hybrid_rerank`）；
  50 条评测集，hybrid Recall@5 = 1.0，rerank 可把 MRR 提到 0.957 但多约 200ms
- 预订：MySQL 订单状态机（CREATED → PAID → REFUNDED / CANCELLED）；
  库存乐观锁、幂等键、超时自动取消；100 并发库存 10 → 成功 10 单
- 已修复 MCP 多参数工具 bug，全链路和 SSE 已验证
- 可观测性：`trace_id` 跨 API / A2A / MCP，span 与 LLM token 写入 `logs/traces.jsonl`；
  实测「查询火车票」全链路 11.9s，LLM 占 81%，MCP 7ms、MySQL 1ms

## 编码约定

- 注释和文档以中文为主，保持现有文件风格；
- 新增数据源走 Provider 抽象，不要把模拟逻辑写死进 Agent；
- **下单必须走 `domain.orders.service.OrderService`**，不要在 MCP/Agent 里直接 `UPDATE` 库存；
- 新增业务类型需要同步：`domain.providers` 的 `find_*`、`domain/orders/models.py` 的
  `REQUIRED_PARAMS`、`domain/orders/service.py` 的 `_resolve_item`、
  `domain/providers/mock.py` 的 `STOCK_RESOURCES`、MCP 工具与 Prompt；
- 新增 MCP 工具/SQL/RAG/API 调用时，用 `trace_span` 或 `@traced_tool` 补 span，
  并在新 A2A/MCP 服务中接好 trace 传播；
- 改动 RAG/检索后，同步更新 `docs/ROADMAP.md` 的评测记录；
- 不提交 `.venv/`、`logs/`、`data/milvus/`、`.env`。