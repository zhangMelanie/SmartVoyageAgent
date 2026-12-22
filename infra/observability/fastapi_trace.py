"""FastAPI/Starlette 中间件：恢复 trace / session 上下文并记录 HTTP 指标。"""

import time

from infra.observability.context import (
    bind_trace_id,
    new_trace_id,
    normalize_span_id,
    normalize_trace_id,
)
from infra.observability.metrics import increment, observe
from infra.request_context import bind_session_id, normalize_session_id


def install_trace_middleware(app):
    """读取 X-Trace-ID / X-Parent-Span-ID / X-Session-ID，写入响应头。

    中间件设置 contextvars 后，Starlette 的线程池会复制上下文，
    因此 MCP 工具的同步 handler 也能拿到 trace_id / session_id。
    """

    @app.middleware("http")
    async def trace_middleware(request, call_next):
        trace_id = (normalize_trace_id(request.headers.get("X-Trace-ID"))
                    or new_trace_id())
        parent_span_id = normalize_span_id(request.headers.get("X-Parent-Span-ID"))
        session_id = normalize_session_id(request.headers.get("X-Session-ID"))
        bind_trace_id(trace_id, parent_span_id)
        effective_session = bind_session_id(session_id)

        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            elapsed = time.perf_counter() - started
            route = request.scope.get("route")
            path = getattr(route, "path", None) or request.url.path
            labels = {
                "method": request.method,
                "path": path,
                "status": str(status_code),
            }
            increment("smartvoyage_http_requests_total", labels)
            observe("smartvoyage_http_request_duration_seconds",
                    {"method": request.method, "path": path}, elapsed)

        response.headers["X-Trace-ID"] = trace_id
        response.headers["X-Session-ID"] = effective_session
        return response

    return app
