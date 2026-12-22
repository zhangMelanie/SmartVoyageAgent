"""可观测性单元测试（不依赖 MySQL / 网络）。"""

import json
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from infra.observability import (  # noqa: E402
    bind_trace_id,
    extract_task_trace,
    get_trace_id,
    new_trace_id,
    trace_span,
)
from infra.observability.fastapi_trace import install_trace_middleware  # noqa: E402
from infra.observability.langchain import _normalize_usage, trace_config  # noqa: E402
from infra.observability.trace import _TRACE_FILE  # noqa: E402


def _read_trace(trace_id: str) -> list:
    if not os.path.exists(_TRACE_FILE):
        return []
    spans = []
    with open(_TRACE_FILE, "r", encoding="utf-8") as fh:
        for line in fh:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("trace_id") == trace_id:
                spans.append(record)
    return spans


class TestTraceContext(unittest.TestCase):
    def test_nested_spans_have_parent_link(self):
        trace_id = bind_trace_id(new_trace_id())
        with trace_span("root", component="test") as root:
            with trace_span("child", component="test") as child:
                child.set_attribute("value", 1)

        spans = {span["span_id"]: span for span in _read_trace(trace_id)}
        self.assertIn(root.span_id, spans)
        self.assertIn(child.span_id, spans)
        self.assertEqual(spans[child.span_id]["parent_span_id"], root.span_id)
        self.assertEqual(spans[child.span_id]["attributes"]["value"], 1)
        self.assertEqual(spans[child.span_id]["status"], "ok")

    def test_error_span_marks_status(self):
        trace_id = bind_trace_id(new_trace_id())
        with self.assertRaises(ValueError):
            with trace_span("boom", component="test"):
                raise ValueError("bad")

        spans = _read_trace(trace_id)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0]["status"], "error")
        self.assertIn("ValueError", spans[0]["error"])

    def test_trace_config_contains_current_ids(self):
        trace_id = bind_trace_id(new_trace_id())
        with trace_span("phase", component="test") as span:
            config = trace_config()
        metadata = config["metadata"]
        self.assertEqual(metadata["trace_id"], trace_id)
        self.assertEqual(metadata["parent_span_id"], span.span_id)


class TestTaskTrace(unittest.TestCase):
    def test_metadata_trace_is_used(self):
        task = SimpleNamespace(id="task-x", metadata={
            "trace_id": "abc123", "parent_span_id": "parent456",
        })
        self.assertEqual(extract_task_trace(task), "abc123")
        self.assertEqual(get_trace_id(), "abc123")

    def test_legacy_task_id_fallback(self):
        task = SimpleNamespace(id="task-" + "f" * 32 + "-uuid", metadata={})
        self.assertEqual(extract_task_trace(task), "f" * 32)


class TestFastAPIMiddleware(unittest.TestCase):
    def test_trace_header_binds_context_in_threadpool(self):
        app = FastAPI()
        install_trace_middleware(app)

        @app.get("/trace")
        def trace():
            # 同步端点会在线程池执行，验证 contextvars 已复制
            return {"trace_id": get_trace_id()}

        client = TestClient(app)
        response = client.get("/trace", headers={
            "X-Trace-ID": "trace-from-header",
            "X-Parent-Span-ID": "parent-from-header",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["trace_id"], "trace-from-header")
        self.assertEqual(response.headers["X-Trace-ID"], "trace-from-header")


class TestUsageNormalization(unittest.TestCase):
    def test_openai_style_keys(self):
        self.assertEqual(
            _normalize_usage({"prompt_tokens": 10, "completion_tokens": 5,
                              "total_tokens": 15}),
            (10, 5, 15),
        )

    def test_langchain_usage_metadata_keys(self):
        self.assertEqual(
            _normalize_usage({"input_tokens": 8, "output_tokens": 3}),
            (8, 3, None),
        )

    def test_empty_usage(self):
        self.assertEqual(_normalize_usage({}), (None, None, None))


if __name__ == "__main__":
    unittest.main(verbosity=2)