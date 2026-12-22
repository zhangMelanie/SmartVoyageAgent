"""MySQL 模拟数据源实现（当前默认）。

查询逻辑与旧版 MCP Service 保持一致，只是把 SQL 从 Agent/MCP 层
下沉到 Provider，便于以后替换成真实业务 API。
"""

import logging
from decimal import Decimal
from typing import Any, Optional

from app.config import get_connection_with_retry
from infra.observability import trace_span
from domain.providers.base import InventoryItem

logger = logging.getLogger(__name__)


# 资源表 -> (库存字段, 主键字段)
# 只允许这里登记过的表参与 SQL 拼接，避免把表名/字段名暴露给外部输入
STOCK_RESOURCES = {
    "train_tickets": ("remaining_seats", "id"),
    "flight_tickets": ("remaining_seats", "id"),
    "concert_tickets": ("remaining_seats", "id"),
    "car_rentals": ("total_available", "id"),
    "tour_group_inventory": ("remaining_seats", "tour_id"),
}


class _SqlProvider:
    """共享的连接与库存操作。"""

    def _fetch_all(self, sql: str, params: list = None) -> list:
        conn = None
        cursor = None
        try:
            with trace_span("provider.query", component="provider", kind="db",
                            attributes={"sql": " ".join(sql.split())[:200],
                                        "params_count": len(params or [])}) as span:
                conn = get_connection_with_retry()
                cursor = conn.cursor(dictionary=True)
                cursor.execute(sql, params or [])
                rows = cursor.fetchall()
                span.set_attribute("row_count", len(rows))
                return rows
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    def _fetch_one(self, sql: str, params: list = None) -> Optional[dict]:
        rows = self._fetch_all(sql, params)
        return rows[0] if rows else None

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool:
        """条件更新扣库存：remaining >= n 才会更新成功（乐观锁）。"""
        resource = STOCK_RESOURCES.get(item.resource_type)
        if resource is None:  # 保险等无库存资源
            return True

        column, primary_key = resource
        cursor = conn.cursor()
        try:
            with trace_span("provider.reserve", component="provider", kind="db",
                            attributes={"resource": item.resource_type,
                                        "resource_id": item.resource_id,
                                        "quantity": quantity}) as span:
                cursor.execute(
                    f"UPDATE {item.resource_type} SET {column} = {column} - %s "
                    f"WHERE {primary_key} = %s AND {column} >= %s",
                    (quantity, item.resource_id, quantity),
                )
                ok = cursor.rowcount == 1
                span.set_attribute("reserved", ok)
                return ok
        finally:
            cursor.close()

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None:
        """取消/退款时把库存加回去。"""
        resource = STOCK_RESOURCES.get(item.resource_type)
        if resource is None:
            return

        column, primary_key = resource
        cursor = conn.cursor()
        try:
            with trace_span("provider.release", component="provider", kind="db",
                            attributes={"resource": item.resource_type,
                                        "resource_id": item.resource_id,
                                        "quantity": quantity}) as span:
                cursor.execute(
                    f"UPDATE {item.resource_type} SET {column} = {column} + %s "
                    f"WHERE {primary_key} = %s",
                    (quantity, item.resource_id),
                )
                span.set_attribute("released_rows", cursor.rowcount)
        finally:
            cursor.close()


class MockTicketProvider(_SqlProvider):
    """MySQL 版票务数据源。"""

    def query_train(self, departure_city: str, arrival_city: str,
                    date: str, seat_type: str = None) -> list:
        sql = ("SELECT id, departure_city, arrival_city, departure_time, arrival_time, "
               "train_number, seat_type, price, remaining_seats FROM train_tickets "
               "WHERE departure_city = %s AND arrival_city = %s AND DATE(departure_time) = %s")
        params = [departure_city, arrival_city, date]
        if seat_type:
            sql += " AND seat_type = %s"
            params.append(seat_type)
        return self._fetch_all(sql, params)

    def query_flight(self, departure_city: str, arrival_city: str,
                     date: str, cabin_type: str = None) -> list:
        sql = ("SELECT id, departure_city, arrival_city, departure_time, arrival_time, "
               "flight_number, cabin_type, price, remaining_seats FROM flight_tickets "
               "WHERE departure_city = %s AND arrival_city = %s AND DATE(departure_time) = %s")
        params = [departure_city, arrival_city, date]
        if cabin_type:
            sql += " AND cabin_type = %s"
            params.append(cabin_type)
        return self._fetch_all(sql, params)

    def query_concert(self, city: str, artist: str,
                      date: str, ticket_type: str = None) -> list:
        sql = ("SELECT id, artist, city, venue, start_time, end_time, "
               "ticket_type, price, remaining_seats FROM concert_tickets "
               "WHERE city = %s AND artist = %s AND DATE(start_time) = %s")
        params = [city, artist, date]
        if ticket_type:
            sql += " AND ticket_type = %s"
            params.append(ticket_type)
        return self._fetch_all(sql, params)

    def find_train(self, departure_date: str, train_number: str,
                   seat_type: str) -> Optional[InventoryItem]:
        row = self._fetch_one(
            "SELECT id, departure_city, arrival_city, train_number, seat_type, price, "
            "remaining_seats, departure_time FROM train_tickets "
            "WHERE DATE(departure_time) = %s AND train_number = %s AND seat_type = %s "
            "ORDER BY id LIMIT 1",
            [departure_date, train_number, seat_type],
        )
        if not row:
            return None
        return InventoryItem(
            resource_type="train_tickets",
            resource_id=str(row["id"]),
            name=f"{row['train_number']} {row['seat_type']}（{row['departure_city']}→{row['arrival_city']}）",
            unit_price=Decimal(str(row["price"])),
            available=int(row["remaining_seats"]),
            attributes={"date": departure_date, "departure_time": row["departure_time"]},
        )

    def find_flight(self, departure_date: str, flight_number: str,
                    cabin_type: str) -> Optional[InventoryItem]:
        row = self._fetch_one(
            "SELECT id, departure_city, arrival_city, flight_number, cabin_type, price, "
            "remaining_seats, departure_time FROM flight_tickets "
            "WHERE DATE(departure_time) = %s AND flight_number = %s AND cabin_type = %s "
            "ORDER BY id LIMIT 1",
            [departure_date, flight_number, cabin_type],
        )
        if not row:
            return None
        return InventoryItem(
            resource_type="flight_tickets",
            resource_id=str(row["id"]),
            name=f"{row['flight_number']} {row['cabin_type']}（{row['departure_city']}→{row['arrival_city']}）",
            unit_price=Decimal(str(row["price"])),
            available=int(row["remaining_seats"]),
            attributes={"date": departure_date, "departure_time": row["departure_time"]},
        )

    def find_concert(self, start_date: str, artist: str, venue: str,
                     ticket_type: str) -> Optional[InventoryItem]:
        row = self._fetch_one(
            "SELECT id, artist, city, venue, start_time, ticket_type, price, remaining_seats "
            "FROM concert_tickets "
            "WHERE DATE(start_time) = %s AND artist = %s AND venue = %s AND ticket_type = %s "
            "ORDER BY id LIMIT 1",
            [start_date, artist, venue, ticket_type],
        )
        if not row:
            return None
        return InventoryItem(
            resource_type="concert_tickets",
            resource_id=str(row["id"]),
            name=f"{row['artist']} {row['ticket_type']}（{row['venue']}）",
            unit_price=Decimal(str(row["price"])),
            available=int(row["remaining_seats"]),
            attributes={"date": start_date, "start_time": row["start_time"]},
        )


class MockTripProvider(_SqlProvider):
    """MySQL 版行程数据源（租车 / 保险 / 旅游团库存）。"""

    def query_car_rental(self, pickup_city: str, return_city: str,
                         date: str, car_type: str = None) -> list:
        sql = ("SELECT id, company, pickup_city, return_city, pickup_date, car_type, "
               "car_model, price_per_day, total_available, transmission, seats, deposit "
               "FROM car_rentals "
               "WHERE pickup_city = %s AND return_city = %s AND pickup_date = %s")
        params = [pickup_city, return_city, date]
        if car_type:
            sql += " AND car_type = %s"
            params.append(car_type)
        return self._fetch_all(sql, params)

    def query_insurance(self, insurance_type: str = None) -> list:
        sql = ("SELECT id, insurance_type, name, company, coverage, price, "
               "duration_days, max_coverage, medical_coverage, baggage_coverage, flight_delay "
               "FROM insurances")
        params = []
        if insurance_type:
            sql += " WHERE insurance_type = %s"
            params.append(insurance_type)
        return self._fetch_all(sql, params)

    def find_car_rental(self, date: str, car_type: str,
                        company: str = None, car_model: str = None) -> Optional[InventoryItem]:
        sql = ("SELECT id, company, pickup_city, return_city, pickup_date, car_type, "
               "car_model, price_per_day, total_available FROM car_rentals "
               "WHERE pickup_date = %s AND car_type = %s")
        params = [date, car_type]
        if company:
            sql += " AND company = %s"
            params.append(company)
        if car_model:
            sql += " AND car_model = %s"
            params.append(car_model)
        # 优先有库存的，再按价格从低到高，保证同一请求结果稳定
        sql += " ORDER BY (total_available > 0) DESC, price_per_day ASC, id ASC LIMIT 1"

        row = self._fetch_one(sql, params)
        if not row:
            return None
        return InventoryItem(
            resource_type="car_rentals",
            resource_id=str(row["id"]),
            name=f"{row['company']} {row['car_model']}（{row['car_type']}）",
            unit_price=Decimal(str(row["price_per_day"])),
            available=int(row["total_available"]),
            attributes={
                "date": date,
                "pickup_city": row["pickup_city"],
                "return_city": row["return_city"],
            },
        )

    def find_insurance(self, insurance_type: str,
                       name: str = None) -> Optional[InventoryItem]:
        base_sql = ("SELECT id, insurance_type, name, company, price FROM insurances "
                    "WHERE insurance_type = %s")
        row = None
        if name:
            # 优先精确匹配产品名；LLM 传了不完整的名称时回退到类型匹配
            row = self._fetch_one(
                base_sql + " AND name = %s ORDER BY price ASC, id ASC LIMIT 1",
                [insurance_type, name],
            )
        if not row:
            row = self._fetch_one(
                base_sql + " ORDER BY price ASC, id ASC LIMIT 1", [insurance_type]
            )
        if not row:
            return None
        return InventoryItem(
            resource_type="insurances",  # 不在 STOCK_RESOURCES 中，无库存扣减
            resource_id=str(row["id"]),
            name=f"{row['name']}（{row['company']}）",
            unit_price=Decimal(str(row["price"])),
            available=None,
            attributes={"insurance_type": insurance_type},
        )

    def find_tour_group(self, tour_name: str) -> Optional[InventoryItem]:
        row = self._fetch_one(
            "SELECT tour_id, tour_name, price, total_seats, remaining_seats "
            "FROM tour_group_inventory WHERE tour_name = %s ORDER BY tour_id LIMIT 1",
            [tour_name],
        )
        if not row:
            return None
        return InventoryItem(
            resource_type="tour_group_inventory",
            resource_id=str(row["tour_id"]),
            name=row["tour_name"],
            unit_price=Decimal(str(row["price"])),
            available=int(row["remaining_seats"]),
            attributes={"tour_id": row["tour_id"]},
        )