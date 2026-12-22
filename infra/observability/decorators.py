"""MCP 工具 / Service 方法的 span 装饰器。"""

from functools import wraps

from infra.observability.trace import trace_span


def traced_tool(component: str, operation: str = None, kind: str = "mcp_tool"):
    """给工具方法加一个 span；异常会被记录并继续向上抛。"""

    def decorator(func):
        name = operation or func.__name__

        @wraps(func)
        def wrapper(*args, **kwargs):
            with trace_span(name, component=component, kind=kind,
                            attributes={"tool": name}) as span:
                try:
                    return func(*args, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    span.set_error(exc)
                    raise

        return wrapper

    return decorator