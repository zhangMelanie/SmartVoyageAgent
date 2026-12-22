# SmartVoyage · 多 Agent 智能旅行助手

[![CI](https://github.com/zhangMelanie/SmartVoyageAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/zhangMelanie/SmartVoyageAgent/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-2f6b5e.svg)](LICENSE)

基于 **A2A（Agent-to-Agent）+ MCP（Model Context Protocol）+ RAG** 的多智能体旅行助手。
用户用自然语言提问，主助手完成意图识别、路由与任务规划，再调用天气、票务、行程三个子 Agent；
子 Agent 通过 MCP 工具访问 MySQL、Milvus、和风天气以及真实的汇率 / 公共假期 API，最终汇总成一段连贯回复。

前端是独立的浅色旅行顾问风格界面（原生 HTML/CSS/JS，无外部 CDN），支持 SSE 流式回复、
多会话历史、记忆与偏好管理、服务健康状态和「查看调用链」抽屉。

---

## 1. 项目亮点

- **A2A + MCP 双层多智能体架构**：3 个领域 Agent（天气 / 票务 / 行程）各自通过独立 MCP 服务访问数据，主助手负责意图识别、启发式路由（简单任务跳过规划）与 ReAct 汇总。
- **修复 `python-a2a` 多参数 MCP 工具 bug**：`infra/mcp_tools.py` 根据 MCP JSON Schema 动态生成 Pydantic 模型与 `StructuredTool`，解决 `python-a2a 0.5.4` 把多参数工具压成单参数 `input` 的问题。
- **RAG 检索与离线评测**：61 条旅游团语料、Milvus 向量 + 纯 Python BM25 + RRF 混合 + `gte-rerank-v2` 精排，支持城市 / 预算 / 天数结构化过滤；88 条评测集（dev 50 + test 38，含难负例），默认 `hybrid_rerank`，Recall@5 **0.9773**、MRR@10 **0.9337**、NDCG@5 **0.9449**。
- **订单状态机与并发控制**：`CREATED → PAID → REFUNDED / CANCELLED`，库存乐观锁、幂等键（含参数冲突检测）、超时自动取消、`order_events` 审计、团期校验；100 并发下单库存 10 → 成功 10、超卖 0。
- **多会话隔离**：每个会话独立的短期记忆、用户偏好、查询历史和订单归属；`X-Session-ID` 通过 A2A `Task.metadata` 与 MCP Header 跨进程传播。
- **可观测性**：`trace_id` 贯穿 API / A2A / MCP / LLM / DB / RAG / 外部 API，记录耗时与 token；JSON Lines 日志自动轮转、PII 脱敏、Prometheus `/metrics`、健康检查与前端调用链查看。
- **真实与模拟的边界清晰**：天气、汇率、公共假期是真实 API；票务 / 租车 / 保险因个人开发者无法获得商务授权，用 Provider 抽象 + MySQL 模拟数据实现，`DATA_SOURCE` 可切换。
- **工程化**：116 条测试（21 条历史集成测试默认跳过）、GitHub Actions CI、Docker Compose 编排 MySQL + Milvus Standalone + 全部服务。

---

## 2. 数据来源与真实性

| 能力 | 数据来源 | 真实性 | 说明 |
| --- | --- | --- | --- |
| 天气查询 | 和风天气 API | ✅ 真实 API | 城市编码、日期范围处理 |
| 汇率换算 | [Frankfurter](https://frankfurter.app)（欧洲央行参考汇率） | ✅ 真实 API（免 Key） | 3 位货币代码校验、超时处理、5 分钟 TTL 缓存 |
| 公共假期 | [Nager.Date](https://date.nager.at) | ✅ 真实 API（免 Key） | ISO 两位国家代码，返回日期 / 本地名称 |
| 火车票 / 机票 / 演出票 | MySQL 模拟数据 | ⚠️ 模拟 | 个人拿不到 12306 / 航司出票接口 |
| 租车 / 保险 | MySQL 模拟数据 | ⚠️ 模拟 | 走 Provider 抽象，可替换真实 Adapter |
| 旅游团推荐 | Milvus + BM25 + rerank，61 条语料 | ✅ 知识库检索 | `domain/rag/tour_catalog.py` 为唯一数据源 |
| 预订 / 订单 | MySQL 订单状态机 | ✅ 状态机 / 并发；⚠️ 模拟支付 | `pay_order` 直接标记 PAID，不接真实支付网关 |
| 多轮记忆 | MySQL 按会话隔离 | ✅ 真实持久化 | 会话、偏好、短期对话、查询历史 |

> 为什么票务用模拟数据：12306、航司、携程、保险出单都需要企业资质与商务合同。
> 与其伪造"看起来真实"的接口，不如用 Provider 抽象把数据边界显式化——切换 `DATA_SOURCE=real`
> 时只需补全 `domain/providers/real.py`，MCP 工具和 A2A Agent 无需修改。

---

## 3. 功能概览

| 能力 | 入口 | 说明 |
| --- | --- | --- |
| 多轮对话 | `POST /api/chat`、`POST /api/chat/stream`（SSE） | 意图识别 → 启发式路由 / Planning → ReAct → 汇总 |
| 多会话 | `POST/GET/PATCH/DELETE /api/sessions` | 会话列表、历史恢复、重命名、删除；前端 localStorage 记住当前会话 |
| 记忆与偏好 | `GET /api/memory`、`POST /api/memory/profile`、`POST /api/memory/clear` | 按 `session_id` 隔离，刷新后可恢复 |
| 天气 | WeatherAgent → `mcp_weather` | 真实和风天气 API |
| 票务 | TicketAgent → `mcp_ticket` | 查询、下单、支付、取消、退款、查单、订单列表 |
| 行程 | TripAgent → `mcp_trip` | 租车、保险、旅游团 RAG（城市 / 预算 / 天数过滤）、汇率、公共假期、订单管理 |
| 可观测 | `GET /api/traces/{trace_id}`、`GET /metrics`、`GET /api/health` | 调用链、Prometheus 指标、依赖健康状态 |
| 安全 | 可选 `SMARTVOYAGE_API_KEY`、限流、消息长度限制 | 公网部署时通过环境变量启用 |

### 前端界面

- 浅色暖象牙 / 森林绿配色，顶部服务健康胶囊、右上角「新对话」；
- 侧边栏三个标签：**协作网络**（Agent 卡片）、**对话**（会话列表 / 切换 / 删除）、**记忆与偏好**；
- 每条助手回复下方显示耗时、trace 短 ID 与「查看调用链」，打开右侧抽屉展示 span 树、耗时与 token；
- 刷新页面自动恢复当前会话的最近对话（短期记忆窗口默认 20 条，`SHORT_TERM_LIMIT` 可调）；
- 移动端侧边栏抽屉适配、`prefers-reduced-motion`、轻量安全 Markdown 渲染（先转义 HTML）。

---

## 4. 系统架构

```mermaid
flowchart TB
    Browser["浏览器 (app/static)"] -->|HTTP / SSE| API["FastAPI app/api.py :8080"]
    API --> SM["SessionManager / ChatService"]
    SM -->|A2A Task.metadata: trace/session| WA["WeatherAgent :5005"]
    SM -->|A2A| TA["TicketAgent :5006"]
    SM -->|A2A| TRA["TripAgent :5007"]

    WA -->|MCP| MW["mcp_weather :8002"]
    TA -->|MCP| MT["mcp_ticket :8001"]
    TRA -->|MCP| MTR["mcp_trip :8003"]

    MW --> QW["和风天气 API"]
    MT --> DB[("MySQL 8")]
    MTR --> DB
    MTR --> MV[("Milvus 向量库")]
    MTR --> EXT["Frankfurter / Nager.Date"]
    API --> DB
    API --> MV
    API --> LOG["logs/traces.jsonl + app.log"]
```

核心链路：

```
浏览器 → FastAPI → ChatService（意图识别 / 路由 / 规划 / 汇总）
                    │ A2A（trace_id、session_id 放 Task.metadata）
        ┌───────────┼────────────┐
        ▼           ▼            ▼
  WeatherAgent   TicketAgent   TripAgent
        │           │            │
        ▼           ▼            ▼
   mcp_weather   mcp_ticket   mcp_trip
        │           │            ├── MySQL（租车 / 保险 / 旅游团库存）
        ▼           ▼            ├── Milvus（旅游团 RAG）
     和风天气 API   MySQL        └── 外部 API（汇率 / 公共假期）
```

---

## 5. 技术栈

- **大模型**：Qwen（OpenAI 兼容接口，`langchain-openai`）
- **多智能体**：`python-a2a 0.5.4`（A2A 协议）
- **工具协议**：MCP（`python-a2a` FastMCP + 自研多参数 `StructuredTool` 桥接）
- **向量数据库**：Milvus（本地开发使用 **Milvus Lite**；Docker 使用 Milvus Standalone）
- **关系数据库**：MySQL 8（`mysql-connector-python` 连接池）
- **Web**：FastAPI + Uvicorn + 原生 HTML/CSS/JS（SSE）
- **Embedding / Rerank**：DashScope `text-embedding-v3`（1024 维）、`gte-rerank-v2`
- **外部 API**：和风天气、Frankfurter、Nager.Date
- **可观测性**：自研 trace/span + JSON Lines + Prometheus 文本指标（字段可平移到 OpenTelemetry）
- **测试 / 部署**：unittest、GitHub Actions、Docker Compose

---

## 6. 快速开始

### 6.1 环境要求

| 组件 | 版本 / 说明 |
| --- | --- |
| Python | 3.11 |
| MySQL | 8.x，数据库 `travel_rag` |
| Milvus | Milvus Lite 3.2.2（随依赖安装，Windows 免 Docker） |
| 环境变量 | 复制 `.env.example` 为 `.env` 并填写真实值 |

### 6.2 本地启动（Windows）

```bat
cd SmartVoyage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

REM 配置本地密钥（.env 已被 .gitignore 忽略）
copy .env.example .env

REM 1. 初始化 MySQL（会重建 travel_rag，已有数据请勿执行）
mysql -uroot -p < scripts\sql\create_all_tables.sql
mysql -uroot -p < scripts\sql\insert_Jan01_data.sql

REM 2. 一键启动 Milvus / 3 个 MCP / 3 个 A2A / FastAPI
.venv\Scripts\python.exe -m scripts.run_all

REM 3. 首次构建旅游团向量（61 条；修改 tour_catalog.py 后也需重跑）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory
```

打开 <http://127.0.0.1:8080>。

**已有数据库升级（非破坏性）：**

```bat
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.migrate_order_events
.venv\Scripts\python.exe -m scripts.sql.migrate_sessions
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory
```

> `scripts/sql/create_all_tables.sql` 包含 `DROP DATABASE`，只用于全新初始化。

### 6.3 Docker Compose

```bash
cp .env.example .env   # 填写 DASHSCOPE_API_KEY、QWEATHER_* 等

docker compose up -d --build
# 首次初始化 61 条旅游团向量（需要 DASHSCOPE_API_KEY）
docker compose --profile init run --rm rag-init
```

服务：`mysql`、`etcd`、`minio`、`milvus`、3 个 MCP、3 个 A2A、`api`。
访问 <http://127.0.0.1:8080>；未初始化 Milvus 时 RAG 会自动降级为 BM25。

### 6.4 常用命令

```bat
REM 只启动 Milvus Lite
scripts\start_milvus.bat

REM 单元测试 / 集成测试（订单与会话集成测试需要 MySQL）
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe -m unittest tests.test_orders_integration -v

REM RAG 评测（全部 / 只跑 test 集）
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval --split test

REM 查看 trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>
```

---

## 7. API 速览

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| `GET` | `/` | 前端页面 |
| `POST` | `/api/sessions` | 创建会话 |
| `GET` | `/api/sessions` | 会话列表（标题、消息数、最后一条消息、更新时间） |
| `GET` | `/api/sessions/{session_id}` | 会话详情 + 历史消息 + 记忆 |
| `PATCH` | `/api/sessions/{session_id}` | 重命名会话 |
| `DELETE` | `/api/sessions/{session_id}` | 删除会话及其记忆 |
| `POST` | `/api/chat` | 普通对话（body：`message`、`session_id` 可选） |
| `POST` | `/api/chat/stream` | SSE 流式对话；事件 `meta` / `chunk` / `done` / `[DONE]` |
| `GET` | `/api/memory?session_id=` | 当前会话记忆状态 |
| `POST` | `/api/memory/profile` | 更新用户偏好（body：`profile`、`session_id`） |
| `POST` | `/api/memory/clear?session_id=` | 清空当前会话记忆 |
| `GET` | `/api/agents` | 子 Agent 卡片 |
| `GET` | `/api/health` | MySQL / Milvus / A2A 健康检查 |
| `GET` | `/metrics` | Prometheus 文本指标 |
| `GET` | `/api/traces/{trace_id}` | 某次对话的完整 span 列表 |

安全开关（`.env`）：

- `SMARTVOYAGE_API_KEY`：留空关闭校验；设置后 `/api/*`（`/api/health` 除外）需携带 `X-API-Key` 或 `Authorization: Bearer`；
- `RATE_LIMIT_PER_MINUTE`：按「客户端 IP + 会话」滑动窗口限流（默认 60，内存实现）；
- `MAX_MESSAGE_LENGTH`：单条消息最大长度（默认 2000，超出返回 422）。

---

## 8. RAG 评测

- 语料：`domain/rag/tour_catalog.py`，**61 条**旅游团，覆盖 35+ 城市；
- 评测集：`scripts/evaluation/rag_eval.py`，**88 条** = dev 50（原有基线，部分带城市/预算/天数过滤）+ test 38（独立改写、7 条带 `avoid` 的难负例、14 条结构化过滤）；
- 指标：Recall@5、MRR@10、NDCG@5、平均耗时、`avoid_rate`（难负例干扰项未进入 Top5 的比例）；
- 结构化过滤：`city`、`max_price`、`min_days`、`max_days` 在向量（Milvus 表达式）、BM25、RRF、rerank 全链路生效。

**结果（2026-12-22，61 条语料 / 88 条查询）：**

| 策略 | Recall@5 | MRR@10 | NDCG@5 | 平均耗时(ms) | avoid_rate↑ |
| --- | --- | --- | --- | --- | --- |
| vector | 0.9545 | 0.8606 | 0.8840 | 9.4 | 0.1429 |
| bm25 | 0.9432 | 0.8883 | 0.9021 | 0.6 | 0.1429 |
| hybrid | 0.9545 | 0.8678 | 0.8901 | 6.9 | 0.0000 |
| **hybrid_rerank（默认）** | **0.9773** | **0.9337** | **0.9449** | 197.3 | 0.0000 |

分数据集：

| 策略 | dev Recall@5 / MRR | test Recall@5 / MRR | test avoid_rate |
| --- | --- | --- | --- |
| vector | 0.9400 / 0.7847 | 0.9737 / 0.9605 | 0.1429 |
| bm25 | 0.9200 / 0.8333 | 0.9737 / 0.9605 | 0.1429 |
| hybrid | 0.9400 / 0.8033 | 0.9737 / 0.9526 | 0.0000 |
| **hybrid_rerank** | **0.9600 / 0.9033** | **1.0000 / 0.9737** | 0.0000 |

**结论与取舍：**

1. 语料从 21 条扩到 61 条并加入独立 test 集后，指标不再饱和，更能反映真实检索能力；
2. rerank 在 Recall / MRR / NDCG 上全面领先，因此默认切到 `hybrid_rerank`（调用失败自动降级 hybrid / BM25），代价约 200ms；
3. **已知短板**：7 条带否定词（"不想去迪士尼 / 不去敦煌"等）的难负例，所有策略 `avoid_rate` 都偏低或为 0——检索层不理解否定语义，需要 LLM 查询改写或规则化否定过滤。

完整结果在 `scripts/evaluation/results/`。

---

## 9. 订单状态机

```
CREATED ──pay_order──▶ PAID ──refund_order──▶ REFUNDED
   │
   ├─cancel_order / 超时 worker──▶ CANCELLED
```

- 库存扣减：`UPDATE ... SET remaining = remaining - n WHERE id = %s AND remaining >= n`，条件更新 + 事务保证不超卖；
- 幂等：唯一索引 + 请求指纹比对；同键不同参数 / 不同用户返回 `IDEMPOTENCY_CONFLICT`；
- 超时：`expires_at` 到期后由守护线程每 30 秒扫描，支付 / 取消 / 超时都用 `SELECT ... FOR UPDATE` 串行化；
- 审计：`order_events` 记录 `CREATE / PAY / CANCEL / REFUND / EXPIRE`（与状态变更同事务），`query_order` 返回 `events`；
- 会话归属：未显式传 `user_id` 时使用当前 `X-Session-ID`，`list_orders` 只返回当前会话订单；
- 验证：100 并发库存 10 → 10 成功、0 超卖；同键并发只生成 1 单；并发竞态只关闭一次、库存只释放一次。

详见 [docs/ORDERS.md](docs/ORDERS.md)。

---

## 10. 可观测性

- 每次请求一个 `trace_id`，跨 API / A2A / MCP 传递：A2A 放 `Task.metadata`，MCP 放 `X-Trace-ID` / `X-Parent-Span-ID`；
- span 字段：`operation / component / kind / duration_ms / status / attributes`，LLM span 额外记录 `prompt_tokens / completion_tokens / total_tokens`；
- 日志：`logs/traces.jsonl`（span）与 `logs/app.log`（应用 JSON Lines，含 `trace_id / session_id`），均 10MB × 5 轮转；
- 脱敏：手机号、邮箱、身份证号、`Bearer` token、`sk-...`、`api_key=...` 在落盘前被替换；`chat.request.input` 默认截断到 200 字符；
- `/metrics`：span 计数 / 耗时、LLM token、HTTP 请求计数 / 耗时（Prometheus 文本格式）；
- 健康检查：`/api/health` 返回 MySQL、Milvus、3 个 A2A 子代理状态；
- 前端：每条回复显示耗时与 trace 短 ID，可打开「调用链」抽屉查看 span 树、耗时与 token。

示例（实测「1000 人民币等于多少日元」）：

```
chat.request [chat] 9629ms
├─ chat.intent [chat] 981ms
│  └─ llm.chat [chat.llm] 979ms
├─ a2a.client.TripAssistant [chat] 6038ms
│  └─ a2a.TripAssistant [a2a-trip] 3992ms
│     ├─ llm.chat [a2a-trip.llm] 1666ms
│     ├─ mcp.client.query_exchange_rate [mcp-client] 4.7ms
│     │  └─ query_exchange_rate [mcp-trip] 0.64ms   # 命中 TTL 缓存
│     └─ llm.chat [a2a-trip.llm] 2128ms
└─ llm.chat [chat.llm] 2591ms
```

详见 [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)。

---

## 11. 测试与 CI

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- 当前 **116 条测试**（21 条历史集成测试默认跳过，设置 `RUN_INTEGRATION_TESTS=1` 可启用）：
  - `test_orders_integration.py`：并发、不超卖、幂等冲突、审计、竞态、团期校验（需 MySQL）；
  - `test_api_and_sessions.py`：会话隔离、API 输入校验、健康检查、指标、限流、API Key；
  - `test_rag_retrieval.py`：语料完整性、BM25、结构化过滤、RRF、评测集合法性；
  - `test_external_apis.py`：汇率 / 假期解析与错误处理（mock 网络）；
  - `test_observability.py`：trace/span、token、脱敏、轮转、指标、结构化日志；
  - `test_provider_factory.py`：mock / real / 未知数据源切换。
- CI：`.github/workflows/ci.yml` 在 Ubuntu + Python 3.11 上安装依赖、`compileall` 语法检查并运行全部单元测试（无 MySQL 时集成测试自动跳过）。

---

## 12. 项目结构

```
SmartVoyage/
├── app/
│   ├── api.py              # FastAPI：会话 / 对话 SSE / 记忆 / 健康检查 / 指标 / trace
│   ├── chat.py             # 主助手：意图识别、路由、Planning + ReAct、SSE
│   ├── settings.py         # 纯配置（环境变量）
│   ├── config.py           # 兼容层：re-export settings + infra.db
│   ├── session_manager.py  # 会话级 ChatService LRU 缓存
│   ├── session_store.py    # sessions 表 CRUD
│   ├── memory.py           # 按 session_id 隔离的短期记忆 / 偏好 / 历史
│   ├── security.py         # 限流、API Key 比较
│   ├── prompts.py          # Prompt 模板
│   └── static/index.html   # 浅色旅行顾问风格前端
├── agents/
│   ├── a2a_*.py            # 天气 / 票务 / 行程 A2A 子代理
│   ├── mcp_*.py            # 天气 / 票务 / 行程 MCP 工具服务
│   └── order_tools.py      # pay/cancel/refund/query/list_orders（两个 MCP 共用）
├── domain/
│   ├── providers/          # 数据源抽象：base / mock / real / factory
│   ├── orders/             # 订单状态机、超时 worker、序列化
│   └── rag/                # 61 条语料、检索层、评测指标
├── infra/
│   ├── observability/      # trace、token 回调、指标、脱敏、inspect_trace
│   ├── db.py               # MySQL 连接池 / Milvus 连接
│   ├── request_context.py  # session_id contextvars 与 A2A 恢复
│   ├── mcp_tools.py        # MCP → LangChain 多参数 StructuredTool（修复版）
│   └── external.py         # Frankfurter / Nager.Date 真实 API
├── scripts/
│   ├── run_all.py          # 本地一键启动
│   ├── evaluation/         # RAG 评测脚本与结果
│   └── sql/                # 建表、示例数据、迁移、向量与库存初始化
├── tests/                  # 116 条测试
├── docs/                   # ROADMAP / ORDERS / OBSERVABILITY / MIGRATION
├── .github/workflows/ci.yml
├── Dockerfile / docker-compose.yml / .dockerignore
├── requirements.txt / .env.example / LICENSE
└── README.md / CLAUDE.md
```

---

## 13. 已知边界与后续

- **票务 / 租车 / 保险是模拟数据**：`domain/providers/real.py` 目前是占位实现，`DATA_SOURCE=real` 会返回明确错误；
- **支付是模拟的**：`pay_order` 直接置为 PAID，没有真实支付网关与对账；
- **否定词难负例**：RAG 对「不想去 / 不去」类约束仍会召回干扰项，`avoid_rate` 为 0，需要查询改写或否定过滤；
- **单进程假设**：限流、`/metrics` 指标、`SessionManager` 缓存都是进程内实现；多实例部署需要 Redis / Prometheus 集中式方案；
- **Milvus 未初始化时**：RAG 自动降级 BM25，但结果质量下降，需运行 `scripts.sql.init_tour_group_rag`；
- **待完成**：部署到一台 Linux 服务器提供在线 Demo；接入地图 POI / 路线等更多真实 API；补充前端截图 / GIF。

---

## 14. 文档索引

- [docs/ROADMAP.md](docs/ROADMAP.md)：项目决策、面试讲法、路线图与迭代记录
- [docs/ORDERS.md](docs/ORDERS.md)：数据源抽象、订单状态机、并发与审计
- [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)：trace/span 字段、跨进程传播、指标与日志
- [docs/MIGRATION.md](docs/MIGRATION.md)：目录迁移与本地环境记录
- [CLAUDE.md](CLAUDE.md)：面向协作开发的快速命令与改代码注意事项
