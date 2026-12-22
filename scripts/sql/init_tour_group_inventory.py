"""把旅游团库存同步到 MySQL（订单事务扣减用）。

用法：
    .venv\\Scripts\\python.exe -m scripts.sql.init_tour_group_inventory

行为：
- 首次运行：从 ``domain/rag/tour_catalog.py`` 插入 21 条库存；
- 重复运行：只更新团名/价格/总名额，不重置 ``remaining_seats``，
  避免把已经下单扣掉的库存覆盖回去。

RAG 检索仍然走 Milvus；本表只负责「报名库存」的并发安全。
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from app.config import get_connection
from domain.rag.tour_catalog import TOUR_GROUPS


UPSERT_SQL = (
    "INSERT INTO tour_group_inventory "
    "(tour_id, tour_name, price, total_seats, remaining_seats) "
    "VALUES (%s, %s, %s, %s, %s) "
    "ON DUPLICATE KEY UPDATE "
    "tour_name = VALUES(tour_name), price = VALUES(price), "
    "total_seats = GREATEST(total_seats, VALUES(total_seats))"
)


def sync_inventory() -> int:
    rows = [
        (group["tour_id"], group["tour_name"], group["price"],
         group["total_seats"], group["remaining_seats"])
        for group in TOUR_GROUPS
    ]
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.executemany(UPSERT_SQL, rows)
        conn.commit()
        return len(rows)
    finally:
        cursor.close()
        conn.close()


def main() -> int:
    try:
        count = sync_inventory()
    except Exception as exc:  # noqa: BLE001
        print(f"同步失败：{exc}")
        print("请先执行：.venv\\Scripts\\python.exe -m scripts.sql.migrate_orders")
        return 1
    print(f"旅游团库存同步完成：{count} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())