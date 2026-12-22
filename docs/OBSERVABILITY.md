# 可观测性（Trace / Span / Token）

> 更新时间：2026-12-22
> 关联文档：[README](../README.md) · [ROADMAP](ROADMAP.md)

## 1. 目标

- 每次对话生成唯一 `trace_id`；
- Agent、A2A、MCP 工具、LLM、SQL、RAG 调用都记录耗时与状态；
- LLM 调用额外记录 `prompt_tokens / completion_tokens / total_tokens`；
- 跨进程（FastAPI / A2A / MCP）还原一棵完整调用树；
- 能定位一条请求里最慢的环节。

## 2. 结构

```
infra/observability/
├── context.py        # trace_id / span_id / 外部父 span 的 contextvars
├── trace.py          # TraceSpan，JSON Lines 写入 logs/traces.jsonl
├── decorators.py     # @traced_tool：MCP 工具方法 span
├── langchain.py      # LangChain 回调：LLM 耗时 + token；trace_config()
├── fastapi_trace.py  # FastAPI 中间件：恢复 trace/session 上下文 + HTTP 指标
├── redact.py         # PII 脱敏（手机号/邮箱/身份证/密钥）
├── metrics.py        # 进程内指标，/metrics 输出 Prometheus 文本
└── inspect_trace.py  # CLI：列出 trace、还原调用树
```

### 2.1 跨进程传播

```
浏览器 / 调用方
   │  POST /api/chat  (X-Trace-ID 可选)
   ▼
FastAPI 中间件 ── 生成/恢复 trace_id
   │
ChatService.chat(trace_id) ── 根 span: chat.request
   │  A2A Task.metadata = {trace_id, parent_span_id}
   ▼
A2A Server.handle_task ── span: a2a.TicketAssistant
   │  MCP HTTP Header: X-Trace-ID / X-Parent-Span-ID
   ▼
MCP 中间件 ── 恢复 trace_id + 外部父 span
   │
MCP 工具 span ── provider.query / db.reserve / rag.*
   │
LLM 回调 ── span: llm.chat，记录 token
```

- API 响应头与响应体都会返回 `trace_id`；
- A2A 用 `Task.metadata`，不改消息正文（同时携带 `session_id`）；
- MCP 用 HTTP Header（`X-Trace-ID` / `X-Parent-Span-ID` / `X-Session-ID`），不改工具参数 schema；
- 子进程的根 span 用 `X-Parent-Span-ID` 挂到调用方 span 下，因此跨进程也能成一棵树；
- `X-Session-ID` 由 `infra/request_context.py` 恢复，订单 `user_id` 默认取当前会话。

## 3. 日志格式

每个 span 一行 JSON，写入 `logs/traces.jsonl`：

```json
{
  "event": "span",
  "trace_id": "fulldemo20261222trace003",
  "span_id": "c77ad0e938f94af9",
  "parent_span_id": "cc0be59ee0464d30",
  "operation": "llm.chat",
  "component": "a2a-ticket.llm",
  "kind": "llm",
  "status": "ok",
  "start_time": "2026-12-22T06:39:02.123+00:00",
  "end_time": "2026-12-22T06:39:05.200+00:00",
  "duration_ms": 3077.0,
  "attributes": {
    "model": "qwen4-35b-a3b",
    "prompt_tokens": 3763,
    "completion_tokens": 311,
    "total_tokens": 4074,
    "finish_reason": "stop"
  }
}
```

字段说明：

| 字段 | 说明 |
| --- | --- |
| `trace_id` | 一次用户请求的唯一标识，跨进程一致 |
| `span_id` / `parent_span_id` | 调用树父子关系 |
| `operation` | 操作名，如 `llm.chat`、`query_train`、`a2a.TicketAssistant` |
| `component` | 所在组件，如 `chat`、`a2a-ticket`、`mcp-ticket`、`provider`、`rag` |
| `kind` | `request` / `a2a` / `a2a_client` / `mcp_tool` / `mcp_client` / `llm` / `db` / `api` |
| `duration_ms` | 本次 span 耗时 |
| `status` / `error` | `ok` 或 `error`，异常会记录错误信息 |
| `attributes` | token、模型、SQL、资源 ID、HTTP 状态码等 |

## 4. 使用方式

### 4.1 查看最近的 trace

```bat
.venv\Scripts\python.exe -m infra.observability.inspect_trace
```

### 4.2 还原一条调用链

```bat
.venv\Scripts\python.exe -m infra.observability.inspect_trace <trace_id>
```

### 4.3 前端 / HTTP 查看调用链

- Web 界面每条助手回复下方显示耗时、`trace` 短 ID 和「查看调用链」；
- `GET /api/traces/{trace_id}` 返回该 trace 的 span 列表；
- `GET /api/health` 检查 MySQL / Milvus / 3 个 A2A 子代理；
- `GET /metrics` 输出 Prometheus 文本格式（span 数/耗时、LLM token、HTTP 请求）。

### 4.4 从 API 获取 trace_id

```bat
curl -X POST http://127.0.0.1:8080/api/chat ^
  -H "Content-Type: application/json" ^
  -H "X-Trace-ID: my-request-001" ^
  -d "{\"message\":\"北京明天天气怎么样\"}"
```

响应头 `X-Trace-ID` 和响应体 `trace_id` 都会返回；不传则自动生成。

## 5. 示例：一条完整链路

请求：`帮我查一下2027年1月1日北京到成都G351二等座的余票`

```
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

耗时分解：

| 环节 | 耗时 | 占比 | 说明 |
| --- | --- | --- | --- |
| LLM 调用（4 次） | 约 9.65s | 81% | 意图识别 + 票务 Agent 两次 + 主助手汇总 |
| A2A 传输/调度 | 约 2.08s | 17% | HTTP、序列化、任务调度 |
| MCP 工具 | 7.43ms | <0.1% | 查询火车票 |
| MySQL | 0.87ms | <0.1% | 参数化查询 |
| 其他 | 其余 | — | 记忆读写、上下文拼接 |

**结论**：瓶颈是 LLM，不是 MCP 或 MySQL。优化方向应是缩短 Prompt、缓存意图识别结果、
对简单查询跳过规划/汇总，而不是继续优化 SQL。

## 6. 覆盖范围

| 组件 | 记录的 span |
| --- | --- |
| FastAPI | `chat.request` / `chat.request.stream`、`chat.intent`、`chat.planning` |
| ChatService | `a2a.client.*`、LLM 调用 |
| A2A Server | `a2a.WeatherQueryAssistant` / `a2a.TicketAssistant` / `a2a.TripAssistant` |
| MCP Client | `mcp.client.<tool>`，携带 trace/parent header |
| MCP Server | `<tool>`（`mcp-ticket` / `mcp-trip` / `mcp-weather`） |
| Provider | `provider.query` / `provider.reserve` / `provider.release` |
| RAG | `rag.embedding` / `rag.vector_search` / `rag.bm25` / `rag.rerank` |
| 外部 API | `external.exchange_rate` / `external.public_holidays` |
| LLM | `llm.chat`，含模型、token、finish_reason |
| 订单 worker | `order.expire_overdue` |

## 7. 测试

```bat
.venv\Scripts\python.exe -m unittest tests.test_observability -v
```

覆盖：父子 span 关系、异常状态、跨线程 FastAPI 中间件、A2A task 恢复 trace、
OpenAI / LangChain 两种 token 字段格式、PII 脱敏、trace 轮转配置、span/LLM/HTTP 指标、
结构化 JSON 日志中的 trace/session 字段。

## 7.1 日志与脱敏

- `logs/traces.jsonl`：每个 span 一行，`RotatingFileHandler`（默认 10MB × 5，环境变量
  `TRACE_MAX_BYTES` / `TRACE_BACKUP_COUNT` 可调）；
- `logs/app.log`：应用日志，JSON Lines，包含 `timestamp / level / logger / message /
  trace_id / session_id`，同样按 10MB × 5 轮转；`LOG_JSON=false` 可切回文本；
- 进入 trace 的字符串统一经过 `redact_text()`：手机号、邮箱、身份证号、`Bearer` token、
  `sk-...` 与 `api_key=...` 会被脱敏；`chat.request` 的用户输入默认截断到 200 字符
  （`TRACE_INPUT_MAX_LEN`），`TRACE_REDACT_PII=false` 可关闭脱敏；
- `/metrics` 指标包括：
  - `smartvoyage_spans_total{component,operation,kind,status}`
  - `smartvoyage_span_duration_ms_{count,sum}{component,operation,kind}`
  - `smartvoyage_llm_tokens_total{component,model,type}`
  - `smartvoyage_http_requests_total{method,path,status}` / `..._duration_seconds_{count,sum}`

## 8. 已知边界

- 使用本地 JSON Lines，不依赖 OpenTelemetry Collector；字段设计可平移到 OTLP；
- 未实现采样，所有请求全量记录；生产环境应按比例采样；
- 已启用文件轮转：`/api/traces/{id}` 与 `inspect_trace` 只读当前文件，历史 trace 在
  `logs/traces.jsonl.1` 等归档文件中，需要人工/日志采集系统检索；
- 未实现采样；多进程部署时 `/metrics` 是进程内指标，需要 Prometheus 多实例抓取或集中式指标；
- 跨进程父子关系依赖调用方传 `X-Parent-Span-ID`；第三方客户端不传时会成为新的根 span；
- LLM 回调记录 token，但流式调用的逐 token 事件未单独记录；
- 外部 API 结果有 5 分钟 TTL 缓存，命中缓存时不再产生 `external.*` span（工具本身仍有 span）。