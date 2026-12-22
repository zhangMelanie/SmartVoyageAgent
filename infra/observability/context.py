"""trace 上下文（contextvars）。

contextvars 能自动跨 ``async/await`` 传递；跨线程调用时由调用方显式
``bind_trace_id``。跨进程（A2A / MCP）通过 trace_id + parent_span_id 关联。
"""

import re
import uuid
from contextvars import ContextVar

_TRACE_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_SPAN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_trace_id: ContextVar[str] = ContextVar("smartvoyage_trace_id", default=None)
_span_stack: ContextVar[tuple] = ContextVar("smartvoyage_span_stack", default=())
_external_parent: ContextVar[str] = ContextVar("smartvoyage_external_parent", default=None)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def normalize_trace_id(value) -> str:
    """只接受安全的 trace_id，避免外部请求头污染日志。"""
    value = (value or "").strip()
    return value if _TRACE_ID_RE.match(value) else None


def normalize_span_id(value) -> str:
    value = (value or "").strip()
    return value if _SPAN_ID_RE.match(value) else None


def bind_trace_id(trace_id: str = None, parent_span_id: str = None) -> str:
    """绑定当前上下文的 trace_id 和可选的跨进程父 span。"""
    if trace_id:
        _trace_id.set(trace_id)
    _external_parent.set(parent_span_id)
    return _trace_id.get() or new_trace_id()


def get_trace_id() -> str:
    return _trace_id.get()


def get_current_span_id() -> str:
    stack = _span_stack.get()
    return stack[-1] if stack else _external_parent.get()


def push_span(span_id: str):
    return _span_stack.set(_span_stack.get() + (span_id,))


def pop_span(token):
    _span_stack.reset(token)


def extract_task_trace(task) -> str:
    """从 A2A Task 的 metadata 或 id 中恢复 trace_id。"""
    metadata = getattr(task, "metadata", None) or {}
    trace_id = normalize_trace_id(metadata.get("trace_id"))
    parent = normalize_span_id(metadata.get("parent_span_id"))
    if trace_id:
        return bind_trace_id(trace_id, parent)

    # 兼容旧客户端：task-<trace_id>-<uuid>
    task_id = getattr(task, "id", "") or ""
    parts = task_id.split("-")
    if len(parts) >= 3 and parts[0] == "task":
        return bind_trace_id(normalize_trace_id(parts[1]) or new_trace_id(), parent)
    return bind_trace_id(new_trace_id(), parent)