# SmartVoyage 智慧旅游 Agent

基于 **A2A（Agent-to-Agent）+ MCP（Model Context Protocol）+ RAG** 的多智能体旅游助手。
用户用自然语言提问，主助手完成意图识别、路由与任务规划，再调用天气、票务、行程三个子 Agent，
子 Agent 通过 MCP 工具访问 MySQL 业务数据与 Milvus 向量库，最终汇总成一段连贯的回复。

## 0. 项目现状与下一步

- **当前状态**：已在 Windows 本地跑通，Milvus Lite + MySQL + 3 个 MCP + 3 个 A2A + FastAPI 全部验证。
- **数据真实性**：
  - 天气：真实和风天气 API；
  - 票务 / 租车 / 保险：MySQL 模拟数据（个人开发者拿不到真实出票接口）；
  - 旅游团：Milvus RAG，基于 21 条旅游团知识库。
- **已修复**：`python-a2a` 多参数 MCP 工具转换 bug（见第 12 节）。
- **RAG 评测**：50 条查询，向量 + BM25 混合检索 Recall@5 = 1.0，详见第 9 节。
- **数据源抽象**：`TicketProvider` / `RentalProvider` / `InsuranceProvider`（`TripProvider` 聚合），
  `DATA_SOURCE=mock|real` 切换，Agent 层不改代码。
- **订单状态机**：`CREATED → PAID → REFUNDED / CANCELLED`，库存乐观锁 + 幂等键 + 超时释放；
  100 并发、库存 10，最终成功 10 单，详见第 10 节和 [docs/ORDERS.md](docs/ORDERS.md)。
- **可观测性**：每次对话一个 `trace_id`，跨 API / A2A / MCP 还原调用树，记录耗时与 token；
  详见第 11 节和 [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)。
- **决策与路线图**：[docs/ROADMAP.md](docs/ROADMAP.md)（为什么不换业务、面试怎么讲、P0/P1/P2 计划）。
- **迁移记录**：[docs/MIGRATION.md](docs/MIGRATION.md)。

## 1. 功能概览

| 能力 | 数据来源 | 说明 |
| --- | --- | --- |
| 天气查询 | 和风天气 API / MySQL | 支持单日、日期范围查询 |
| 火车票 / 机票 / 演唱会票 | MySQL（Provider 抽象） | 查询、下单、支付、取消、退款 |
| 租车 / 保险 | MySQL（Provider 抽象） | 查询、下单、支付、取消、退款 |
| 预订 / 订单 | MySQL 订单状态机 | 库存乐观锁、幂等键、超时未支付自动取消 |
| 旅游团推荐 | **Milvus 向量 + BM25 混合检索（RAG）** | 用自然语言描述需求，语义 + 关键词融合匹配；可选 gte-rerank 精排 |
| 多轮记忆 | MySQL | 用户偏好、短期对话、任务上下文持久化 |
| 流式输出 | SSE | 前端逐字展示回复 |
| 链路追踪 | 本地 JSONL trace | `trace_id` 跨 API/A2A/MCP，记录耗时、token、错误 |

## 2. 系统架构

```
                         ┌──────────────────────────┐
                         │  浏览器 (app/static)     │
                         └────────────┬─────────────┘
                                      │ HTTP / SSE
                         ┌────────────▼─────────────┐
                         │  FastAPI  app/api.py      │ :8080
                         │  ChatService              │
                         │  意图识别 → 路由 → 规划 → 汇总 │
                         └──────┬──────┬──────┬──────┘
                                │ A2A 协议
                 ┌──────────────┼──────┼──────────────┐
                 ▼              ▼      ▼              ▼
          WeatherAgent     TicketAgent          TripAgent
             :5005            :5006                :5007
                 │              │                    │
                 │ MCP 工具     │ MCP 工具           │ MCP 工具
                 ▼              ▼                    ▼
          mcp_weather      mcp_ticket           mcp_trip
             :8002            :8001                :8003
                 │              │                    ├── MySQL（租车/保险）
                 ▼              ▼                    └── Milvus（旅游团 RAG）
            和风天气 API      MySQL
```

> 票务 / 行程 MCP 通过 `domain/providers/` 访问数据：默认 `DATA_SOURCE=mock` 走 MySQL，
> 切换 `DATA_SOURCE=real` 时只替换 Provider，MCP 工具和 A2A Agent 不变。

## 3. 技术栈

- **大模型**：Qwen（OpenAI 兼容接口，`langchain-openai`）
- **多智能体**：`python-a2a`（A2A 协议）
- **工具协议**：MCP（`python-a2a` FastMCP）
- **向量数据库**：Milvus（本地开发使用 **Milvus Lite**，纯 Python、无需 Docker）
- **关系数据库**：MySQL 8
- **Web**：FastAPI + Uvicorn + 原生 HTML/JS（SSE 流式）
- **嵌入模型**：DashScope `text-embedding-v3`（1024 维）
- **可观测性**：自研 trace/span + JSON Lines（字段可平移到 OpenTelemetry）

## 4. 环境要求

| 组件 | 版本 / 说明 |
| --- | --- |
| Python | 3.11（项目虚拟环境在 `.venv/`） |
| MySQL | 8.x，数据库 `travel_rag` |
| Milvus | Milvus Lite 3.2.2（已随项目依赖安装） |
| 环境变量 | 项目根目录 `.env`（参考 `.env.example`） |

> 复制 `.env.example` 为 `.env`，填写 `DASHSCOPE_API_KEY`、`QWEATHER_API_KEY`、
> `MYSQL_PASSWORD` 等真实值；`.env` 已被 `.gitignore` 忽略，不会上传。

## 5. 快速启动

### 5.1 安装依赖

```bat
cd SmartVoyage
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

REM 配置本地密钥（只填一次，.env 不会提交）
copy .env.example .env
```

### 5.2 准备 MySQL

数据库 `travel_rag` 需包含以下表：

```
train_tickets  flight_tickets  concert_tickets  car_rentals
insurances     weather_data    user_profiles    short_term_messages  query_history
orders         tour_group_inventory
```

建表与示例数据脚本在 `scripts/sql/` 目录：

```bat
mysql -uroot -p < scripts\sql\create_all_tables.sql
mysql -uroot -p < scripts\sql\insert_Jan01_data.sql

REM 已有数据库升级（非破坏性）：新增 orders / tour_group_inventory
.venv\Scripts\python.exe -m scripts.sql.migrate_orders

REM 把 21 条旅游团库存写入 MySQL（订单事务扣减用）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory
```

> `create_all_tables.sql` 会 **DROP DATABASE** 后重建，已存在数据时请勿重复执行；
> 已有库只需运行 `scripts/sql/migrate_orders.py`，不会改动业务表。

### 5.3 初始化向量库（首次运行一次）

先启动 Milvus Lite：

```bat
scripts\start_milvus.bat
```

另开一个终端，生成旅游团向量（21 条）并写入 `tour_groups` 集合：

```bat
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag
```

脚本会创建 Collection、`IVF_FLAT + COSINE` 索引，并执行 5 条语义搜索自检。

### 5.4 一键启动全部服务

```bat
.venv\Scripts\python.exe -m scripts.run_all
```

`scripts/run_all.py` 会按依赖顺序启动 Milvus、3 个 MCP 服务、3 个 A2A Agent 和 FastAPI；
已在运行的服务会自动跳过，日志写入 `logs/<服务名>.log`。

打开网页：<http://127.0.0.1:8080>

### 5.5 服务端口

| 服务 | 端口 |
| --- | --- |
| Milvus Lite（gRPC） | 19530 |
| MCP：票务 / 天气 / 行程 | 8001 / 8002 / 8003 |
| A2A：天气 / 票务 / 行程 | 5005 / 5006 / 5007 |
| FastAPI（网页 + API） | 8080 |

## 6. Milvus 配置说明

`app/config.py` 中的相关配置：

```python
self.milvus_host = "localhost"
self.milvus_port = 19530
self.milvus_uri = f"http://{self.milvus_host}:{self.milvus_port}"
self.milvus_data_dir = os.path.join(project_root, "data", "milvus")
self.tour_group_collection = "tour_groups"

self.embedding_url = "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
self.embedding_model = "text-embedding-v3"
self.embedding_dim = 1024
```

为什么用 Milvus Lite：

- Windows 上没有 Docker/WSL 也能跑，`pip install milvus-lite` 即可；
- 暴露标准 Milvus gRPC 端口 **19530**，`pymilvus` 的 `connections / Collection / search` 用法与 Standalone 完全一致；
- 数据持久化在 `data/milvus/`，重启不丢；
- 后续切换 Docker 版 Milvus Standalone 时，只需改启动方式，`app/config.py` 和业务代码不用动。

手动启动 Milvus Lite：

```bat
.venv\Scripts\python.exe -m milvus_lite server --data-dir data\milvus --host 127.0.0.1 --port 19530
```

## 7. 目录结构

```
SmartVoyage/
├── app/                       # 主应用
│   ├── api.py                 # FastAPI 入口（网页 + /api/chat + SSE）
│   ├── chat.py                # 主助手：意图识别、路由、规划、ReAct、汇总
│   ├── config.py              # 全局配置（.env）+ MySQL/Milvus 连接
│   ├── logging.py             # 日志配置
│   ├── memory.py              # 短期记忆、用户偏好、任务上下文
│   ├── prompts.py             # Prompt 模板
│   └── static/index.html      # 前端页面
├── agents/                    # A2A / MCP 服务
│   ├── a2a_weather.py         # A2A：天气
│   ├── a2a_ticket.py          # A2A：票务
│   ├── a2a_trip.py            # A2A：行程
│   ├── mcp_weather.py         # MCP：天气
│   ├── mcp_ticket.py          # MCP：票务
│   ├── mcp_trip.py            # MCP：行程
│   └── order_tools.py         # MCP：支付/取消/退款/查询订单
├── domain/                    # 领域能力
│   ├── providers/             # 数据源抽象（mock / real）
│   ├── orders/                # 订单状态机、幂等、超时 worker
│   └── rag/                   # 语料、检索、评测指标
├── infra/                     # 横切基础设施
│   ├── observability/         # trace/span、LLM token、JSONL、inspect CLI
│   ├── format.py              # 日期/Decimal 序列化
│   └── mcp_tools.py           # MCP → LangChain 多参数工具转换（修复版）
├── scripts/                   # 启动、初始化、评测
│   ├── run_all.py             # 一键启动全部本地服务
│   ├── start_milvus.bat       # 单独启动 Milvus Lite
│   ├── spider_weather.py      # 天气定时爬虫
│   ├── evaluation/            # RAG 离线评测集、脚本与结果
│   └── sql/                   # 建表、示例数据、RAG 初始化、订单迁移
├── tests/                     # 单元/集成测试
├── docs/                      # 决策记录、路线图、订单/可观测性说明
├── data/milvus/               # Milvus Lite 数据目录
├── logs/                      # 日志
├── .env.example               # 环境变量模板（复制为 .env，.env 不提交）
├── requirements.txt
├── CLAUDE.md
└── README.md
```

## 8. 已验证的示例问题

```
北京明天天气怎么样
帮我查一下2027年1月1日北京到成都的高铁二等座
2027年1月1日在成都租一辆SUV，成都取车成都还车
有哪些综合型旅行保险
2027年1月1日出发，2大1小，5天，人均3000元，推荐北京的亲子旅游团
```

最后一条会走完整链路：
`ChatService → TripAssistant(:5007) → MCP(:8003) → Embedding + BM25 → 混合检索 → 回复`。

## 9. RAG 检索与评测

### 9.1 检索策略

`domain/rag/retrieval.py` 提供四种策略，通过 `app/config.py` 的 `tour_retrieval_mode` 切换，无需改 Agent / MCP：

| 模式 | 说明 |
| --- | --- |
| `vector` | Milvus 向量检索（`text-embedding-v3` + IVF_FLAT/COSINE） |
| `bm25` | 本地纯 Python BM25，中文按单字 + 二元组切分 |
| `hybrid`（默认） | 向量 + BM25，用 RRF 融合两路排名 |
| `hybrid_rerank` | 混合召回 Top20 后，调用 DashScope `gte-rerank-v2` 精排 |

`hybrid` 在向量库不可用时自动降级为 BM25，避免单个依赖抖动导致整个工具失败。

### 9.2 评测方法

评测集在 `scripts/evaluation/rag_eval.py`，共 **50 条**查询：

- 42 条按 21 个旅游团各 2 条构造，一条偏关键词、一条偏口语描述；
- 8 条带城市过滤，其中包含「预算 / 天数」等结构化约束；
- 指标：Recall@5、MRR@10、NDCG@5（二值相关性）；
- 向量查询结果缓存在 `scripts/evaluation/.cache/`，重复评测不重复调用 Embedding API。

```bat
REM 前置：Milvus Lite 已启动，DASHSCOPE_API_KEY 已设置
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval

REM 只对比其中两种
.venv\Scripts\python.exe -m scripts.evaluation.rag_eval --modes vector,hybrid
```

### 9.3 指标对比（2026-12-22）

| 策略 | Recall@5 | MRR@10 | NDCG@5 | 平均耗时(ms) |
| --- | --- | --- | --- | --- |
| vector | 1.0000 | 0.8890 | 0.9168 | 10.6 |
| bm25 | 0.9600 | 0.8683 | 0.8917 | 0.1 |
| **hybrid（默认）** | **1.0000** | **0.9090** | **0.9321** | **5.0** |
| hybrid + rerank | 0.9800 | 0.9567 | 0.9626 | 220.0 |

> 耗时只统计检索阶段，不含查询 Embedding；rerank 耗时包含一次在线 API 调用。
> 语料只有 21 条，绝对指标偏高，重点看策略之间的相对变化。

### 9.4 结论与失败案例

- **默认选 `hybrid`**：Recall@5 保持 1.0，MRR / NDCG 均优于纯向量，且不需要额外付费调用。
- **rerank 按需开启**：MRR 从 0.9090 提到 0.9567，但多约 200ms，且「想带孩子玩过山车，最好不用排队」这条从 Top5 掉出（`BJ002`）。如果业务更看重首条结果准确率，可切到 `hybrid_rerank`。
- **BM25 的短板**：纯关键词无法理解「过山车 / 不用排队」对应环球影城的「快速通行证」，也理解不了「城堡和烟花」对应迪士尼；这正是引入向量和 rerank 的原因。
- 评测明细写入 `scripts/evaluation/results/rag_eval_*.json`，包含每条查询的 Top5 和未命中列表，可直接用于后续调参。

## 10. 数据源抽象与订单状态机

> 完整设计与边界见 [docs/ORDERS.md](docs/ORDERS.md)。

### 10.1 Provider 抽象

```
Agent / MCP 工具 → domain.providers.factory
                      ├── DATA_SOURCE=mock → MySQL 模拟数据
                      └── DATA_SOURCE=real → domain/providers/real.py（第三方 API 占位）
```

- `domain/providers/base.py` 定义 `TicketProvider` / `RentalProvider` / `InsuranceProvider` 协议
  （租车与保险由 `TripProvider` 聚合实现）；
- MCP 层不再直接写 SQL，只调用 `query_*` / `find_*` / `reserve` / `release`；
- 切换数据源只改 `DATA_SOURCE`，Agent 和 MCP 工具签名不变；
- `DATA_SOURCE=real` 会返回明确的“尚未接入”错误，不伪造成功结果。

### 10.2 状态流转

```
CREATED ──pay_order──▶ PAID ──refund_order──▶ REFUNDED

CREATED ──cancel_order / 超时 worker──▶ CANCELLED
```

`CANCELLED` 与 `REFUNDED` 都是终态，不能再流转。

| 当前状态 | 操作 | 目标状态 | 库存 |
| --- | --- | --- | --- |
| CREATED | `pay_order` | PAID | 保持锁定 |
| CREATED | `cancel_order` / 超时 | CANCELLED | 释放 |
| PAID | `refund_order` | REFUNDED | 释放 |
| PAID | `cancel_order` | 拒绝（INVALID_STATE） | 不变 |

### 10.3 关键实现

- **库存乐观锁**：`UPDATE ... SET remaining = remaining - n WHERE id = ? AND remaining >= n`，
  `rowcount != 1` 即回滚整个事务；
- **幂等键**：`orders.idempotency_key` 唯一索引，同一键重复提交返回已有订单，不重复扣库存；
- **超时取消**：创建订单写入 `expires_at`（默认 15 分钟），MCP 守护线程每 30 秒扫描并释放库存；
- **订单号与状态**：下单返回 `CREATED`，需再调用 `pay_order`；不会在未支付时声称已支付；
- **旅游团库存**：RAG 仍走 Milvus，报名库存放 `tour_group_inventory`（MySQL），查询结果用实时余位覆盖展示值。

### 10.4 迁移与验证

```bat
REM 已有数据库升级（不丢数据）
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory

REM 并发/幂等/超时集成测试
.venv\Scripts\python.exe -m unittest tests.test_orders_integration -v
.venv\Scripts\python.exe -m unittest tests.test_provider_factory -v
```

**并发结果**：100 个线程同时下单，测试车次库存 10，最终成功 10 单、
`OUT_OF_STOCK` 90 单、库存 0、订单表 10 条；无超卖。

## 11. 可观测性

> 完整设计、字段说明和边界见 [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md)。

### 11.1 一次请求如何串起来

```
浏览器 / API 调用
  │  X-Trace-ID（可选）
  ▼
FastAPI 中间件 → ChatService.chat(trace_id) → chat.request
  │  A2A Task.metadata = {trace_id, parent_span_id}
  ▼
A2A Server → a2a.TicketAssistant
  │  MCP Header: X-Trace-ID / X-Parent-Span-ID
  ▼
MCP Server → query_train → provider.query / rag.* / llm.chat
```

- API 响应头和响应体都返回 `trace_id`；
- A2A 通过 `Task.metadata` 传递，不污染对话正文；
- MCP 通过 HTTP Header 传递，不改工具参数 schema；
- 每个 span 一行 JSON 写入 `logs/traces.jsonl`，包含 `trace_id / span_id / parent_span_id / duration_ms / status / attributes`；
- LLM span 额外记录 `prompt_tokens / completion_tokens / total_tokens`。

### 11.2 查看调用链

```bat
REM 列出最近 10 条 trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace

REM 还原指定 trace
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>
```

### 11.3 示例

```text
└─ chat.request [chat] 11899.74ms
   ├─ chat.intent [chat] 1638.22ms
   │  └─ llm.chat [chat.llm] 1623.93ms  prompt=1479 completion=73
   ├─ a2a.client.TicketAssistant [chat] 6761.18ms
   │  └─ a2a.TicketAssistant [a2a-ticket] 4679.45ms
   │     ├─ llm.chat [a2a-ticket.llm] 1580.71ms  prompt=3019 completion=110
   │     ├─ mcp.client.query_train [mcp-client] 7.43ms
   │     │  └─ query_train [mcp-ticket] 1.62ms
   │     │     └─ provider.query [provider] 0.87ms
   │     └─ llm.chat [a2a-ticket.llm] 3083.34ms  prompt=3763 completion=311
   └─ llm.chat [chat.llm] 3359.02ms  prompt=549 completion=319
```

| 环节 | 耗时 | 占比 |
| --- | --- | --- |
| LLM（4 次） | 约 9.65s | 81% |
| A2A 传输/调度 | 约 2.08s | 17% |
| MCP 工具 | 7.43ms | <0.1% |
| MySQL | 0.87ms | <0.1% |

结论：瓶颈在 LLM，不在 MCP / MySQL。优化顺序应是缩短 Prompt、缓存意图识别、
简单查询跳过规划/汇总，而不是继续优化 SQL。

### 11.4 测试

```bat
.venv\Scripts\python.exe -m unittest tests.test_observability -v
```

## 12. 工程问题记录

**问题**：`python-a2a==0.5.4` 自带的 `to_langchain_tool()` 使用旧版 LangChain `Tool`，
会把所有 MCP 工具都暴露成单参数 `input`。像
`query_tour_group(query_text, city)` 这样的多参数工具，Agent 调用时参数名丢失，
MCP 服务端报 `unexpected keyword argument 'input'`，旅游团/票务查询全部失败。

**修复**：新增 `infra/mcp_tools.py`，从 MCP 服务的 `GET /tools` 读取 JSON Schema，
用 `pydantic.create_model` 动态生成参数模型，返回 `StructuredTool`；
`_run` 把 kwargs 原样 POST 到 `/tools/{name}`。三个 A2A Server 改为使用该实现。

**效果**：LLM 能看到正确的参数名、类型和必填项，多参数工具调用恢复正常。

## 13. 后续可演进方向

> 详细的优先级、任务拆解和验收标准见 [docs/ROADMAP.md](docs/ROADMAP.md)。

- 用 Docker Compose 编排 Milvus Standalone + MySQL + 各 Agent，补 CI；
- 可观测性：接入 OpenTelemetry Collector、按比例采样、`traces.jsonl` 自动轮转
  （本地 trace_id / JSONL / 链路还原已实现）；
- 真实支付网关与第三方占座接口的补偿事务（当前支付为模拟）；
- 记忆模块增加摘要压缩与长期偏好抽取；
- 前端增加订单状态、Agent 调用过程可视化与历史会话管理；
- 扩充端到端测试（当前已覆盖 RAG 检索纯函数、Provider 切换、订单并发/幂等/超时）。

## 14. 常见问题

**Q：`DASHSCOPE_API_KEY` 未设置，LLM/Embedding 报 401**
在项目根目录 `.env` 中填写，或设置系统环境变量后重启终端。

**Q：Milvus 端口 19530 被占用**
先关闭已运行的 Milvus Lite / Docker Milvus，或修改 `app/config.py` 的 `milvus_port` 后同步修改启动命令。

**Q：`data/milvus` 被进程锁定**
Milvus Lite 同一数据目录只允许一个服务进程。确认没有重复启动，必要时结束残留的 `milvus_lite` 进程。

**Q：查不到票务数据**
示例数据日期集中在 **2027-01-01**，请用该日期附近查询；换其他日期会返回 `no_data`，属于正常现象。

**Q：下单报 `orders 表不存在` 或 `tour_group_inventory 不存在`**
已有数据库需要先执行非破坏性升级：

```bat
.venv\Scripts\python.exe -m scripts.sql.migrate_orders
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_inventory
```

**Q：订单一直停在 CREATED**
支付是模拟的，需要显式调用 `pay_order`；未支付订单默认 15 分钟后由 worker 自动取消。
若只单独启动 MCP，worker 会随对应 MCP 进程启动。

**Q：怎么查看某次请求的调用链？**
`/api/chat` 的响应头 `X-Trace-ID` 和响应体 `trace_id` 就是本次 trace。执行：

```bat
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>
```

可以还原 API → ChatService → A2A → MCP → Provider/LLM 的完整耗时树。

**Q：想从 Milvus Lite 切换到 Docker Standalone**
保持 `app/config.py` 中 host/port 不变，停掉 Lite，按 Milvus 官方文档启动 Standalone（默认 19530），
再重新执行一次 `python -m scripts.sql.init_tour_group_rag` 即可，业务代码无需修改。