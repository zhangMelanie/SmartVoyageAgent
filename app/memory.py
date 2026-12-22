"""会话记忆管理：短期对话、用户偏好、任务上下文与查询历史。

所有数据按 ``session_id`` 隔离并持久化到 MySQL：
- ``short_term_messages``：最近 N 条对话（按 session_id）；
- ``user_profiles``：用户偏好（session_id + profile_key 联合主键）；
- ``query_history``：查询历史（按 session_id）；
- 每次保存短期消息时同步更新 ``sessions`` 表的标题 / 消息数 / 更新时间。

方法：
- 写：add_message / update_profile / update_task_context / extract_entities / clear
- 读：get_short_term_text / get_profile_text / to_dict / load_*
- 持久化：save_* / load_* / clear_all_from_db
"""

import json
from contextlib import contextmanager
from datetime import datetime

import pytz

from infra.request_context import DEFAULT_SESSION_ID, normalize_session_id

SHANGHAI_TZ = pytz.timezone("Asia/Shanghai")
DEFAULT_SESSION_TITLE = "新对话"


class ConversationMemory:
    """管理单个会话的记忆，包括短期对话、用户偏好和任务上下文。"""

    def __init__(self, short_term_limit: int = 10, session_id: str = DEFAULT_SESSION_ID):
        self.session_id = normalize_session_id(session_id) or DEFAULT_SESSION_ID
        self.short_term_messages = []
        self.user_profile = {}
        self.current_task = {}
        self.short_term_limit = short_term_limit
        self.entity_history = []
        self._db_pool = None

    def set_db_pool(self, db_pool):
        """设置数据库连接池（由 ChatService 注入）。"""
        self._db_pool = db_pool

    @contextmanager
    def _db_cursor(self, dictionary: bool = False):
        conn = self._db_pool.get_connection()
        cursor = None
        try:
            cursor = conn.cursor(dictionary=dictionary)
            yield cursor
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            if cursor is not None:
                cursor.close()
            conn.close()  # 归还连接池

    @staticmethod
    def _now() -> str:
        return datetime.now(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S")

    # ==================== 内存层操作 ====================

    def add_message(self, role: str, content: str):
        """添加消息到短期记忆，并持久化到数据库。"""
        self.short_term_messages.append({
            "role": role,
            "content": content,
            "timestamp": datetime.now(SHANGHAI_TZ).strftime("%H:%M:%S"),
        })
        if len(self.short_term_messages) > self.short_term_limit:
            self.short_term_messages = self.short_term_messages[-self.short_term_limit:]
        self.save_messages_to_db()

    def get_short_term_text(self) -> str:
        """获取短期对话的文本格式，用于意图识别和代理调用。"""
        lines = []
        for msg in self.short_term_messages:
            role_label = "User" if msg["role"] == "user" else "Assistant"
            lines.append(f"{role_label}: {msg['content']}")
        return "\n".join(lines)

    def update_profile(self, profile_update: dict):
        self.user_profile.update(profile_update)
        self.save_profile_to_db()

    def update_task_context(self, task_update: dict):
        self.current_task.update(task_update)

    def extract_entities(self, intent_type: str, query: str):
        self.entity_history.append({
            "type": intent_type,
            "query": query,
            "timestamp": datetime.now(SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M:%S"),
        })
        if len(self.entity_history) > 20:
            self.entity_history = self.entity_history[-20:]
        self.save_entity_to_db(intent_type, query)

    def get_profile_text(self) -> str:
        if not self.user_profile:
            return "无已知的用户偏好"
        return "，".join(f"{key}: {value}" for key, value in self.user_profile.items())

    def clear(self):
        """清空当前会话的所有记忆，同时清除数据库数据。"""
        self.short_term_messages = []
        self.user_profile = {}
        self.current_task = {}
        self.entity_history = []
        self.clear_all_from_db()

    def to_dict(self) -> dict:
        return {
            "session_id": self.session_id,
            "short_term_messages": self.short_term_messages,
            "user_profile": self.user_profile,
            "current_task": self.current_task,
            "entity_history": self.entity_history[-5:],
        }

    @classmethod
    def from_dict(cls, data: dict, session_id: str = None) -> "ConversationMemory":
        memory = cls(session_id=session_id or data.get("session_id") or DEFAULT_SESSION_ID)
        memory.short_term_messages = data.get("short_term_messages", [])
        memory.user_profile = data.get("user_profile", {})
        memory.current_task = data.get("current_task", {})
        memory.entity_history = data.get("entity_history", [])
        return memory

    # ==================== 持久化 ====================

    def save_profile_to_db(self):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor() as cursor:
                for key, value in self.user_profile.items():
                    cursor.execute(
                        "INSERT INTO user_profiles (session_id, profile_key, profile_value) "
                        "VALUES (%s, %s, %s) "
                        "ON DUPLICATE KEY UPDATE profile_value = VALUES(profile_value)",
                        (self.session_id, key, str(value)),
                    )
        except Exception as exc:  # noqa: BLE001
            print(f"保存用户偏好到数据库失败: {exc}")

    def load_profile_from_db(self):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor(dictionary=True) as cursor:
                cursor.execute(
                    "SELECT profile_key, profile_value FROM user_profiles WHERE session_id = %s",
                    (self.session_id,),
                )
                rows = cursor.fetchall()
            self.user_profile = {row["profile_key"]: row["profile_value"] for row in rows}
        except Exception as exc:  # noqa: BLE001
            print(f"从数据库加载用户偏好失败: {exc}")

    def save_entity_to_db(self, intent_type: str, query: str):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor() as cursor:
                cursor.execute(
                    "INSERT INTO query_history (session_id, intent_type, query_content, query_time) "
                    "VALUES (%s, %s, %s, %s)",
                    (
                        self.session_id,
                        intent_type,
                        json.dumps({"query": query}, ensure_ascii=False),
                        self._now(),
                    ),
                )
        except Exception as exc:  # noqa: BLE001
            print(f"保存查询实体到数据库失败: {exc}")

    def load_entities_from_db(self, limit: int = 20):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor(dictionary=True) as cursor:
                cursor.execute(
                    "SELECT intent_type, query_content, query_time FROM query_history "
                    "WHERE session_id = %s ORDER BY query_time DESC, id DESC LIMIT %s",
                    (self.session_id, limit),
                )
                rows = cursor.fetchall()
            rows.reverse()
            self.entity_history = []
            for row in rows:
                try:
                    query_text = json.loads(row["query_content"]).get("query", "")
                except Exception:
                    query_text = ""
                self.entity_history.append({
                    "type": row["intent_type"],
                    "query": query_text,
                    "timestamp": row["query_time"].strftime("%Y-%m-%d %H:%M:%S")
                    if row["query_time"] else "",
                })
        except Exception as exc:  # noqa: BLE001
            print(f"从数据库加载查询历史失败: {exc}")

    @staticmethod
    def _title_from_messages(messages: list) -> str:
        for msg in messages:
            if msg.get("role") == "user" and msg.get("content"):
                title = " ".join(msg["content"].split())
                return (title[:30] + "...") if len(title) > 30 else title
        return DEFAULT_SESSION_TITLE

    def save_messages_to_db(self):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor() as cursor:
                cursor.execute(
                    "DELETE FROM short_term_messages WHERE session_id = %s",
                    (self.session_id,),
                )
                for index, msg in enumerate(self.short_term_messages):
                    cursor.execute(
                        "INSERT INTO short_term_messages "
                        "(session_id, role, content, message_time, message_order) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (
                            self.session_id,
                            msg["role"],
                            msg["content"],
                            msg.get("timestamp") or self._now(),
                            index,
                        ),
                    )
                # 同步会话元数据：首次用户消息作为标题
                title = self._title_from_messages(self.short_term_messages)
                cursor.execute(
                    "INSERT INTO sessions (session_id, title, message_count) "
                    "VALUES (%s, %s, %s) "
                    "ON DUPLICATE KEY UPDATE "
                    "  title = IF(title = %s AND VALUES(title) <> %s, VALUES(title), title), "
                    "  message_count = VALUES(message_count), "
                    "  updated_at = CURRENT_TIMESTAMP",
                    (
                        self.session_id, title, len(self.short_term_messages),
                        DEFAULT_SESSION_TITLE, DEFAULT_SESSION_TITLE,
                    ),
                )
        except Exception as exc:  # noqa: BLE001
            print(f"保存短期对话到数据库失败: {exc}")

    def load_messages_from_db(self):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor(dictionary=True) as cursor:
                cursor.execute(
                    "SELECT role, content, message_time FROM short_term_messages "
                    "WHERE session_id = %s ORDER BY message_order ASC, id ASC",
                    (self.session_id,),
                )
                rows = cursor.fetchall()
            self.short_term_messages = [
                {"role": row["role"], "content": row["content"], "timestamp": row["message_time"]}
                for row in rows
            ]
        except Exception as exc:  # noqa: BLE001
            print(f"从数据库加载短期对话失败: {exc}")

    def clear_all_from_db(self):
        if self._db_pool is None:
            return
        try:
            with self._db_cursor() as cursor:
                cursor.execute(
                    "DELETE FROM short_term_messages WHERE session_id = %s",
                    (self.session_id,),
                )
                cursor.execute(
                    "DELETE FROM query_history WHERE session_id = %s",
                    (self.session_id,),
                )
                cursor.execute(
                    "DELETE FROM user_profiles WHERE session_id = %s",
                    (self.session_id,),
                )
                cursor.execute(
                    "UPDATE sessions SET message_count = 0, title = %s WHERE session_id = %s",
                    (DEFAULT_SESSION_TITLE, self.session_id),
                )
        except Exception as exc:  # noqa: BLE001
            print(f"清空数据库记忆失败: {exc}")
