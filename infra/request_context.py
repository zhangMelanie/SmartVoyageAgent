"""请求级会话上下文（contextvars）。

- 浏览器通过 ``X-Session-ID`` 或请求体传会话 ID；
- API 中间件把 session_id 绑定到当前上下文；
- A2A 通过 ``Task.metadata["session_id"]`` 传递；
- MCP 通过 ``X-Session-ID`` 请求头传递；
- 订单的 ``user_id`` 默认取当前 session_id，实现多会话订单隔离。
"""

import re
import uuid
from contextvars import ContextVar

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEFAULT_SESSION_ID = "default"

_session_id: ContextVar[str] = ContextVar("smartvoyage_session_id", default=None)


def new_session_id() -> str:
    """生成新的会话 ID（URL/日志安全）。"""
    return "s-" + uuid.uuid4().hex[:20]


def normalize_session_id(value) -> str:
    """只接受安全的 session_id；非法值返回 None。"""
    value = (value or "").strip() if isinstance(value, str) else ""
    if value and _SESSION_ID_RE.match(value):
        return value
    return None


def bind_session_id(session_id: str = None) -> str:
    """绑定当前上下文 session_id，返回最终生效的 ID。"""
    normalized = normalize_session_id(session_id)
    if normalized:
        _session_id.set(normalized)
    return _session_id.get() or DEFAULT_SESSION_ID


def get_session_id() -> str:
    return _session_id.get()


def extract_task_session(task) -> str:
    """从 A2A Task 的 metadata 中恢复 session_id（缺失时使用 default）。"""
    metadata = getattr(task, "metadata", None) or {}
    return bind_session_id(metadata.get("session_id") or DEFAULT_SESSION_ID)
