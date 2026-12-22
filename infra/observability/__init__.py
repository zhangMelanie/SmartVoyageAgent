"""轻量级链路追踪。

- 每次对话生成 ``trace_id``；
- 每个 Agent / MCP 工具 / LLM / SQL / RAG 调用记录一个 span；
- span 以 JSON Lines 写入 ``logs/traces.jsonl``；
- ``python -m infra.observability.inspect_trace <trace_id>`` 可以还原完整调用树。

不依赖 OpenTelemetry Collector，便于本地直接运行；字段设计兼容后续接入 OTLP。
"""

from infra.observability.context import (
    bind_trace_id,
    extract_task_trace,
    get_current_span_id,
    get_trace_id,
    new_trace_id,
)
from infra.observability.decorators import traced_tool
from infra.observability.trace import TraceSpan, trace_span

__all__ = [
    "TraceSpan",
    "bind_trace_id",
    "extract_task_trace",
    "get_current_span_id",
    "get_trace_id",
    "new_trace_id",
    "trace_span",
    "traced_tool",
]