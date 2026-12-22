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
| 火车 / 航班 / 演唱会 | MySQL 模拟数据 | ⚠️ 模拟 | 参数化查询、MCP 工具参数抽取 |
| 租车 / 保险 | MySQL 模拟数据 | ⚠️ 模拟 | 同上 |
| 旅游团推荐 | Milvus RAG + 21 条知识库 | ✅ 知识库检索 | Embedding、IVF_FLAT/COSINE、向量+BM25 混合、rerank 与离线评测 |
| 预订动作 | MySQL 订单状态机 + 模拟支付 | ✅ 状态机/并发 | 库存乐观锁、幂等键、超时释放、状态流转 |
| 多轮记忆 | MySQL 持久化 | ✅ 真实持久化 | 用户偏好、短期对话、任务上下文 |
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

- [ ] 高德/百度地图：POI 搜索、地理编码、路线规划；
- [ ] AviationStack / AeroDataBox：航班状态（免费额度有限，注意限流）；
- [ ] Frankfurter / exchangerate.host：汇率换算（免 key）；
- [ ] REST Countries：国家/签证基础信息。

**验收：** 至少 2 个新的真实 API 能在网页里演示，并在 README 标注数据来源。

#### 4.3 文档诚实化

- [ ] README 增加"数据来源与真实性"表；
- [ ] 架构图标注每个模块的真实/模拟属性；
- [ ] 写清楚为什么票务用模拟数据。

#### 4.4 一键复现

- [ ] 新机器按 README 能在 30 分钟内跑通（不含申请 API key 的时间）；
- [ ] 提供 `.env.example`（不要提交真实 key）。

---

### P1：让它"有深度"（预计 2～3 周）

#### 4.5 RAG 评测

- [x] 构建 30～50 条评测集（query → 期望 tour_id）；
- [x] 计算 Recall@5、MRR、NDCG；
- [x] 对比：纯向量 vs 向量+BM25 混合 vs 加 rerank；
- [x] 记录失败案例（如"亲子游"误召回"峨眉山"）。

**验收：** README 中有一张指标对比表，能说清楚每次改动带来的提升/下降。

> 2026-12-22 基线（50 条查询，21 条语料）：
>
> | 策略 | Recall@5 | MRR@10 | NDCG@5 |
> | --- | --- | --- | --- |
> | vector | 1.0000 | 0.8890 | 0.9168 |
> | bm25 | 0.9600 | 0.8683 | 0.8917 |
> | hybrid（默认） | 1.0000 | 0.9090 | 0.9321 |
> | hybrid_rerank | 0.9800 | 0.9567 | 0.9626 |
>
> 结论：混合检索在召回不降的前提下提升排序；rerank 进一步提升 MRR，但增加约 200ms，
> 且有一条查询跌出 Top5，因此线上默认 `hybrid`，保留 `hybrid_rerank` 开关。
> 失败案例与完整明细见 `scripts/evaluation/results/`。

#### 4.6 订单状态机

- [x] 库存扣减：`UPDATE ... WHERE remaining_seats >= n`；
- [x] 订单状态：`CREATED → PAID → CANCELLED / REFUNDED`；
- [x] 幂等键：同一请求重复提交不重复扣库存；
- [x] 超时未支付自动取消；
- [x] 并发下单测试，验证不超卖。

**验收：** 给出状态流转图 + 并发测试结果（如 100 并发下单，库存 10，最终成功 10 单）。

> 2026-12-22 完成：`domain/orders/` 实现状态机、幂等、超时 worker；
> `scripts/sql/add_orders_and_inventory.sql` 新增 `orders` 与 `tour_group_inventory`；
> `tests/test_orders_integration.py` 实测 100 线程并发、库存 10 → 成功 10、超卖 0、余量 0。
> 状态图与边界见 [ORDERS.md](ORDERS.md)。

#### 4.7 可观测性

- [x] 每次对话生成 `trace_id`；
- [x] 每个 Agent / MCP 工具 / LLM 调用记录耗时、token、成功失败；
- [x] 结构化 JSON 日志；
- [x] 能还原一条完整调用链。

**验收：** 给出一条请求的链路耗时分解，能定位最慢的环节。

> 2026-12-22 完成：`infra/observability/` 实现 trace/span、LangChain token 回调、FastAPI 中间件；
> A2A 用 `Task.metadata`、MCP 用 HTTP Header 传递 trace/parent；
> `python -m infra.observability.inspect_trace <trace_id>` 还原调用树。
>
> 实测一条「查询火车票」请求：总耗时 11.9s，其中 LLM 9.65s（81%）、
> A2A 传输约 2.08s、MCP 7.43ms、MySQL 0.87ms。瓶颈定位在 LLM，而不是工具或数据库。
> 详见 [OBSERVABILITY.md](OBSERVABILITY.md)。

---

### P2：让它"可展示"（按剩余时间）

- [ ] Docker Compose 编排 MySQL + Milvus Standalone + 各服务；
- [ ] CI（至少跑单元测试 + 语法检查）；
- [ ] 补充 `tests/` 覆盖率；
- [ ] 前端展示 Agent 调用过程、引用来源、耗时；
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
|  |  |  |  |  |

---

## 7. 常用命令

```bat
cd SmartVoyage

REM 启动 Milvus（单独）
scripts\start_milvus.bat

REM 一键启动全部服务
.venv\Scripts\python.exe -m scripts.run_all

REM 重新初始化旅游团向量（会删除并重建集合）
.venv\Scripts\python.exe -m scripts.sql.init_tour_group_rag

REM 网页
http://127.0.0.1:8080
```

---

## 8. 判断优先级的原则

时间有限时，按这个顺序做：

1. **能被验证的** > 看起来炫的；
2. **能量化的** > 只能描述的；
3. **自己动手解决的** > 框架自带的；
4. **能讲清楚取舍的** > 功能多的。

如果只能做一件事：**把 RAG 评测做出来**。它成本最低、量化最直接、面试最容易展开。