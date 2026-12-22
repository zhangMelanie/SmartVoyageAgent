"""存量数据库升级：订单审计事件表 order_events（非破坏性）。

用法::

    .venv\\Scripts\\python.exe -m scripts.sql.migrate_order_events
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from infra.db import get_connection  # noqa: E402


DDL = (
    "CREATE TABLE IF NOT EXISTS order_events ("
    "  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,"
    "  order_no VARCHAR(40) NOT NULL,"
    "  from_status VARCHAR(20) NULL,"
    "  to_status VARCHAR(20) NOT NULL,"
    "  action VARCHAR(30) NOT NULL,"
    "  detail JSON NULL,"
    "  created_at TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3),"
    "  KEY idx_order_events_order (order_no, id)"
    ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
)


def migrate() -> bool:
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(DDL)
        conn.commit()
        return True
    finally:
        cursor.close()
        conn.close()


def main() -> int:
    try:
        migrate()
    except Exception as exc:  # noqa: BLE001
        print(f"迁移失败：{exc}")
        return 1
    print("order_events 表已就绪")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
