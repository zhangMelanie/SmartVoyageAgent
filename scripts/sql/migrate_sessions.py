"""存量数据库升级：会话隔离（sessions 表 + session_id 字段）。

非破坏性：
- 新建 ``sessions`` 表；
- 给 ``short_term_messages`` / ``query_history`` 增加 ``session_id``、索引；
- 给 ``user_profiles`` 增加 ``session_id``，主键改为 (session_id, profile_key)；
- 拓宽 ``short_term_messages.message_time`` 到 VARCHAR(32)；
- 旧数据默认归入 ``default`` 会话。

用法（项目根目录）::

    .venv\\Scripts\\python.exe -m scripts.sql.migrate_sessions
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from infra.db import get_connection  # noqa: E402


def _column_exists(cursor, table: str, column: str) -> bool:
    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (table, column),
    )
    return cursor.fetchone()[0] > 0


def _index_exists(cursor, table: str, index: str) -> bool:
    cursor.execute(
        "SELECT COUNT(*) FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND INDEX_NAME = %s",
        (table, index),
    )
    return cursor.fetchone()[0] > 0


def _primary_key_columns(cursor, table: str) -> list:
    cursor.execute(
        "SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND CONSTRAINT_NAME = 'PRIMARY' "
        "ORDER BY ORDINAL_POSITION",
        (table,),
    )
    return [row[0] for row in cursor.fetchall()]


def migrate(conn=None) -> list:
    owns_conn = conn is None
    conn = conn or get_connection()
    cursor = conn.cursor()
    changes = []
    try:
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS sessions ("
            "  session_id VARCHAR(64) NOT NULL PRIMARY KEY,"
            "  title VARCHAR(120) NOT NULL DEFAULT '新对话',"
            "  message_count INT NOT NULL DEFAULT 0,"
            "  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,"
            "  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,"
            "  KEY idx_sessions_updated (updated_at)"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
        )
        changes.append("sessions table ensured")

        # short_term_messages
        if not _column_exists(cursor, "short_term_messages", "session_id"):
            cursor.execute(
                "ALTER TABLE short_term_messages "
                "ADD COLUMN session_id VARCHAR(64) NOT NULL DEFAULT 'default' AFTER id"
            )
            changes.append("short_term_messages.session_id added")
        cursor.execute(
            "ALTER TABLE short_term_messages MODIFY COLUMN message_time VARCHAR(32) NOT NULL"
        )
        changes.append("short_term_messages.message_time widened")
        if not _index_exists(cursor, "short_term_messages", "idx_messages_session_order"):
            cursor.execute(
                "ALTER TABLE short_term_messages "
                "ADD INDEX idx_messages_session_order (session_id, message_order)"
            )
            changes.append("short_term_messages index added")

        # query_history
        if not _column_exists(cursor, "query_history", "session_id"):
            cursor.execute(
                "ALTER TABLE query_history "
                "ADD COLUMN session_id VARCHAR(64) NOT NULL DEFAULT 'default' AFTER id"
            )
            changes.append("query_history.session_id added")
        if not _index_exists(cursor, "query_history", "idx_query_session_time"):
            cursor.execute(
                "ALTER TABLE query_history ADD INDEX idx_query_session_time (session_id, query_time)"
            )
            changes.append("query_history index added")

        # user_profiles：主键改为 (session_id, profile_key)
        if not _column_exists(cursor, "user_profiles", "session_id"):
            cursor.execute(
                "ALTER TABLE user_profiles "
                "ADD COLUMN session_id VARCHAR(64) NOT NULL DEFAULT 'default' FIRST"
            )
            changes.append("user_profiles.session_id added")
        if _primary_key_columns(cursor, "user_profiles") != ["session_id", "profile_key"]:
            cursor.execute("ALTER TABLE user_profiles DROP PRIMARY KEY")
            cursor.execute(
                "ALTER TABLE user_profiles ADD PRIMARY KEY (session_id, profile_key)"
            )
            changes.append("user_profiles primary key -> (session_id, profile_key)")

        # 旧数据归入 default 会话
        cursor.execute(
            "INSERT IGNORE INTO sessions (session_id, title, message_count) "
            "SELECT %s, %s, COUNT(*) FROM short_term_messages",
            ("default", "默认会话"),
        )
        conn.commit()
        return changes
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        if owns_conn:
            conn.close()


def main() -> int:
    try:
        changes = migrate()
    except Exception as exc:  # noqa: BLE001
        print(f"迁移失败：{exc}")
        print("请确认 MySQL 已启动，且已执行 scripts/sql/create_all_tables.sql 或存在旧表。")
        return 1
    print("会话隔离迁移完成：")
    for item in changes:
        print(f"  - {item}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
