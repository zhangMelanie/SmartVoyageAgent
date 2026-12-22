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

from infra.db import get_connection  # noqa: E402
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

    # ==================== 幂等冲突 / 审计 / 竞态 ====================

    def test_idempotency_key_conflict_on_different_payload(self):
        first = self._create_train(quantity=1, key="conflict-key")
        self.assertTrue(first["ok"], first)
        self.assertEqual(self._train_stock(), 9)

        # 同 key、不同数量：拒绝并返回冲突，不能返回第一笔订单
        second = self._create_train(quantity=2, key="conflict-key")
        self.assertFalse(second["ok"])
        self.assertEqual(second["code"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(self._train_stock(), 9)
        self.assertEqual(self._order_count(), 1)

        # 同 key、同参数、不同用户：同样视为冲突，避免跨会话泄露订单
        third = self.service.create_order(
            "train", 1, idempotency_key="conflict-key", user_id=self.user_id + "-other",
            departure_date=TEST_DATE, train_number=self.train_number, seat_type=TEST_SEAT,
        )
        self.assertFalse(third["ok"])
        self.assertEqual(third["code"], "IDEMPOTENCY_CONFLICT")

        # 完全相同的请求仍然幂等返回
        replay = self._create_train(quantity=1, key="conflict-key")
        self.assertTrue(replay["ok"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["order"]["order_no"], first["order"]["order_no"])

    def test_audit_events_lifecycle(self):
        created = self._create_train(quantity=1, key="audit-1")
        order_no = created["order"]["order_no"]
        paid = self.service.pay_order(order_no, payment_ref="AUDIT-PAY-1")
        self.assertTrue(paid["ok"])
        refunded = self.service.refund_order(order_no, reason="行程变更")
        self.assertTrue(refunded["ok"])

        result = self.service.query_order(order_no)
        events = result["events"]
        self.assertEqual([event["action"] for event in events], ["CREATE", "PAY", "REFUND"])
        self.assertEqual(events[0]["from_status"], None)
        self.assertEqual(events[0]["to_status"], "CREATED")
        self.assertEqual(events[1]["from_status"], "CREATED")
        self.assertEqual(events[1]["to_status"], "PAID")
        self.assertEqual(events[1]["detail"]["payment_ref"], "AUDIT-PAY-1")
        self.assertEqual(events[2]["to_status"], "REFUNDED")
        self.assertEqual(events[2]["detail"]["reason"], "行程变更")

    def test_tour_invalid_departure_date_rejected(self):
        result = self.service.create_order(
            "tour_group", 1, idempotency_key="bad-tour-date", user_id=self.user_id,
            date="2099-01-02", tour_name="云南丽江大理双飞6日游",
        )
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "VALIDATION_ERROR")
        self.assertEqual(self._order_count(), 0)

    def test_list_orders_filters_by_user_and_status(self):
        first = self._create_train(quantity=1, key="list-1")
        second = self._create_train(quantity=1, key="list-2")
        self.service.pay_order(second["order"]["order_no"])

        all_orders = self.service.list_orders(user_id=self.user_id)
        self.assertTrue(all_orders["ok"])
        self.assertEqual(len(all_orders["orders"]), 2)

        paid_orders = self.service.list_orders(user_id=self.user_id, status="PAID")
        self.assertEqual(len(paid_orders["orders"]), 1)
        self.assertEqual(paid_orders["orders"][0]["order_no"], second["order"]["order_no"])

        other = self.service.list_orders(user_id=self.user_id + "-none")
        self.assertEqual(other["orders"], [])
        self.assertTrue(first["ok"])

    def test_concurrent_pay_cancel_expire_only_one_transition(self):
        created = self._create_train(quantity=1, key="race-expired", timeout_minutes=-1)
        order_no = created["order"]["order_no"]
        self.assertTrue(created["ok"], created)

        def do_pay(_):
            return self.service.pay_order(order_no)

        def do_cancel(_):
            return self.service.cancel_order(order_no)

        def do_expire(_):
            return self.service.expire_overdue()

        with ThreadPoolExecutor(max_workers=16) as executor:
            futures = []
            for i in range(5):
                futures.append(executor.submit(do_pay, i))
                futures.append(executor.submit(do_cancel, i))
            for i in range(4):
                futures.append(executor.submit(do_expire, i))
            results = [future.result() for future in futures]

        final = self.service.query_order(order_no)
        self.assertEqual(final["order"]["status"], "CANCELLED")
        self.assertEqual(self._train_stock(), 10, "库存只应释放一次")
        actions = [event["action"] for event in final["events"]]
        self.assertEqual(actions.count("CREATE"), 1)
        close_events = [a for a in actions if a in ("CANCEL", "EXPIRE")]
        self.assertEqual(len(close_events), 1, f"不应重复关闭/释放：{actions}")
        self.assertNotIn("PAY", actions)
        self.assertTrue(len(results) == 14)

    def test_concurrent_duplicate_idempotency_with_different_payload(self):
        def place(quantity):
            return self.service.create_order(
                "train", quantity, idempotency_key="mixed-key",
                user_id=self.user_id, departure_date=TEST_DATE,
                train_number=self.train_number, seat_type=TEST_SEAT,
            )

        with ThreadPoolExecutor(max_workers=10) as executor:
            results = list(executor.map(place, [1, 2, 1, 2, 1, 2, 1, 2, 1, 2]))

        successes = [r for r in results if r["ok"]]
        conflicts = [r for r in results if r.get("code") == "IDEMPOTENCY_CONFLICT"]
        self.assertTrue(successes, results)
        self.assertTrue(conflicts, results)
        # 只有一种参数能成功，且库存只扣一次
        self.assertEqual(len({r["order"]["order_no"] for r in successes}), 1)
        self.assertEqual(self._train_stock(), 9)
        self.assertEqual(self._order_count(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)