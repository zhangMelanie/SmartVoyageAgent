# SmartVoyage 项目决策与路线图

> 更新时间：2026-12-22
> 关联文档：[README](../README.md) · [迁移记录](MIGRATION.md)

## 0. 一句话结论

**保留旅游业务，不为了"真实 API"整体换赛道。**
把模拟数据显式化、接口化，用真实可控的第三方 API 补足真实感，再把深度做在 RAG 评测、订单状态机、可观测性和部署测试上。

---

## 1. 现状盘点

| 模块 | 当前数据来源 | 真实度 | 面试可讲点 |
| --- | --- | --- | --- |
| 天气查询 | 和风天气 API | ✅ 真实 API | 第三方 API 鉴权、城市编码、日期范围处理 |
| 汇率 / 公共假期 | Frankfurter / Nager.Date | ✅ 真实 API（免 Key） | 外部 API 超时/错误处理、TTL 缓存、来源标注 |
| 火车 / 航班 / 演唱会 | MySQL 模拟数据 | ⚠️ 模拟 | 参数化查询、MCP 工具参数抽取 |
| 租车 / 保险 | MySQL 模拟数据 | ⚠️ 模拟 | 同上 |
| 旅游团推荐 | Milvus RAG + 61 条知识库 | ✅ 知识库检索 | Embedding、IVF_FLAT/COSINE、向量+BM25 混合、结构化过滤、rerank 与离线评测 |
| 预订动作 | MySQL 订单状态机 + 模拟支付 | ✅ 状态机/并发 | 库存乐观锁、幂等键、超时释放、状态流转 |
| 多轮记忆 | MySQL 按会话隔离 | ✅ 真实持久化 | 多会话、用户偏好、短期对话、任务上下文 |
| Agent 编排 | A2A + MCP | ✅ 真实链路 | 意图识别、路由、Planning + ReAct、SSE |
| 可观测性 | JSONL trace（本地） | ✅ 真实埋点 | trace_id、跨 A2A/MCP span、LLM token、链路还原 |

**结论：项目不是"全假"，而是"部分真实 + 部分模拟 + 一个可检索的知识库"。这个组合本身是合理的，关键是把边界讲清楚。**

---

## 2. 为什么保留旅游场景

1. **票务 API 本来就拿不到。** 12306、航司、携程、保险出单都需要企业资质和商务合同，个人开发者无法接入。这不是技术问题，面试官很清楚。
2. **旅游场景和现有架构高度匹配。** 天气、地图 POI、路线、航班状态、汇率都有开放 API，可以做出真实数据；票务/预订用模拟数据反而更符合真实工程约束。
3. **已经跑通，沉没成本低。** 换一个新业务，大概率还是会遇到"核心数据拿不到"的问题（电商订单、银行流水、招聘职位都一样）。
4. **差异化不靠"换了什么业务"，靠"做得多深"。** 一个能讲清楚取舍、有评测指标、有故障处理的项目，比换一个同样浅的新项目更有说服力。

---

## 3. 面试怎么讲

### 3.1 30 秒版本

> SmartVoyage 是一个基于 A2A + MCP 的多 Agent 旅游助手。天气和地图类查询走真实 API；票务、租车、保险因为个人开发者无法获得商务授权，我抽象了 Provider 接口，用模拟数据实现库存和订单流程，真实接入时只需替换 Adapter。旅游团推荐用 Milvus 做 RAG。我重点做了三件事：修复了 python-a2a 多参数 MCP 工具转换的 bug、用评测集量化了 RAG 检索效果、给下单流程加了库存乐观锁和幂等控制。

### 3.2 被问"数据是真的吗"

**不要回避，主动说明：**

> 天气是真实的和风天气 API；票务和租车的数据是我按真实表结构造的模拟数据，因为个人拿不到出票接口。预订动作目前是模拟的，我正在把它改成带库存锁、幂等键和状态机的订单流程，这样即使没有真实接口，也能体现并发和一致性的处理。

### 3.3 三个差异化亮点（按优先级）

1. **框架 Bug 修复**
   `python-a2a 0.5.4` 的 `to_langchain_tool()` 会把多参数 MCP 工具压成单参数 `input`，导致 `query_tour_group(query_text, city)` 调用失败。项目里用 `infra/mcp_tools.py` 读取 MCP JSON Schema、动态生成 Pydantic 模型并返回 `StructuredTool`，恢复了多参数调用。
   → 体现：能读框架源码、定位集成层问题，而不是只会调 API。

2. **RAG 评测**
   建 30～50 条"查询 → 期望旅游团"的评测集，报告 Recall@5、MRR、NDCG；对比 baseline / 混合检索 / rerank。
   → 体现：不满足于"能返回结果"，而是能证明效果。

3. **订单状态机**
   库存乐观锁、幂等键、超时未支付取消、退款状态流转。
   → 体现：真实业务里的并发与一致性意识。

### 3.4 不要说的话

- ❌ "所有接口都是真实的"——一问鉴权就露馅；
- ❌ 只讲架构图，讲不出自己改了什么、踩了什么坑；
- ❌ 把课程原版说成自己从零设计——面试官可能见过同一个项目；
- ❌ 用"数据是模拟的"作为不继续做的理由。

---

## 4. 下一步路线图

### P0：让它"可信"（预计 1～2 周）

#### 4.1 数据源抽象

- [x] 定义 `TicketProvider`、`RentalProvider`、`InsuranceProvider` 协议；
- [x] 保留 `MockProvider`，为未来 `RealProvider` 留空实现；
- [x] 用配置项（如 `DATA_SOURCE=mock`）切换，不改 Agent / MCP 层。

**验收：** 把 `DATA_SOURCE` 从 `mock` 切到 `real` 时，只有 Provider 工厂变化，MCP 工具和 A2A Agent 无需修改。

> 2026-12-22 完成：`domain/providers/base.py` 定义协议，`domain/providers/mock.py` 为 MySQL 实现，
> `domain/providers/real.py` 为占位并返回明确错误，`domain/providers/factory.py` 按 `DATA_SOURCE` 选择。
> `tests/test_provider_factory.py` 验证 mock / real / 未知数据源三种切换。

#### 4.2 增补真实 API

优先级从高到低：

- [x] Frankfurter：汇率换算（免 Key，欧洲央行参考汇率）；
- [x] Nager.Date：目的地公共假期（免 Key，覆盖 100+ 国家/地区）；
- [ ] 高德/百度地图：POI 搜索、地理编码、路线规划（需要个人 Key，后续可接）；
- [ ] AviationStack / AeroDataBox：航班状态（免费额度有限，注意限流）。

**验收：** 至少 2 个新的真实 API 能在网页里演示，并在 README 标注数据来源。

> 2026-12-22 完成：`infra/external.py` 封装 Frankfurter 与 Nager.Date，接入 `mcp_trip`：
> `query_exchange_rate`、`query_public_holidays`，带超时、错误处理和 5 分钟 TTL 缓存；
> TripAssistant 的 Prompt 与 AgentCard 已更新，回答中标注数据来源。

#### 4.3 文档诚实化

- [x] README 增加"数据来源与真实性"表；
- [x] 架构图标注每个模块的真实/模拟属性；
- [x] 写清楚为什么票务用模拟数据。

#### 4.4 一键复现

- [x] 新机器按 README 能在 30 分钟内跑通（不含申请 API key 的时间）；
- [x] 提供 `.env.example`（不要提交真实 key）；
- [x] Docker Compose 编排 MySQL + Milvus Standalone + 各 MCP/A2A/API 服务。

---

### P1：让它"有深度"（预计 2～3 周）

#### 4.5 RAG 评测

- [x] 构建 30～50 条评测集（query → 期望 tour_id）；
- [x] 计算 Recall@5、MRR、NDCG；
- [x] 对比：纯向量 vs 向量+BM25 混合 vs 加 rerank；
- [x] 记录失败案例（如"亲子游"误召回"峨眉山"）。

**验收：** README 中有一张指标对比表，能说清楚每次改动带来的提升/下降。

> 2026-12-22 扩容后评测（88 条查询 = dev 50 + test 38，61 条语料）：
>
> | 策略 | Recall@5 | MRR@10 | NDCG@5 | 平均耗时(ms) | avoid_rate↑ |
> | --- | --- | --- | --- | --- | --- |
> | vector | 0.9545 | 0.8606 | 0.8840 | 9.4 | 0.1429 |
> | bm25 | 0.9432 | 0.8883 | 0.9021 | 0.6 | 0.1429 |
> | hybrid | 0.9545 | 0.8678 | 0.8901 | 6.9 | 0.0000 |
> | hybrid_rerank（默认） | **0.9773** | **0.9337** | **0.9449** | 197.3 | 0.0000 |
>
> 分数据集：
>
> | 策略 | dev Recall@5 / MRR | test Recall@5 / MRR | test avoid_rate |
> | --- | --- | --- | --- |
> | vector | 0.9400 / 0.7847 | 0.9737 / 0.9605 | 0.1429 |
> | bm25 | 0.9200 / 0.8333 | 0.9737 / 0.9605 | 0.1429 |
> | hybrid | 0.9400 / 0.8033 | 0.9737 / 0.9526 | 0.0000 |
> | hybrid_rerank | 0.9600 / 0.9033 | 1.0000 / 0.9737 | 0.0000 |
>
> 结论：
> 1. 语料从 21 条扩到 61 条，并加入独立改写的 test 集、预算/天数过滤和 7 条难负例后，
>    指标不再饱和，更接近真实检索效果；
> 2. rerank 在 Recall@5、MRR、NDCG 上全面领先，因此线上默认切到 `hybrid_rerank`
>    （失败时自动降级 hybrid/BM25），代价是约 200ms；
> 3. 结构化过滤（city / max_price / min_days / max_days）在向量、BM25、混合、rerank 全链路生效；
> 4. 已知短板：带否定词（"不想去/不去"）的 7 条难负例，所有策略都未能避免检索到干扰项，
>    需要查询理解/否定词过滤或 LLM query rewrite，暂列后续工作。
> 失败案例与完整明细见 `scripts/evaluation/results/`。

#### 4.6 订单状态机

- [x] 库存扣减：`UPDATE ... WHERE remaining_seats >= n`；
- [x] 订单状态：`CREATED → PAID → CANCELLED / REFUNDED`；
- [x] 幂等键：同一请求重复提交不重复扣库存；
- [x] 超时未支付自动取消；
- [x] 并发下单测试，验证不超卖；
- [x] 幂等键参数冲突检测（IDEMPOTENCY_CONFLICT），避免跨用户/跨参数返回旧订单；
- [x] `order_events` 审计表（CREATE / PAY / CANCEL / REFUND / EXPIRE 与订单变更同事务）；
- [x] 旅游团出发日期校验（必须匹配团期）；
- [x] 支付 / 取消 / 超时扫描并发竞态测试（只发生一次终态流转、库存只释放一次）；
- [x] `list_orders` MCP 工具，按当前会话查询订单。

**验收：** 给出状态流转图 + 并发测试结果（如 100 并发下单，库存 10，最终成功 10 单）。

> 2026-12-22 完成：`domain/orders/` 实现状态机、幂等、超时 worker、审计与竞态保护；
> `scripts/sql/add_orders_and_inventory.sql` 新增 `orders`、`tour_group_inventory`、`order_events`；
> `tests/test_orders_integration.py` 实测 100 线程并发、库存 10 → 成功 10、超卖 0、余量 0；
> 新增幂等冲突、并发双参数、pay/cancel/expire 竞态、审计事件、团期校验等用例。
> 状态图与边界见 [ORDERS.md](ORDERS.md)。

#### 4.7 可观测性

- [x] 每次对话生成 `trace_id`；
- [x] 每个 Agent / MCP 工具 / LLM 调用记录耗时、token、成功失败；
- [x] 应用日志 JSON Lines（含 trace_id / session_id），文件轮转；
- [x] trace 日志轮转 + PII 脱敏（手机号/邮箱/身份证/密钥）；
- [x] `/api/health` 健康检查、`/metrics` Prometheus 指标、`/api/traces/{id}` trace 查询；
- [x] 前端消息展示耗时 + trace 短 ID + "查看调用链"抽屉；
- [x] 能还原一条完整调用链。

**验收：** 给出一条请求的链路耗时分解，能定位最慢的环节。

> 2026-12-22 完成：`infra/observability/` 实现 trace/span、LangChain token 回调、FastAPI 中间件、
> 进程内 Prometheus 指标、旋转日志文件与脱敏；A2A 用 `Task.metadata`、MCP 用 HTTP Header 传递 trace/parent；
> `python -m infra.observability.inspect_trace <trace_id>` 或前端"查看调用链"还原调用树。
>
> 实测「查询火车票」全链路 11.9s：LLM 9.65s（81%）、A2A 2.08s、MCP 7.43ms、MySQL 0.87ms；
> 实测「1000 人民币等于多少日元」：全链路 9.6s，外部汇率工具命中缓存后 0.64ms。
> 详见 [OBSERVABILITY.md](OBSERVABILITY.md)。

#### 4.8 多会话隔离与 API 安全

- [x] `sessions` 表 + `short_term_messages / user_profiles / query_history` 按 `session_id` 隔离；
- [x] `SessionManager` 按会话缓存 `ChatService`，同会话请求串行执行，淘汰最久未用会话；
- [x] 会话 API：创建 / 列表 / 详情（含历史消息与记忆）/ 重命名 / 删除；
- [x] 前端 localStorage 保存会话 ID、刷新恢复历史、侧边栏切换/删除会话、"新对话"按钮；
- [x] `X-Session-ID` 通过 A2A `Task.metadata` 与 MCP Header 传播，订单默认归属当前会话；
- [x] 可选 `SMARTVOYAGE_API_KEY`、内存滑动窗口限流、消息长度限制、CORS 配置、统一 422 错误；
- [x] LLM / A2A 客户端进程级共享，避免每个会话重复初始化（A2AClient 构造探测会超时）。

---

### P2：让它"可展示"（按剩余时间）

- [x] Docker Compose 编排 MySQL + Milvus Standalone + 各服务（`docker-compose.yml`）；
- [x] CI（GitHub Actions：依赖安装 + 语法检查 + 单元测试）；
- [x] 补充测试：116 条测试，覆盖会话隔离、API 输入校验、订单竞态/审计、外部 API、可观测性；
- [x] 前端展示耗时、trace ID、调用链抽屉、健康状态、会话历史；
- [ ] 部署到一台 Linux 服务器，提供在线 Demo。

---

## 5. 如果以后仍然想换赛道

选择标准：**有开放 API + 数据量足够 + 需要多步推理 + 结果可验证**。

| 方向 | 真实数据源 | 优势 | 风险 |
| --- | --- | --- | --- |
| 文献综述 Agent | arXiv、Semantic Scholar、PubMed | 数据全开放、天然 RAG + 引用、易评测 | 容易做成摘要拼接 |
| 代码库/研发助手 | GitHub API、本地仓库、测试执行 | 真实代码 RAG、工具调用可验证 | 工程量大 |
| 本地生活/路线规划 | 高德 POI + 路线 | 真实 API、演示效果好 | 预订仍是模拟 |

> 工作区里已有 `litreview-agent`，如果要做第二个项目，优先考虑它，而不是推翻 SmartVoyage。

---

## 6. 迭代记录模板

每次迭代在下面追加一行，方便面试时讲"演进过程"：

| 日期 | 目标 | 改动 | 指标/结果 | 下一步 |
| --- | --- | --- | --- | --- |
| 2026-12-22 | 项目跑通 | 本地 Milvus Lite + MySQL + 全部服务 | 8 个服务、6 类查询验证通过 | 数据源抽象 |
| 2026-12-22 | RAG 评测 | 抽出 `domain/rag/` 检索层；50 条评测集；向量+BM25 RRF；可选 gte-rerank | hybrid Recall@5 1.0 / MRR 0.909；rerank MRR 0.957，+200ms | 数据源抽象 |
| 2026-12-22 | 数据源抽象 | `domain/providers/` 协议 + mock/real + `DATA_SOURCE` 工厂 | mock/real 切换只改工厂，MCP/Agent 不变 | 订单状态机 |
| 2026-12-22 | 订单状态机 | 乐观锁扣库存、幂等键、超时 worker、支付/取消/退款工具 | 100 并发库存 10 → 成功 10、超卖 0 | 可观测性 |
| 2026-12-22 | 可观测性 | trace_id 跨 API/A2A/MCP；LLM token 回调；JSONL + inspect CLI | 完整链路 11.9s：LLM 81%、A2A 17%、MCP 7ms、MySQL 1ms | Docker/CI |
| 2026-12-22 | RAG 扩容 | 语料 21→61 条；评测集 88 条（dev 50 + test 38）；结构化过滤；难负例 avoid_rate | rerank Recall@5 0.9773 / MRR 0.9337 / NDCG 0.9449，default 切换 hybrid_rerank；7 条否定词难负例仍未解决 | 查询改写/否定词过滤 |
| 2026-12-22 | 多会话与安全 | sessions 表 + 会话 API + SessionManager；X-Session-ID 跨 A2A/MCP；限流/API Key/输入校验 | 双会话记忆互不干扰；刷新恢复历史；订单默认归属会话 | 公网部署与鉴权增强 |
| 2026-12-22 | 订单加固 | 幂等冲突检测、order_events 审计、团期校验、pay/cancel/expire 竞态测试、list_orders | 并发双参数只有一种成功；竞态只关闭一次、库存只释放一次 | — |
| 2026-12-22 | 真实 API / 可观测 / 工程化 | Frankfurter + Nager.Date 工具；trace 轮转+脱敏+Prometheus+健康检查+前端调用链；Docker Compose + GitHub Actions | 汇率/假期接入 TripAssistant；116 tests；实机聊天全链路 trace 15 spans | 在线 Demo |
|  |  |  |  |  |

---

## 7. 常用命令

```bat
cd SmartVoyage

REM 启动 Milvus（单独）
scripts\start_milvus.bat

REM 一键启动全部服务
.venv\Scripts\python.exe -m scripts.run_all

REM 重新初始化旅游团向量（会删除并重建集合，语料 61 条）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag

REM 已有库升级：会话隔离 / 订单审计
.venv\Scripts\python.exe -m scripts.sql.migrate_sessions
.venv\Scripts\python.exe -m scripts.sql.migrate_order_events

REM 网页
http://127.0.0.1:8080

REM Docker Compose
docker compose up -d --build
docker compose --profile init run --rm rag-init
```

---

## 8. 判断优先级的原则

时间有限时，按这个顺序做：

1. **能被验证的** > 看起来炫的；
2. **能量化的** > 只能描述的；
3. **自己动手解决的** > 框架自带的；
4. **能讲清楚取舍的** > 功能多的。

如果只能做一件事：**把 RAG 评测做出来**。它成本最低、量化最直接、面试最容易展开。