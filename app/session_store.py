"""会话元数据存储（sessions 表）。

一个 session 对应浏览器里的一个对话；短期消息、用户偏好、查询历史
都按 ``session_id`` 隔离。这里提供会话列表 / 创建 / 重命名 / 删除。
"""

import logging

from infra.db import get_connection_with_retry
from infra.request_context import normalize_session_id

logger = logging.getLogger(__name__)

DEFAULT_TITLE = "新对话"


def _public_session(row: dict) -> dict:
    if not row:
        return row
    row = dict(row)
    for key in ("created_at", "updated_at"):
        if hasattr(row.get(key), "strftime"):
            row[key] = row[key].strftime("%Y-%m-%d %H:%M:%S")
    last = row.get("last_message")
    if last and len(last) > 80:
        row["last_message"] = last[:80] + "..."
    return row


def ensure_session(session_id: str, title: str = DEFAULT_TITLE) -> str:
    """确保会话存在（幂等）。"""
    sid = normalize_session_id(session_id)
    if not sid:
        raise ValueError("非法的 session_id")
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry()
        cursor = conn.cursor()
        cursor.execute(
            "INSERT IGNORE INTO sessions (session_id, title) VALUES (%s, %s)",
            (sid, (title or DEFAULT_TITLE)[:100]),
        )
        conn.commit()
        return sid
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def get_session(session_id: str):
    sid = normalize_session_id(session_id)
    if not sid:
        return None
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT session_id, title, message_count, created_at, updated_at "
            "FROM sessions WHERE session_id = %s",
            (sid,),
        )
        return _public_session(cursor.fetchone())
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def list_sessions(limit: int = 30) -> list:
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "SELECT s.session_id, s.title, s.message_count, s.created_at, s.updated_at, "
            "  (SELECT m.content FROM short_term_messages m "
            "   WHERE m.session_id = s.session_id "
            "   ORDER BY m.message_order DESC, m.id DESC LIMIT 1) AS last_message "
            "FROM sessions s ORDER BY s.updated_at DESC, s.created_at DESC LIMIT %s",
            (max(1, min(int(limit), 100)),),
        )
        return [_public_session(row) for row in cursor.fetchall()]
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def rename_session(session_id: str, title: str) -> bool:
    sid = normalize_session_id(session_id)
    title = (title or "").strip()[:100]
    if not sid or not title:
        return False
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE sessions SET title = %s WHERE session_id = %s",
            (title, sid),
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


def delete_session(session_id: str) -> bool:
    """删除会话及其短期消息 / 偏好 / 查询历史。"""
    sid = normalize_session_id(session_id)
    if not sid:
        return False
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM short_term_messages WHERE session_id = %s", (sid,))
            cursor.execute("DELETE FROM query_history WHERE session_id = %s", (sid,))
            cursor.execute("DELETE FROM user_profiles WHERE session_id = %s", (sid,))
            cursor.execute("DELETE FROM sessions WHERE session_id = %s", (sid,))
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()
