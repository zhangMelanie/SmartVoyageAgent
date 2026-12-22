"""LangChain ChatModel 的 trace 回调：记录耗时与 token。"""

import threading

from langchain_core.callbacks import BaseCallbackHandler

from infra.observability.context import bind_trace_id, get_current_span_id, get_trace_id
from infra.observability.trace import trace_span


def trace_config() -> dict:
    """传给 LangChain invoke/astream 的 config，跨线程时兜底恢复 trace。"""
    return {
        "metadata": {
            "trace_id": get_trace_id(),
            "parent_span_id": get_current_span_id(),
        }
    }


def _extract_usage(response) -> dict:
    candidates = []
    llm_output = getattr(response, "llm_output", None) or {}
    candidates.append(llm_output.get("token_usage") or llm_output.get("usage"))

    for generations in getattr(response, "generations", None) or []:
        for generation in generations:
            message = getattr(generation, "message", None)
            metadata = getattr(message, "response_metadata", None) or {}
            candidates.append(metadata.get("token_usage") or metadata.get("usage"))
            # 新版 LangChain 把 token 放在 AIMessage.usage_metadata
            candidates.append(getattr(message, "usage_metadata", None))
            info = getattr(generation, "generation_info", None) or {}
            candidates.append(info.get("token_usage") or info.get("usage"))

    for usage in candidates:
        if usage:
            return usage
    return {}


def _normalize_usage(usage: dict) -> tuple:
    if not usage:
        return None, None, None
    prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion = usage.get("completion_tokens", usage.get("output_tokens"))
    total = usage.get("total_tokens")
    return prompt, completion, total


class TracingCallbackHandler(BaseCallbackHandler):
    """每个 LLM 调用生成一个 ``llm.chat`` span。"""

    def __init__(self, component: str = "llm"):
        self.component = component
        self._runs = {}
        self._lock = threading.Lock()

    def _start(self, serialized, *, run_id, metadata=None, kwargs=None,
               message_count=None):
        with self._lock:
            if run_id in self._runs:
                return

            metadata = metadata or {}
            trace_id = metadata.get("trace_id") or get_trace_id()
            parent_span_id = metadata.get("parent_span_id")
            if trace_id:
                bind_trace_id(trace_id, parent_span_id)

            kwargs = kwargs or {}
            invocation = kwargs.get("invocation_params") or {}
            model = (invocation.get("model")
                     or (serialized or {}).get("kwargs", {}).get("model")
                     or (serialized or {}).get("name"))

            span = trace_span(
                "llm.chat", component=self.component, kind="llm",
                attributes={
                    "model": model,
                    "message_count": message_count,
                },
            )
            span.__enter__()
            self._runs[run_id] = span

    def _finish(self, run_id, response=None, error=None):
        with self._lock:
            span = self._runs.pop(run_id, None)
        if span is None:
            return

        if error is not None:
            span.set_error(error)
        elif response is not None:
            usage = _extract_usage(response)
            span.add_usage(*_normalize_usage(usage))
            llm_output = getattr(response, "llm_output", None) or {}
            if llm_output.get("model_name"):
                span.set_attribute("model", llm_output["model_name"])
            for generations in getattr(response, "generations", None) or []:
                for generation in generations:
                    info = getattr(generation, "generation_info", None) or {}
                    if info.get("finish_reason"):
                        span.set_attribute("finish_reason", info["finish_reason"])
                    message = getattr(generation, "message", None)
                    metadata = getattr(message, "response_metadata", None) or {}
                    if metadata.get("finish_reason"):
                        span.set_attribute("finish_reason", metadata["finish_reason"])
                    break
                break
        span.__exit__(None, None, None)

    # ---- LangChain 同步/异步回调入口 ----

    def on_chat_model_start(self, serialized, messages, *, run_id,
                            parent_run_id=None, tags=None, metadata=None, **kwargs):
        self._start(serialized, run_id=run_id, metadata=metadata, kwargs=kwargs,
                    message_count=sum(len(batch) for batch in messages) if messages else 0)

    def on_llm_start(self, serialized, prompts, *, run_id,
                     parent_run_id=None, tags=None, metadata=None, **kwargs):
        self._start(serialized, run_id=run_id, metadata=metadata, kwargs=kwargs,
                    message_count=len(prompts) if prompts else 0)

    def on_llm_end(self, response, *, run_id, parent_run_id=None, tags=None, **kwargs):
        self._finish(run_id, response=response)

    def on_llm_error(self, error, *, run_id, parent_run_id=None, tags=None, **kwargs):
        self._finish(run_id, error=error)