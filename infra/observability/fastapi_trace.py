"""FastAPI/Starlette 中间件：从请求头恢复 trace 上下文。"""

from infra.observability.context import (
    bind_trace_id,
    new_trace_id,
    normalize_span_id,
    normalize_trace_id,
)


def install_trace_middleware(app):
    """读取 X-Trace-ID / X-Parent-Span-ID，写入响应头。

    中间件设置 contextvars 后，Starlette 的线程池会复制上下文，
    因此 MCP 工具的同步 handler 也能拿到 trace_id。
    """

    @app.middleware("http")
    async def trace_middleware(request, call_next):
        trace_id = (normalize_trace_id(request.headers.get("X-Trace-ID"))
                    or new_trace_id())
        parent_span_id = normalize_span_id(request.headers.get("X-Parent-Span-ID"))
        bind_trace_id(trace_id, parent_span_id)
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        return response

    return app