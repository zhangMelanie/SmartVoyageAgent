"""span 记录与 JSON Lines 输出。"""

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from app.settings import Config, project_root
from infra.observability.context import (
    bind_trace_id,
    get_current_span_id,
    get_trace_id,
    new_trace_id,
    pop_span,
    push_span,
)
from infra.observability.metrics import record_span_metrics
from infra.observability.redact import redact_text

_conf = Config()
_TRACE_FILE = os.path.join(project_root, "logs", "traces.jsonl")
_MAX_ATTR_LEN = 500


def _get_trace_logger() -> logging.Logger:
    logger = logging.getLogger("smartvoyage.trace")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        os.makedirs(os.path.dirname(_TRACE_FILE), exist_ok=True)
        handler = RotatingFileHandler(
            _TRACE_FILE,
            maxBytes=_conf.trace_max_bytes,
            backupCount=_conf.trace_backup_count,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    return logger


_trace_logger = _get_trace_logger()


def _safe_value(value):
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str):
            text = redact_text(value, enabled=_conf.trace_redact_pii, max_len=_MAX_ATTR_LEN)
            return text
        return value
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value[:20]]
    if isinstance(value, dict):
        return {str(key): _safe_value(val) for key, val in list(value.items())[:20]}
    return redact_text(str(value), enabled=_conf.trace_redact_pii, max_len=_MAX_ATTR_LEN)


class TraceSpan:
    """一个可嵌套的调用片段。"""

    def __init__(self, operation: str, component: str = "app",
                 kind: str = "span", attributes: dict = None):
        self.trace_id = get_trace_id() or bind_trace_id(new_trace_id())
        self.span_id = uuid.uuid4().hex[:16]
        self.parent_span_id = get_current_span_id()
        self.operation = operation
        self.component = component
        self.kind = kind
        self.attributes = dict(attributes or {})
        self.status = "ok"
        self.error = None
        self._start_perf = time.perf_counter()
        self._start_time = datetime.now(timezone.utc)
        self._token = None

    def __enter__(self):
        self._token = push_span(self.span_id)
        return self

    def __exit__(self, exc_type, exc, tb):
        # LangChain 回调可能在另一个线程结束，token 不属于当前 Context；
        # 此时当前上下文没有压栈，忽略即可。
        try:
            pop_span(self._token)
        except (ValueError, RuntimeError):
            pass
        if exc is not None and exc_type is not GeneratorExit:
            self.status = "error"
            self.error = f"{exc_type.__name__}: {exc}"
        duration_ms = (time.perf_counter() - self._start_perf) * 1000
        end_time = datetime.now(timezone.utc)
        safe_attributes = {key: _safe_value(val) for key, val in self.attributes.items()}
        record = {
            "event": "span",
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "operation": self.operation,
            "component": self.component,
            "kind": self.kind,
            "status": self.status,
            "start_time": self._start_time.isoformat(timespec="milliseconds"),
            "end_time": end_time.isoformat(timespec="milliseconds"),
            "duration_ms": round(duration_ms, 2),
            "attributes": safe_attributes,
        }
        if self.error:
            record["error"] = _safe_value(self.error)
        _trace_logger.info(json.dumps(record, ensure_ascii=False, default=str))
        record_span_metrics(
            component=self.component,
            operation=self.operation,
            kind=self.kind,
            status=self.status,
            duration_ms=duration_ms,
            attributes=safe_attributes,
        )
        return False

    def set_attribute(self, key: str, value) -> "TraceSpan":
        self.attributes[key] = value
        return self

    def set_attributes(self, values: dict) -> "TraceSpan":
        self.attributes.update(values or {})
        return self

    def add_usage(self, prompt_tokens=None, completion_tokens=None, total_tokens=None):
        if prompt_tokens is not None:
            self.attributes["prompt_tokens"] = prompt_tokens
        if completion_tokens is not None:
            self.attributes["completion_tokens"] = completion_tokens
        if total_tokens is not None:
            self.attributes["total_tokens"] = total_tokens
        elif prompt_tokens is not None and completion_tokens is not None:
            self.attributes["total_tokens"] = prompt_tokens + completion_tokens
        return self

    def set_error(self, error) -> "TraceSpan":
        self.status = "error"
        self.error = str(error)
        return self


def trace_span(operation: str, component: str = "app",
               kind: str = "span", attributes: dict = None) -> TraceSpan:
    return TraceSpan(operation, component=component, kind=kind, attributes=attributes)
