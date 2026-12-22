"""执行存量数据库升级脚本（可重复运行）。

用法：
    .venv\\Scripts\\python.exe -m scripts.sql.migrate_orders

只执行 ``add_orders_and_inventory.sql`` 中的 CREATE TABLE IF NOT EXISTS，
不会删除或修改已有业务表。
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from app.config import get_connection


def main() -> int:
    sql_path = os.path.join(os.path.dirname(__file__), "add_orders_and_inventory.sql")
    with open(sql_path, "r", encoding="utf-8") as fh:
        sql_text = fh.read()

    statements = [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]
    conn = get_connection()
    cursor = conn.cursor()
    try:
        for statement in statements:
            # 跳过纯注释块；USE 语句也执行，保证连接到 travel_rag
            cursor.execute(statement)
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    print(f"迁移完成：执行 {len(statements)} 条语句")
    print("下一步：.venv\\Scripts\\python.exe -m scripts.sql.init_tour_group_inventory")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())