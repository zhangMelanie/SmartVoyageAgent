"""轻量级进程内指标（Prometheus 文本格式）。

不引入 prometheus_client，避免额外依赖；足以支撑本地 / 单机演示：
- ``smartvoyage_spans_total``：按组件 / 操作 / 状态统计 span 数；
- ``smartvoyage_span_duration_ms``：span 耗时直方图（_count / _sum）；
- ``smartvoyage_llm_tokens_total``：LLM token 计数（prompt / completion）；
- ``smartvoyage_http_requests_total`` / ``smartvoyage_http_request_duration_seconds``：
  HTTP 请求计数与耗时。

多进程部署时各进程指标独立，生产环境可替换为 Prometheus client 或 OTLP。
"""

import threading

_lock = threading.Lock()
_counters = {}   # (name, labels_tuple) -> float
_histograms = {}  # (name, labels_tuple) -> [count, sum]


def _format_labels(labels: dict) -> str:
    if not labels:
        return ""
    parts = []
    for key, value in sorted(labels.items()):
        safe = str(value).replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", " ")
        parts.append(f'{key}="{safe}"')
    return "{" + ",".join(parts) + "}"


def increment(name: str, labels: dict = None, value: float = 1):
    key = (name, tuple(sorted((labels or {}).items())))
    with _lock:
        _counters[key] = _counters.get(key, 0) + value


def observe(name: str, labels: dict = None, value: float = 0):
    key = (name, tuple(sorted((labels or {}).items())))
    with _lock:
        bucket = _histograms.get(key)
        if bucket is None:
            bucket = [0, 0.0]
            _histograms[key] = bucket
        bucket[0] += 1
        bucket[1] += value


def record_span_metrics(component: str, operation: str, kind: str,
                        status: str, duration_ms: float,
                        attributes: dict = None):
    labels = {
        "component": component,
        "operation": operation,
        "kind": kind,
    }
    increment("smartvoyage_spans_total", {**labels, "status": status})
    observe("smartvoyage_span_duration_ms", labels, duration_ms)

    if kind == "llm" and attributes:
        model = attributes.get("model") or "unknown"
        for token_type in ("prompt_tokens", "completion_tokens"):
            value = attributes.get(token_type)
            if value:
                increment(
                    "smartvoyage_llm_tokens_total",
                    {"component": component, "model": model, "type": token_type},
                    float(value),
                )


def render_prometheus() -> str:
    """输出 Prometheus text exposition 格式。"""
    lines = []
    with _lock:
        counters = dict(_counters)
        histograms = {key: list(value) for key, value in _histograms.items()}

    seen = set()
    for (name, labels), value in sorted(counters.items()):
        if name not in seen:
            lines.append(f"# TYPE {name} counter")
            seen.add(name)
        lines.append(f"{name}{_format_labels(dict(labels))} {value:g}")
    for (name, labels), (count, total) in sorted(histograms.items()):
        label_dict = dict(labels)
        if name not in seen:
            lines.append(f"# TYPE {name} summary")
            seen.add(name)
        lines.append(f"{name}_count{_format_labels(label_dict)} {count}")
        lines.append(f"{name}_sum{_format_labels(label_dict)} {total:.3f}")
    return "\n".join(lines) + ("\n" if lines else "")


def reset_metrics():
    """测试用：清空进程内指标。"""
    with _lock:
        _counters.clear()
        _histograms.clear()
