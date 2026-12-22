"""会话隔离 / API 安全 / 健康检查测试。

纯单元测试不依赖 MySQL；会话 API 集成测试在 MySQL 不可用时自动跳过。
"""

import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi.testclient import TestClient  # noqa: E402

from app.memory import ConversationMemory  # noqa: E402
from app.security import RateLimiter, check_api_key  # noqa: E402
from infra.db import get_connection, get_pool  # noqa: E402
from infra.request_context import (  # noqa: E402
    DEFAULT_SESSION_ID,
    bind_session_id,
    get_session_id,
    new_session_id,
    normalize_session_id,
)


class TestRequestContext(unittest.TestCase):
    def test_new_session_id_is_valid(self):
        sid = new_session_id()
        self.assertEqual(normalize_session_id(sid), sid)

    def test_invalid_session_id_rejected(self):
        self.assertIsNone(normalize_session_id("bad id!"))
        self.assertIsNone(normalize_session_id("a" * 65))
        self.assertIsNone(normalize_session_id(None))

    def test_bind_and_get(self):
        sid = new_session_id()
        self.assertEqual(bind_session_id(sid), sid)
        self.assertEqual(get_session_id(), sid)
        self.assertEqual(bind_session_id(None), sid)


class TestSecurity(unittest.TestCase):
    def test_rate_limiter_blocks_after_limit(self):
        limiter = RateLimiter(limit_per_minute=2, window_seconds=60)
        self.assertTrue(limiter.allow("k"))
        self.assertTrue(limiter.allow("k"))
        self.assertFalse(limiter.allow("k"))
        self.assertTrue(limiter.allow("other"))

    def test_rate_limiter_zero_disables(self):
        limiter = RateLimiter(limit_per_minute=0)
        for _ in range(100):
            self.assertTrue(limiter.allow("k"))

    def test_api_key_comparison(self):
        self.assertTrue(check_api_key("", ""))
        self.assertTrue(check_api_key("secret", "secret"))
        self.assertFalse(check_api_key("secret", "wrong"))
        self.assertFalse(check_api_key("secret", ""))


def _mysql_ready() -> bool:
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute("SHOW TABLES LIKE 'sessions'")
        ok = cursor.fetchone() is not None
        cursor.close()
        conn.close()
        return ok
    except Exception:  # noqa: BLE001
        return False


class TestSessionAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not _mysql_ready():
            raise unittest.SkipTest("MySQL 或 sessions 表不可用（先运行 migrate_sessions.py）")
        from app.api import app
        cls.client = TestClient(app)

    def setUp(self):
        self.created = []
        self.cleanup_sessions = []

    def tearDown(self):
        for sid in self.cleanup_sessions:
            try:
                self.client.delete(f"/api/sessions/{sid}")
            except Exception:  # noqa: BLE001
                pass

    def _create_session(self) -> str:
        response = self.client.post("/api/sessions", json={})
        self.assertEqual(response.status_code, 200, response.text)
        sid = response.json()["data"]["session_id"]
        self.created.append(sid)
        self.cleanup_sessions.append(sid)
        return sid

    def test_create_list_delete_session(self):
        sid = self._create_session()
        listing = self.client.get("/api/sessions")
        self.assertEqual(listing.status_code, 200)
        ids = [row["session_id"] for row in listing.json()["data"]]
        self.assertIn(sid, ids)

        renamed = self.client.patch(f"/api/sessions/{sid}", json={"title": "北京之行"})
        self.assertEqual(renamed.status_code, 200)
        detail = self.client.get(f"/api/sessions/{sid}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["data"]["session"]["title"], "北京之行")

        deleted = self.client.delete(f"/api/sessions/{sid}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(f"/api/sessions/{sid}").status_code, 404)
        self.cleanup_sessions.remove(sid)

    def test_memory_is_isolated_by_session(self):
        sid_a = self._create_session()
        sid_b = self._create_session()

        mem_a = ConversationMemory(short_term_limit=10, session_id=sid_a)
        mem_b = ConversationMemory(short_term_limit=10, session_id=sid_b)
        mem_a.set_db_pool(get_pool())
        mem_b.set_db_pool(get_pool())
        mem_a.add_message("user", f"会话A的问题-{uuid.uuid4().hex[:6]}")
        mem_a.add_message("assistant", "会话A的回答")
        mem_a.update_profile({"座位": "二等座"})
        mem_b.add_message("user", "会话B的问题")
        mem_b.update_profile({"座位": "一等座"})

        # 重新从数据库加载，验证持久化隔离
        reload_a = ConversationMemory(session_id=sid_a)
        reload_a.set_db_pool(get_pool())
        reload_a.load_messages_from_db()
        reload_a.load_profile_from_db()
        self.assertEqual(len(reload_a.short_term_messages), 2)
        self.assertIn("会话A", reload_a.short_term_messages[0]["content"])
        self.assertEqual(reload_a.user_profile, {"座位": "二等座"})

        reload_b = ConversationMemory(session_id=sid_b)
        reload_b.set_db_pool(get_pool())
        reload_b.load_messages_from_db()
        reload_b.load_profile_from_db()
        self.assertEqual(len(reload_b.short_term_messages), 1)
        self.assertEqual(reload_b.short_term_messages[0]["content"], "会话B的问题")
        self.assertEqual(reload_b.user_profile, {"座位": "一等座"})

        # 清空 A 不影响 B
        reload_a.clear()
        reload_b.load_messages_from_db()
        self.assertEqual(len(reload_b.short_term_messages), 1)

    def test_clear_memory_is_scoped(self):
        sid = self._create_session()
        mem = ConversationMemory(short_term_limit=10, session_id=sid)
        mem.set_db_pool(get_pool())
        mem.add_message("user", "待清空消息")
        mem.update_profile({"cabin": "经济舱"})

        response = self.client.post(f"/api/memory/clear?session_id={sid}")
        self.assertEqual(response.status_code, 200)

        reloaded = ConversationMemory(session_id=sid)
        reloaded.set_db_pool(get_pool())
        reloaded.load_messages_from_db()
        reloaded.load_profile_from_db()
        self.assertEqual(reloaded.short_term_messages, [])
        self.assertEqual(reloaded.user_profile, {})

    def test_session_title_from_first_user_message(self):
        sid = self._create_session()
        mem = ConversationMemory(short_term_limit=10, session_id=sid)
        mem.set_db_pool(get_pool())
        mem.add_message("user", "帮我规划北京三日游")
        row = self.client.get(f"/api/sessions/{sid}").json()["data"]["session"]
        self.assertEqual(row["title"], "帮我规划北京三日游")
        self.assertEqual(row["message_count"], 1)

    def test_invalid_session_id_rejected(self):
        self.assertEqual(self.client.get("/api/sessions/bad%20id").status_code, 400)
        self.assertEqual(self.client.post("/api/chat", json={
            "message": "hi", "session_id": "bad id!"
        }).status_code, 400)


class TestAPIInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.api import app
        cls.client = TestClient(app)

    def test_empty_message_rejected(self):
        response = self.client.post("/api/chat", json={"message": ""})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["status"], "error")

    def test_too_long_message_rejected(self):
        response = self.client.post("/api/chat/stream", json={"message": "x" * 5000})
        self.assertEqual(response.status_code, 422)

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn(data["status"], ("ok", "degraded", "unavailable"))
        self.assertIn("mysql", data["checks"])
        self.assertIn("milvus", data["checks"])
        self.assertIn("a2a", data["checks"])

    def test_metrics_endpoint(self):
        self.client.get("/api/health")
        response = self.client.get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("smartvoyage_http_requests_total", response.text)

    def test_bad_trace_id_rejected(self):
        response = self.client.get("/api/traces/bad!id")
        self.assertEqual(response.status_code, 400)

    def test_default_session_constant(self):
        self.assertEqual(normalize_session_id(DEFAULT_SESSION_ID), DEFAULT_SESSION_ID)


if __name__ == "__main__":
    unittest.main(verbosity=2)
