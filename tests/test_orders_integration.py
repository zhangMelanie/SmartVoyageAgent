"""订单状态机集成测试（需要 MySQL）。

覆盖路线图 4.6 的验收项：
- 库存乐观锁：100 并发下单，库存 10，最终成功 10 单；
- 幂等键：同一请求重复提交不重复扣库存；
- 支付 / 取消 / 退款状态流转；
- 超时未支付自动取消并释放库存。

测试使用独立的测试车次和测试旅游团，结束后清理，不影响业务数据。
运行：
    .venv\\Scripts\\python.exe -m unittest tests.test_orders_integration -v
"""

import os
import sys
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import get_connection  # noqa: E402
from domain.orders.service import OrderService  # noqa: E402


TEST_DATE = "2099-01-02"
TEST_SEAT = "测试座"


class TestOrderStateMachine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("SHOW TABLES LIKE 'orders'")
            if not cursor.fetchone():
                raise unittest.SkipTest("orders 表不存在，请先运行 scripts/sql/migrate_orders.py")
            cursor.execute("SHOW TABLES LIKE 'tour_group_inventory'")
            if not cursor.fetchone():
                raise unittest.SkipTest("tour_group_inventory 不存在，请先运行迁移脚本")
            cursor.close()
            conn.close()
        except unittest.SkipTest:
            raise
        except Exception as exc:  # noqa: BLE001
            raise unittest.SkipTest(f"MySQL 不可用：{exc}")

        cls.service = OrderService()

    def setUp(self):
        suffix = uuid.uuid4().hex[:10]
        self.train_number = f"T{suffix}"
        self.tour_id = f"ZZ{suffix[:8]}"
        self.tour_name = f"测试旅游团{suffix}"
        self.user_id = f"test-order-{suffix}"

        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            "INSERT INTO train_tickets (departure_city, arrival_city, departure_time, "
            "arrival_time, train_number, seat_type, total_seats, remaining_seats, price) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            ("测试出发", "测试到达", f"{TEST_DATE} 08:00:00", f"{TEST_DATE} 12:00:00",
             self.train_number, TEST_SEAT, 10, 10, 100.00),
        )
        self.train_id = cursor.lastrowid
        cursor.execute(
            "INSERT INTO tour_group_inventory "
            "(tour_id, tour_name, price, total_seats, remaining_seats) "
            "VALUES (%s, %s, %s, %s, %s)",
            (self.tour_id, self.tour_name, 500.00, 5, 5),
        )
        cursor.execute("SELECT insurance_type, name FROM insurances ORDER BY id LIMIT 1")
        insurance = cursor.fetchone()
        self.insurance_type = insurance["insurance_type"] if insurance else None
        self.insurance_name = insurance["name"] if insurance else None
        conn.commit()
        cursor.close()
        conn.close()

    def tearDown(self):
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("DELETE FROM orders WHERE user_id = %s", (self.user_id,))
            cursor.execute("DELETE FROM train_tickets WHERE id = %s", (self.train_id,))
            cursor.execute("DELETE FROM tour_group_inventory WHERE tour_id = %s", (self.tour_id,))
            conn.commit()
        finally:
            cursor.close()
            conn.close()

    # ==================== 辅助方法 ====================

    def _create_train(self, quantity: int = 1, key: str = None,
                      timeout_minutes: int = None) -> dict:
        return self.service.create_order(
            "train", quantity, idempotency_key=key, user_id=self.user_id,
            timeout_minutes=timeout_minutes,
            departure_date=TEST_DATE, train_number=self.train_number, seat_type=TEST_SEAT,
        )

    def _train_stock(self) -> int:
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT remaining_seats FROM train_tickets WHERE id = %s",
                           (self.train_id,))
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            conn.close()

    def _tour_stock(self) -> int:
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT remaining_seats FROM tour_group_inventory WHERE tour_id = %s",
                           (self.tour_id,))
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            conn.close()

    def _order_count(self) -> int:
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT COUNT(*) FROM orders WHERE user_id = %s", (self.user_id,))
            return cursor.fetchone()[0]
        finally:
            cursor.close()
            conn.close()

    # ==================== 用例 ====================

    def test_idempotency_key_prevents_double_deduction(self):
        first = self._create_train(quantity=1, key="idem-1")
        self.assertTrue(first["ok"], first)
        self.assertEqual(self._train_stock(), 9)

        second = self._create_train(quantity=1, key="idem-1")
        self.assertTrue(second["ok"])
        self.assertTrue(second["replayed"])
        self.assertEqual(second["order"]["order_no"], first["order"]["order_no"])
        self.assertEqual(self._train_stock(), 9)
        self.assertEqual(self._order_count(), 1)

    def test_concurrent_same_idempotency_key_creates_one_order(self):
        def place(_):
            return self._create_train(quantity=1, key="same-key")

        with ThreadPoolExecutor(max_workers=20) as executor:
            results = list(executor.map(place, range(20)))

        self.assertTrue(all(r["ok"] for r in results), results)
        order_numbers = {r["order"]["order_no"] for r in results}
        self.assertEqual(len(order_numbers), 1)
        self.assertEqual(self._train_stock(), 9)
        self.assertEqual(self._order_count(), 1)

    def test_concurrent_100_orders_do_not_oversell(self):
        def place(index):
            return self.service.create_order(
                "train", 1, idempotency_key=f"conc-{index}-{uuid.uuid4().hex[:6]}",
                user_id=self.user_id, departure_date=TEST_DATE,
                train_number=self.train_number, seat_type=TEST_SEAT,
            )

        with ThreadPoolExecutor(max_workers=100) as executor:
            results = list(executor.map(place, range(100)))

        successes = [r for r in results if r["ok"]]
        out_of_stock = [r for r in results if r.get("code") == "OUT_OF_STOCK"]
        errors = [r for r in results if not r["ok"] and r.get("code") not in ("OUT_OF_STOCK",)]

        self.assertEqual(len(successes), 10, f"成功数异常: {len(successes)}, 错误: {errors[:3]}")
        self.assertEqual(len(out_of_stock), 90)
        self.assertEqual(self._train_stock(), 0)
        self.assertEqual(self._order_count(), 10)

    def test_timeout_cancel_restores_stock(self):
        created = self._create_train(quantity=1, key="timeout", timeout_minutes=-1)
        self.assertTrue(created["ok"], created)
        self.assertEqual(self._train_stock(), 9)

        self.assertGreaterEqual(self.service.expire_overdue(), 1)

        order = self.service.query_order(created["order"]["order_no"])["order"]
        self.assertEqual(order["status"], "CANCELLED")
        self.assertEqual(order["cancel_reason"], "TIMEOUT")
        self.assertEqual(self._train_stock(), 10)

    def test_pay_then_refund_restores_stock(self):
        created = self._create_train(quantity=2, key="pay-refund")
        order_no = created["order"]["order_no"]
        self.assertEqual(self._train_stock(), 8)

        paid = self.service.pay_order(order_no, payment_ref="MOCK-001")
        self.assertTrue(paid["ok"])
        self.assertEqual(paid["order"]["status"], "PAID")

        refunded = self.service.refund_order(order_no)
        self.assertTrue(refunded["ok"])
        self.assertEqual(refunded["order"]["status"], "REFUNDED")
        self.assertEqual(self._train_stock(), 10)

        replayed = self.service.refund_order(order_no)
        self.assertTrue(replayed["ok"])
        self.assertTrue(replayed["replayed"])
        self.assertEqual(self._train_stock(), 10)

    def test_cancel_unpaid_and_reject_cancel_after_pay(self):
        first = self._create_train(quantity=3, key="cancel-1")
        cancelled = self.service.cancel_order(first["order"]["order_no"])
        self.assertTrue(cancelled["ok"])
        self.assertEqual(cancelled["order"]["status"], "CANCELLED")
        self.assertEqual(self._train_stock(), 10)

        second = self._create_train(quantity=1, key="cancel-2")
        self.service.pay_order(second["order"]["order_no"])
        invalid = self.service.cancel_order(second["order"]["order_no"])
        self.assertFalse(invalid["ok"])
        self.assertEqual(invalid["code"], "INVALID_STATE")
        self.assertEqual(self._train_stock(), 9)

        self.service.refund_order(second["order"]["order_no"])
        self.assertEqual(self._train_stock(), 10)

    def test_pay_expired_order_returns_expired(self):
        created = self._create_train(quantity=1, key="pay-expired", timeout_minutes=-1)
        paid = self.service.pay_order(created["order"]["order_no"])
        self.assertFalse(paid["ok"])
        self.assertEqual(paid["code"], "EXPIRED")
        self.assertEqual(paid["order"]["status"], "CANCELLED")
        self.assertEqual(self._train_stock(), 10)

    def test_out_of_stock_returns_error_without_order(self):
        result = self._create_train(quantity=11, key="oversell")
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "OUT_OF_STOCK")
        self.assertEqual(self._train_stock(), 10)
        self.assertEqual(self._order_count(), 0)

    def test_tour_group_order_and_cancel(self):
        created = self.service.create_order(
            "tour_group", 2, idempotency_key="tour-1", user_id=self.user_id,
            date=TEST_DATE, tour_name=self.tour_name,
        )
        self.assertTrue(created["ok"], created)
        self.assertEqual(created["order"]["resource_type"], "tour_group_inventory")
        self.assertEqual(self._tour_stock(), 3)

        cancelled = self.service.cancel_order(created["order"]["order_no"])
        self.assertTrue(cancelled["ok"])
        self.assertEqual(self._tour_stock(), 5)

    def test_insurance_order_has_no_inventory_deduction(self):
        if not self.insurance_type:
            self.skipTest("insurances 表没有数据")
        created = self.service.create_order(
            "insurance", 1, idempotency_key="insurance-1", user_id=self.user_id,
            date=TEST_DATE, insurance_type=self.insurance_type, name=self.insurance_name,
        )
        self.assertTrue(created["ok"], created)
        self.assertEqual(created["order"]["inventory_managed"], 0)
        self.assertEqual(created["order"]["status"], "CREATED")

        cancelled = self.service.cancel_order(created["order"]["order_no"])
        self.assertTrue(cancelled["ok"])
        self.assertEqual(cancelled["order"]["status"], "CANCELLED")


if __name__ == "__main__":
    unittest.main(verbosity=2)