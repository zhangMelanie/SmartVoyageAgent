# SmartVoyage 项目上下文

## 项目定位

基于 **A2A + MCP + RAG** 的多 Agent 旅游助手，已从"跑通"演进为可写进简历的工程实践：
多会话隔离、订单状态机、RAG 离线评测、跨进程可观测性、真实外部 API、CI 与 Docker Compose。
决策记录见 [docs/ROADMAP.md](docs/ROADMAP.md)，迁移记录见 [docs/MIGRATION.md](docs/MIGRATION.md)。

## 快速命令

```bat
cd SmartVoyage

REM 首次运行：复制环境变量模板并填写真实值（.env 不提交）
copy .env.example .env

REM 一键启动全部服务（Milvus、3 个 MCP、3 个 A2A、FastAPI）
.venv\Scripts\python.exe -m scripts.run_all

REM 只启动 Milvus Lite
scripts\start_milvus.bat

REM 重新初始化旅游团向量（会 DROP 并重建 tour_groups，语料 61 条）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory

REM 已有数据库升级（均非破坏性）
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.migrate_order_events
.venv\Scripts\python.exe -m scripts.sql.migrate_sessions

REM RAG 评测（需先启动 Milvus；--split dev|test|all）
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval --split test

REM 测试（116 条；订单/会话集成测试需要 MySQL）
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m unittest tests.test_orders_integration -v

REM 查看 trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>

REM Docker Compose
docker compose up -d --build
docker compose --profile init run --rm rag-init

REM 网页
http://127.0.0.1:8080
```

## 架构

```
浏览器 → FastAPI :8080 → SessionManager → ChatService（意图识别/路由/规划/汇总）
                                              │ A2A（Task.metadata: trace_id/session_id）
                    ┌─────────────────────────┼──────────────────────┐
                    ▼                         ▼                      ▼
              WeatherAgent :5005        TicketAgent :5006      TripAgent :5007
                    │                         │                      │
                    ▼                         ▼                      ▼
              mcp_weather :8002         mcp_ticket :8001       mcp_trip :8003
                    │                         │                      ├── MySQL（租车/保险/旅游团库存）
                    ▼                         ▼                      ├── Milvus（旅游团 RAG）
               和风天气 API                MySQL                  └── Frankfurter / Nager.Date
```

## 关键文件

| 文件 | 作用 |
| --- | --- |
| `app/settings.py` | 纯配置（环境变量）：LLM、MySQL、Milvus、A2A 地址、限流/API Key、日志/脱敏 |
| `app/config.py` | 兼容层：re-export `app.settings` 与 `infra.db`（新代码直接导入新模块） |
| `app/api.py` | FastAPI：会话、对话 SSE、记忆、`/api/health`、`/metrics`、`/api/traces/{id}` |
| `app/chat.py` | 主助手：意图识别、路由、Planning + ReAct、SSE；LLM/A2A 网络进程级共享 |
| `app/session_manager.py` | 会话级 ChatService LRU 缓存 |
| `app/session_store.py` | `sessions` 表 CRUD（列表/详情/重命名/删除） |
| `app/memory.py` | 按 `session_id` 隔离的短期记忆、用户偏好、查询历史 |
| `app/security.py` | 滑动窗口限流 + 常量时间 API Key 比较 |
| `app/prompts.py` | Prompt 模板（含 `summarize_trip_prompt`、`travel_info` 意图） |
| `app/static/index.html` | 浅色旅行顾问风格前端（会话/记忆/调用链抽屉/健康状态） |
| `agents/a2a_*.py` | 三个 A2A 子代理；`extract_task_trace` + `extract_task_session` |
| `agents/mcp_*.py` | 三个 MCP 工具服务；`agents/order_tools.py` 注册订单管理工具 |
| `domain/providers/` | 数据源抽象：`mock.py`（MySQL）/ `real.py`（占位）/ `factory.py` |
| `domain/orders/` | 订单状态机：乐观锁、幂等冲突、`order_events` 审计、超时 worker、团期校验 |
| `domain/rag/tour_catalog.py` | 旅游团知识库唯一数据源（61 条，35+ 城市） |
| `domain/rag/retrieval.py` | 向量 / BM25 / RRF 混合 / rerank 检索，支持 city/max_price/min_days/max_days |
| `scripts/evaluation/rag_eval.py` | 88 条评测集（dev 50 + test 38，含 7 条难负例），四种策略对比 |
| `infra/db.py` | MySQL 连接池、`get_connection_with_retry()`、`get_milvus_connection()` |
| `infra/request_context.py` | `session_id` contextvars、校验与 A2A Task 恢复 |
| `infra/observability/` | trace/span、LLM token 回调、指标、脱敏、轮转日志、`inspect_trace` CLI |
| `infra/mcp_tools.py` | MCP → LangChain 多参数 `StructuredTool`（修复版），传播 trace/session Header |
| `infra/external.py` | Frankfurter 汇率 / Nager.Date 公共假期（免 Key，带 TTL 缓存） |
| `scripts/sql/` | 建表、示例数据、迁移（orders / order_events / sessions）、向量与库存初始化 |
| `Dockerfile` / `docker-compose.yml` | MySQL + Milvus Standalone + etcd + MinIO + 各服务编排 |
| `.github/workflows/ci.yml` | GitHub Actions：依赖安装 + compileall + unittest |

## 已知坑（改代码前先看）

1. **不要改回 `from python_a2a import to_langchain_tool`。**
   `python-a2a 0.5.4` 自带实现会把多参数 MCP 工具压成单参数 `input`，导致
   `query_tour_group(query_text, city)` 报 `unexpected keyword argument 'input'`。
   项目统一使用 `infra/mcp_tools.py`。
2. **A2AClient 构造会探测 `/agent.json` 并可能等待超时。**
   `app/chat.py` 里用短超时（0.3s）构造后把 `client.timeout` 设为 120，且 LLM / AgentNetwork
   是进程级共享的，不要改回"每个会话 new 一遍"。
3. **Milvus Lite 同一数据目录只允许一个进程。** 端口 `19530`，数据在 `data/milvus/`；
   重复启动会报数据目录被锁。先确认 `milvus_lite` 没有残留进程。
4. **示例业务数据日期集中在 2027-01-01（车票/机票/演出票）与 2026-04~05（旅游团，部分冬季团在 2026-12）。**
   查其他日期返回 `no_data` 是正常的。
5. **MySQL 连接信息从 `.env` 读取**：`MYSQL_HOST / MYSQL_PORT / MYSQL_USER / MYSQL_PASSWORD / MYSQL_DATABASE`，库默认 `travel_rag`。
6. **`DASHSCOPE_API_KEY` 从 `.env` 或系统环境变量读取**；LLM、Embedding、Rerank 都依赖它。`.env.example` 是模板，`.env` 不提交。
7. **`scripts/sql/create_all_tables.sql` 会 DROP DATABASE。** 已有数据时不要重复执行；用 `migrate_*.py` 升级。
8. **PyCharm/VSCode 解释器选 `.venv\Scripts\python.exe`**，不要用全局 Python。
9. **旅游团数据只改 `domain/rag/tour_catalog.py`**，改完必须重跑
   `python -m scripts.sql.init_tour_group_rag` 与 `python -m scripts.sql.init_tour_group_inventory`；
   `tour_id` / `tour_name` 必须唯一（库存表有唯一约束），评测集的 `tour_id` 也依赖这份数据。
10. **`hybrid_rerank` 是默认检索模式**（失败时自动降级 hybrid/BM25）；改检索逻辑后同步跑
    `python -m scripts.evaluation.rag_eval` 并更新 README / ROADMAP 指标。
11. **订单依赖 `orders` / `order_events` / `tour_group_inventory` 三张表。** 已有库先跑
    `migrate_orders`、`migrate_order_events`、`migrate_sessions`，再跑 `init_tour_group_inventory`。
12. **MySQL 记忆表按 `session_id` 隔离**：`user_profiles` 主键是 `(session_id, profile_key)`，
    `short_term_messages` / `query_history` 有 `session_id` 字段。新增记忆相关 SQL 必须带 `session_id`，
    否则会串会话。旧数据默认归入 `default` 会话。
13. **trace / session 跨进程靠约定传播**：ChatService 把 `trace_id/parent_span_id/session_id` 放进
    `Task.metadata`；A2A server 用 `extract_task_trace(task)` + `extract_task_session(task)` 恢复；
    MCP 用 `X-Trace-ID / X-Parent-Span-ID / X-Session-ID`。新增 A2A/MCP 服务时不要漏掉，
    否则链路会断，订单也不会归属当前会话。
14. **支付是模拟的。** 下单只到 `CREATED`，必须显式 `pay_order`；未支付订单由
    MCP 进程内的守护线程每 30 秒扫描取消，`DISABLE_ORDER_EXPIRY_WORKER=1` 可关闭。
15. **同一幂等键不同参数 / 不同用户会返回 `IDEMPOTENCY_CONFLICT`**，这是有意行为，不要改回"直接返回旧订单"。
16. **日志**：span 在 `logs/traces.jsonl`（10MB × 5 轮转）；应用日志 `logs/app.log` 是 JSON Lines
    （含 `trace_id/session_id`）。写入 trace 的字符串会被脱敏，`TRACE_REDACT_PII=0` 可关闭。
17. **`/api/traces/{id}` 与 `inspect_trace` 只读当前 `traces.jsonl`**，归档在 `.1/.2...` 中。
18. **真实外部 API**：`query_exchange_rate`（Frankfurter）、`query_public_holidays`（Nager.Date）
    在 `infra/external.py`，带 5 分钟 TTL 缓存与超时；不要在测试里访问真实网络。
19. **API 安全开关默认关闭**：`SMARTVOYAGE_API_KEY` 为空不做鉴权；限流为单进程内存实现。

## 当前状态

- 天气：真实和风天气 API
- 汇率 / 公共假期：真实 Frankfurter / Nager.Date API（免 Key）
- 票务/租车/保险：MySQL 模拟数据（Provider 抽象，`DATA_SOURCE=mock|real`）
- 旅游团：61 条语料；Milvus + BM25 混合 + rerank（默认 `hybrid_rerank`，失败自动降级）；
  88 条评测集（dev 50 + test 38，7 条难负例），Recall@5 0.9773 / MRR@10 0.9337 / NDCG@5 0.9449；
  7 条带否定词的难负例仍失败（`avoid_rate=0`），是已知短板
- 预订：MySQL 订单状态机（CREATED → PAID → REFUNDED / CANCELLED）；库存乐观锁、幂等冲突、
  `order_events` 审计、团期校验、超时自动取消；100 并发库存 10 → 成功 10 单
- 会话：`sessions` 表 + 会话 API + `SessionManager`；前端刷新恢复历史、切换/删除会话、新对话；
  `X-Session-ID` 跨 A2A/MCP 传播，订单默认归属会话
- 可观测性：trace_id 跨 API / A2A / MCP，span 与 LLM token 写 `logs/traces.jsonl`；
  `/api/health`、`/metrics`、`/api/traces/{id}`、前端调用链抽屉；PII 脱敏与日志轮转
- 工程化：116 条测试（21 条历史集成测试默认跳过）、GitHub Actions CI、Docker Compose

## 编码约定

- 注释和文档以中文为主，保持现有文件风格；
- 新增数据源走 Provider 抽象，不要把模拟逻辑写死进 Agent；
- **下单必须走 `domain.orders.service.OrderService`**，不要在 MCP/Agent 里直接 `UPDATE` 库存；
- 新增业务类型需要同步：`domain.providers` 的 `find_*`、`domain/orders/models.py` 的
  `REQUIRED_PARAMS`、`domain/orders/service.py` 的 `_resolve_item`、
  `domain/providers/mock.py` 的 `STOCK_RESOURCES`、MCP 工具与 Prompt；
- 新增 MCP 工具/SQL/RAG/API 调用时，用 `trace_span` 或 `@traced_tool` 补 span，
  并在新 A2A/MCP 服务中接好 trace + session 传播；
- 新增会话相关接口 / SQL 必须带 `session_id`，并补 `tests/test_api_and_sessions.py` 用例；
- 改动 RAG/检索后，同步更新 `README.md` 与 `docs/ROADMAP.md` 的评测记录；
- 不提交 `.venv/`、`logs/`、`data/milvus/`、`.env`。
