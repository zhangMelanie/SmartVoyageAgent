"""订单状态机服务。

核心保证：
1. 库存扣减：``UPDATE ... SET remaining = remaining - n WHERE remaining >= n``，
   由数据库行锁保证并发下不超卖；
2. 幂等：``orders.idempotency_key`` 唯一索引，重复请求返回已有订单；
   同一幂等键携带不同参数 / 用户时返回 ``IDEMPOTENCY_CONFLICT``；
3. 超时：``expires_at`` 到期后由 ``expire_overdue()`` 取消并释放库存，
   与支付 / 取消通过 ``SELECT ... FOR UPDATE`` 串行化；
4. 状态流转：CREATED → PAID → REFUNDED，CREATED → CANCELLED；
5. 审计：每次状态变更写入 ``order_events``（与订单变更同一事务）。
"""

import json
import logging
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from mysql.connector.errors import IntegrityError

from app.settings import Config
from infra.db import get_connection_with_retry
from infra.request_context import get_session_id
from domain.orders.models import (
    BIZ_TYPE_LABELS,
    REQUIRED_PARAMS,
    BizType,
    OrderStatus,
    normalize_biz_type,
)
from domain.providers.base import InventoryItem, ProviderError, UnsupportedDataSource
from domain.providers.factory import get_ticket_provider, get_trip_provider
from domain.providers.mock import MockTicketProvider, MockTripProvider
from domain.rag.tour_catalog import TOUR_GROUPS

logger = logging.getLogger(__name__)

# 订单查询对外返回的字段（不暴露自增 id 和原始请求 JSON）
_PUBLIC_COLUMNS = (
    "order_no, user_id, biz_type, resource_type, resource_id, resource_name, "
    "resource_date, quantity, unit_price, total_amount, status, inventory_managed, "
    "payment_ref, cancel_reason, expires_at, paid_at, closed_at, created_at, updated_at"
)

_RESOURCE_DATE_KEYS = ("date", "departure_date", "start_date", "pickup_date")

_TOUR_BY_NAME = {group["tour_name"]: group for group in TOUR_GROUPS}


class OrderService:
    """订单创建、支付、取消、退款与超时处理。"""

    def __init__(self, ticket_provider=None, trip_provider=None,
                 timeout_minutes: int = None):
        self.ticket_provider = ticket_provider or get_ticket_provider()
        self.trip_provider = trip_provider or get_trip_provider()
        conf = Config()
        self.timeout_minutes = timeout_minutes if timeout_minutes is not None else conf.order_timeout_minutes
        self.max_quantity = conf.order_max_quantity

    # ==================== 查询 ====================

    def _fetch_all(self, sql: str, params: list = None) -> list:
        conn = None
        cursor = None
        try:
            conn = get_connection_with_retry()
            cursor = conn.cursor(dictionary=True)
            cursor.execute(sql, params or [])
            return cursor.fetchall()
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    def _fetch_one(self, sql: str, params: list = None) -> Optional[dict]:
        rows = self._fetch_all(sql, params)
        return rows[0] if rows else None

    def _find_by_order_no(self, order_no: str) -> Optional[dict]:
        return self._public_order(self._fetch_one(
            f"SELECT {_PUBLIC_COLUMNS} FROM orders WHERE order_no = %s", [order_no]
        ))

    def _find_raw_by_idempotency_key(self, key: str) -> Optional[dict]:
        return self._fetch_one("SELECT * FROM orders WHERE idempotency_key = %s", [key])

    def _find_by_idempotency_key(self, key: str) -> Optional[dict]:
        return self._public_order(self._find_raw_by_idempotency_key(key))

    @staticmethod
    def _public_order(row: Optional[dict]) -> Optional[dict]:
        if not row:
            return None
        row = dict(row)
        for key in ("id", "idempotency_key", "request_payload"):
            row.pop(key, None)
        return row

    # ==================== 幂等校验 ====================

    @staticmethod
    def _normalize_payload(payload: dict) -> dict:
        """转成可比较的 JSON 结构（datetime/Decimal 等统一转字符串）。"""
        return json.loads(json.dumps(payload, ensure_ascii=False, default=str))

    @classmethod
    def _same_request(cls, raw: dict, biz: str, quantity: int,
                      payload: dict, user_id: str) -> bool:
        if raw.get("biz_type") != biz:
            return False
        if int(raw.get("quantity") or 0) != quantity:
            return False
        if (raw.get("user_id") or "anonymous") != (user_id or "anonymous"):
            return False
        try:
            stored = json.loads(raw.get("request_payload") or "{}")
        except (TypeError, ValueError):
            stored = {}
        return stored == cls._normalize_payload(payload)

    def _check_idempotent(self, key: str, biz: str, quantity: int,
                          payload: dict, user_id: str,
                          concurrent: bool = False) -> Optional[dict]:
        """幂等键命中时返回结果；参数不一致返回冲突；未命中返回 None。"""
        raw = self._find_raw_by_idempotency_key(key)
        if not raw:
            return None
        if not self._same_request(raw, biz, quantity, payload, user_id):
            return self._fail(
                "IDEMPOTENCY_CONFLICT",
                "该幂等键已用于另一笔参数不同的订单，请更换 idempotency_key。",
            )
        message = ("检测到幂等键并发重复提交，返回已创建的订单。"
                   if concurrent else "检测到幂等键重复提交，返回已创建的订单。")
        return {
            "ok": True,
            "order": self._public_order(raw),
            "replayed": True,
            "message": message,
        }

    # ==================== 创建订单 ====================

    def create_order(self, biz_type, quantity: int, idempotency_key: str = None,
                     user_id: str = None, timeout_minutes: int = None, **payload) -> dict:
        """创建订单并锁定库存。

        返回 dict：``{"ok": bool, "code": str, "message": str, "order": dict|None}``。
        """
        try:
            biz = normalize_biz_type(biz_type)
        except ValueError as exc:
            return self._fail("VALIDATION_ERROR", str(exc))

        try:
            quantity = int(quantity)
        except (TypeError, ValueError):
            return self._fail("VALIDATION_ERROR", "quantity 必须是正整数")
        if quantity <= 0 or quantity > self.max_quantity:
            return self._fail(
                "VALIDATION_ERROR",
                f"quantity 必须在 1～{self.max_quantity} 之间",
            )

        key = (idempotency_key or "").strip() or None
        if key and len(key) > 80:
            return self._fail("VALIDATION_ERROR", "idempotency_key 最长 80 个字符")

        # 未显式指定 user_id 时使用当前会话，实现多会话订单隔离
        user_id = (str(user_id).strip() if user_id else None) or get_session_id() or "anonymous"
        user_id = user_id[:64]

        payload = {k: v for k, v in payload.items() if v is not None}
        missing = [name for name in REQUIRED_PARAMS[biz] if not payload.get(name)]
        if missing:
            return self._fail("VALIDATION_ERROR", f"缺少参数：{', '.join(missing)}")

        # 旅游团：若传了出发日期，校验是否在团期列表中
        if biz == BizType.TOUR_GROUP.value and payload.get("date"):
            group = _TOUR_BY_NAME.get(payload.get("tour_name"))
            if group and str(payload["date"]) not in group["departure_dates"]:
                dates = "、".join(group["departure_dates"])
                return self._fail(
                    "VALIDATION_ERROR",
                    f"「{group['tour_name']}」没有 {payload['date']} 的团期，可选日期：{dates}。",
                )

        # 幂等：重复请求不再解析产品、不再扣库存
        if key:
            replayed = self._check_idempotent(key, biz, quantity, payload, user_id)
            if replayed is not None:
                return replayed

        try:
            item = self._resolve_item(biz, payload)
        except ProviderError as exc:
            return self._fail("ERROR", str(exc))
        except Exception as exc:  # noqa: BLE001 - 数据源异常统一返回
            logger.exception("解析产品失败")
            return self._fail("ERROR", f"解析产品失败：{exc}")

        if item is None:
            return self._fail("NOT_FOUND", f"未找到可预订的{BIZ_TYPE_LABELS[biz]}，请先查询并确认参数。")

        if item.available is not None and item.available < quantity:
            return {
                "ok": False,
                "code": "OUT_OF_STOCK",
                "message": f"库存不足：当前仅剩 {item.available} 个。",
                "available": item.available,
            }

        minutes = self.timeout_minutes if timeout_minutes is None else int(timeout_minutes)
        expires_at = datetime.now() + timedelta(minutes=minutes)
        order_no = self._new_order_no()
        total_amount = (item.unit_price * quantity).quantize(Decimal("0.01"))
        resource_date = next((payload[key] for key in _RESOURCE_DATE_KEYS if payload.get(key)), None)

        conn = None
        cursor = None
        try:
            conn = get_connection_with_retry()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)

            cursor.execute(
                "INSERT INTO orders (order_no, idempotency_key, user_id, biz_type, "
                "resource_type, resource_id, resource_name, resource_date, quantity, "
                "unit_price, total_amount, status, inventory_managed, request_payload, expires_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    order_no, key, user_id, biz,
                    item.resource_type, item.resource_id, item.name, resource_date,
                    quantity, item.unit_price, total_amount, OrderStatus.CREATED.value,
                    1 if item.available is not None else 0,
                    json.dumps(payload, ensure_ascii=False, default=str),
                    expires_at,
                ),
            )

            if item.available is not None:
                if not self._provider_for(biz).reserve(conn, item, quantity):
                    conn.rollback()
                    return {
                        "ok": False,
                        "code": "OUT_OF_STOCK",
                        "message": "库存不足，下单失败（并发扣减）。",
                    }

            self._record_event(
                cursor, order_no, None, OrderStatus.CREATED.value, "CREATE",
                {"quantity": quantity, "total_amount": str(total_amount),
                 "idempotency_key_used": bool(key)},
            )
            conn.commit()
        except IntegrityError as exc:
            # 先回滚并归还连接，再查询已有订单。否则并发同键时，
            # 多个线程各自占着池连接等另一条连接，会把连接池占满。
            if cursor is not None:
                cursor.close()
                cursor = None
            if conn is not None:
                conn.rollback()
                conn.close()
                conn = None

            # 幂等键并发冲突：另一个线程已创建，返回它（或报告参数冲突）
            if key:
                replayed = self._check_idempotent(key, biz, quantity, payload, user_id, concurrent=True)
                if replayed is not None:
                    return replayed
            logger.error("订单写入冲突：%s", exc)
            return self._fail("ERROR", f"订单写入冲突：{exc}")
        except Exception as exc:  # noqa: BLE001
            if conn is not None:
                conn.rollback()
            logger.exception("创建订单失败")
            return self._fail("ERROR", f"创建订单失败：{exc}")
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

        order = self._find_by_order_no(order_no)
        return {
            "ok": True,
            "order": order,
            "message": f"订单已创建，请在 {expires_at:%Y-%m-%d %H:%M:%S} 前完成支付。",
        }

    @staticmethod
    def _new_order_no() -> str:
        return f"SV{datetime.now():%Y%m%d%H%M%S}{secrets.token_hex(4).upper()}"

    def _resolve_item(self, biz: str, payload: dict) -> Optional[InventoryItem]:
        if biz == BizType.TRAIN.value:
            return self.ticket_provider.find_train(
                payload["departure_date"], payload["train_number"], payload["seat_type"])
        if biz == BizType.FLIGHT.value:
            return self.ticket_provider.find_flight(
                payload["departure_date"], payload["flight_number"], payload["cabin_type"])
        if biz == BizType.CONCERT.value:
            return self.ticket_provider.find_concert(
                payload["start_date"], payload["artist"], payload["venue"], payload["ticket_type"])
        if biz == BizType.CAR_RENTAL.value:
            return self.trip_provider.find_car_rental(
                payload["date"], payload["car_type"],
                payload.get("company"), payload.get("car_model"))
        if biz == BizType.TOUR_GROUP.value:
            return self.trip_provider.find_tour_group(payload["tour_name"])
        if biz == BizType.INSURANCE.value:
            return self.trip_provider.find_insurance(
                payload["insurance_type"], payload.get("name"))
        raise ValueError(f"未知业务类型：{biz}")

    def _provider_for(self, biz: str):
        if biz in (BizType.TRAIN.value, BizType.FLIGHT.value, BizType.CONCERT.value):
            return self.ticket_provider
        return self.trip_provider

    # ==================== 审计事件 ====================

    @staticmethod
    def _record_event(cursor, order_no: str, from_status: Optional[str],
                      to_status: str, action: str, detail: dict = None):
        cursor.execute(
            "INSERT INTO order_events (order_no, from_status, to_status, action, detail) "
            "VALUES (%s, %s, %s, %s, %s)",
            (
                order_no, from_status, to_status, action,
                json.dumps(detail or {}, ensure_ascii=False, default=str),
            ),
        )

    def get_events(self, order_no: str) -> list:
        """返回订单的审计事件（按时间正序）。"""
        try:
            rows = self._fetch_all(
                "SELECT action, from_status, to_status, detail, created_at "
                "FROM order_events WHERE order_no = %s ORDER BY id ASC",
                [order_no],
            )
        except Exception as exc:  # noqa: BLE001 - 未迁移的旧库不影响订单查询
            logger.warning("读取订单事件失败：%s", exc)
            return []
        events = []
        for row in rows:
            item = dict(row)
            if hasattr(item.get("created_at"), "strftime"):
                item["created_at"] = item["created_at"].strftime("%Y-%m-%d %H:%M:%S")
            try:
                item["detail"] = json.loads(item.get("detail") or "{}")
            except (TypeError, ValueError):
                item["detail"] = {}
            events.append(item)
        return events

    # ==================== 状态流转 ====================

    def pay_order(self, order_no: str, payment_ref: str = None) -> dict:
        return self._transition(
            order_no, OrderStatus.PAID, allowed_from={OrderStatus.CREATED},
            payment_ref=payment_ref, check_expiry=True,
            success_message="支付成功（模拟支付），订单状态已更新为 PAID。",
        )

    def cancel_order(self, order_no: str, reason: str = None) -> dict:
        return self._transition(
            order_no, OrderStatus.CANCELLED, allowed_from={OrderStatus.CREATED},
            reason=reason or "USER_CANCELLED",
            success_message="订单已取消，库存已释放。",
        )

    def refund_order(self, order_no: str, reason: str = None) -> dict:
        return self._transition(
            order_no, OrderStatus.REFUNDED, allowed_from={OrderStatus.PAID},
            reason=reason or "USER_REFUND",
            success_message="退款成功（模拟），库存已释放。",
        )

    def _transition(self, order_no: str, target: OrderStatus, allowed_from: set,
                    reason: str = None, payment_ref: str = None,
                    check_expiry: bool = False, success_message: str = "") -> dict:
        if not order_no:
            return self._fail("VALIDATION_ERROR", "order_no 不能为空")

        conn = None
        cursor = None
        expired = False
        try:
            conn = get_connection_with_retry()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM orders WHERE order_no = %s FOR UPDATE", [order_no])
            row = cursor.fetchone()

            if not row:
                conn.rollback()
                return self._fail("NOT_FOUND", f"订单 {order_no} 不存在。")

            current = OrderStatus(row["status"])
            if current == target:
                conn.rollback()
                return {
                    "ok": True,
                    "order": self._public_order(row),
                    "replayed": True,
                    "message": f"订单已是 {target.value} 状态，操作幂等返回。",
                }

            if current == OrderStatus.CREATED and check_expiry and row["expires_at"] <= datetime.now():
                self._close_locked(conn, cursor, row, OrderStatus.CANCELLED, "TIMEOUT",
                                   action="EXPIRE")
                conn.commit()
                expired = True
            elif current not in allowed_from:
                conn.rollback()
                return {
                    "ok": False,
                    "code": "INVALID_STATE",
                    "message": f"订单当前状态为 {current.value}，不能变更为 {target.value}。",
                    "order": self._public_order(row),
                }
            else:
                if target == OrderStatus.PAID:
                    cursor.execute(
                        "UPDATE orders SET status = %s, paid_at = NOW(), payment_ref = %s "
                        "WHERE order_no = %s",
                        (target.value, payment_ref, order_no),
                    )
                    self._record_event(
                        cursor, order_no, current.value, target.value, "PAY",
                        {"payment_ref": payment_ref},
                    )
                else:
                    action = "REFUND" if target == OrderStatus.REFUNDED else "CANCEL"
                    self._close_locked(conn, cursor, row, target, reason, action=action)
                conn.commit()
        except Exception as exc:  # noqa: BLE001
            if conn is not None:
                conn.rollback()
            logger.exception("订单状态流转失败")
            return self._fail("ERROR", f"订单状态流转失败：{exc}")
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

        order = self._find_by_order_no(order_no)
        if expired:
            return {
                "ok": False,
                "code": "EXPIRED",
                "message": "订单已超时取消，库存已释放。",
                "order": order,
            }
        return {"ok": True, "order": order, "message": success_message}

    def _close_locked(self, conn, cursor, row: dict, target: OrderStatus,
                      reason: str, action: str):
        """在已有事务内关闭订单、记录审计并释放库存（调用方负责 commit）。"""
        cursor.execute(
            "UPDATE orders SET status = %s, closed_at = NOW(), cancel_reason = %s "
            "WHERE order_no = %s",
            (target.value, reason, row["order_no"]),
        )
        self._record_event(
            cursor, row["order_no"], row.get("status"), target.value, action,
            {"reason": reason},
        )
        if row.get("inventory_managed"):
            item = InventoryItem(
                resource_type=row["resource_type"],
                resource_id=row["resource_id"],
                name=row["resource_name"],
                unit_price=row["unit_price"],
                available=None,
            )
            provider = self._provider_for(row["biz_type"])
            try:
                provider.release(conn, item, int(row["quantity"]))
            except UnsupportedDataSource:
                # 订单创建时可能还是 mock，后来切到了 real；库存仍在本地表里，
                # 用 mock Provider 兜底释放，避免切换数据源导致库存泄漏。
                logger.warning("当前数据源不支持释放，回退到 mock 释放订单库存：%s",
                               row["order_no"])
                fallback = (MockTicketProvider()
                            if row["biz_type"] in (BizType.TRAIN.value,
                                                   BizType.FLIGHT.value,
                                                   BizType.CONCERT.value)
                            else MockTripProvider())
                fallback.release(conn, item, int(row["quantity"]))

    # ==================== 超时取消 ====================

    def expire_overdue(self, limit: int = 100) -> int:
        """扫描并取消超时未支付订单，返回取消数量。"""
        rows = self._fetch_all(
            "SELECT order_no FROM orders WHERE status = %s AND expires_at <= NOW() "
            "ORDER BY expires_at ASC LIMIT %s",
            [OrderStatus.CREATED.value, int(limit)],
        )
        cancelled = 0
        for row in rows:
            if self._expire_one(row["order_no"]):
                cancelled += 1
        if cancelled:
            logger.info("超时取消订单 %s 笔", cancelled)
        return cancelled

    def _expire_one(self, order_no: str) -> bool:
        conn = None
        cursor = None
        try:
            conn = get_connection_with_retry()
            conn.start_transaction()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM orders WHERE order_no = %s FOR UPDATE", [order_no])
            row = cursor.fetchone()

            if (not row or row["status"] != OrderStatus.CREATED.value
                    or row["expires_at"] > datetime.now()):
                conn.rollback()
                return False

            self._close_locked(conn, cursor, row, OrderStatus.CANCELLED, "TIMEOUT",
                               action="EXPIRE")
            conn.commit()
            return True
        except Exception:  # noqa: BLE001
            if conn is not None:
                conn.rollback()
            logger.exception("取消超时订单失败：%s", order_no)
            return False
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    # ==================== 查询接口 ====================

    def query_order(self, order_no: str) -> dict:
        if not order_no:
            return self._fail("VALIDATION_ERROR", "order_no 不能为空")
        # 查询时顺带处理本单超时，保证用户看到的是最新状态
        self._expire_one(order_no)
        order = self._find_by_order_no(order_no)
        if not order:
            return self._fail("NOT_FOUND", f"订单 {order_no} 不存在。")
        return {
            "ok": True,
            "order": order,
            "events": self.get_events(order_no),
            "message": "订单查询成功。",
        }

    def list_orders(self, user_id: str = None, status: str = None, limit: int = 20) -> dict:
        sql = f"SELECT {_PUBLIC_COLUMNS} FROM orders WHERE 1=1"
        params = []
        if user_id:
            sql += " AND user_id = %s"
            params.append(user_id)
        if status:
            try:
                status = OrderStatus(status).value
            except ValueError:
                return self._fail("VALIDATION_ERROR", f"未知订单状态：{status}")
            sql += " AND status = %s"
            params.append(status)
        sql += " ORDER BY id DESC LIMIT %s"
        params.append(max(1, min(int(limit), 100)))
        return {"ok": True, "orders": self._fetch_all(sql, params), "message": "订单列表查询成功。"}

    @staticmethod
    def _fail(code: str, message: str) -> dict:
        return {"ok": False, "code": code, "message": message}
