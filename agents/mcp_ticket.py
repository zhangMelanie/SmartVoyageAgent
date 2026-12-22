"""
票务 MCP Server
================
提供火车票 / 机票 / 演唱会票的查询与下单工具。

架构：
- 查询走 ``providers.TicketProvider``（默认 MySQL 模拟数据，DATA_SOURCE 可切换）；
- 下单走 ``orders.OrderService``：创建订单 → 条件扣库存 → 等待支付；
- 支付/取消/退款/查询由 ``order_tools`` 注册。

技术要点：
1. Provider 层统一做参数化查询，防止 SQL 注入；
2. 下单使用 ``UPDATE ... WHERE remaining_seats >= n`` 乐观锁，不超卖；
3. 幂等键 + 订单状态机，重复请求不重复扣库存。
"""

from python_a2a import FastMCP, create_fastapi_app
import os
import uvicorn

from app.logging import logger
from agents.order_tools import register_order_tools
from infra.observability import traced_tool
from infra.observability.fastapi_trace import install_trace_middleware
from domain.orders.expiry import start_expiry_worker
from domain.orders.models import BizType
from domain.orders.serializers import order_result_to_json
from domain.orders.service import OrderService
from domain.providers.base import ProviderError
from domain.providers.factory import get_ticket_provider
from infra.format import DateEncoder

import json


class TicketService:
    """票务查询与订单服务。"""

    def __init__(self, provider=None, order_service: OrderService = None):
        self.provider = provider or get_ticket_provider()
        self.order_service = order_service or OrderService(ticket_provider=self.provider)

    @staticmethod
    def _rows_to_json(rows: list, empty_message: str) -> str:
        if rows:
            return json.dumps({"status": "success", "data": rows},
                              cls=DateEncoder, ensure_ascii=False)
        return json.dumps({"status": "no_data", "message": empty_message},
                          ensure_ascii=False)

    def _query(self, method: str, empty_message: str, *args) -> str:
        try:
            rows = getattr(self.provider, method)(*args)
            return self._rows_to_json(rows, empty_message)
        except ProviderError as exc:
            logger.error("票务数据源错误: %s", exc)
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            logger.error("票务查询错误: %s", exc)
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)

    # ==================== 查询 ====================

    @traced_tool("mcp-ticket")
    def query_train(self, departure_city: str, arrival_city: str,
                    date: str, seat_type: str = None) -> str:
        return self._query("query_train", "未找到火车票数据，请确认查询条件。",
                           departure_city, arrival_city, date, seat_type)

    @traced_tool("mcp-ticket")
    def query_flight(self, departure_city: str, arrival_city: str,
                     date: str, cabin_type: str = None) -> str:
        return self._query("query_flight", "未找到机票数据，请确认查询条件。",
                           departure_city, arrival_city, date, cabin_type)

    @traced_tool("mcp-ticket")
    def query_concert(self, city: str, artist: str,
                      date: str, ticket_type: str = None) -> str:
        return self._query("query_concert", "未找到演出票数据，请确认查询条件。",
                           city, artist, date, ticket_type)

    # ==================== 下单 ====================

    @traced_tool("mcp-ticket")
    def order_train(self, departure_date: str, train_number: str, seat_type: str,
                    number: int, idempotency_key: str = None) -> str:
        result = self.order_service.create_order(
            BizType.TRAIN, quantity=number, idempotency_key=idempotency_key,
            departure_date=departure_date, train_number=train_number, seat_type=seat_type,
        )
        return order_result_to_json(result)

    @traced_tool("mcp-ticket")
    def order_flight(self, departure_date: str, flight_number: str, cabin_type: str,
                     number: int, idempotency_key: str = None) -> str:
        result = self.order_service.create_order(
            BizType.FLIGHT, quantity=number, idempotency_key=idempotency_key,
            departure_date=departure_date, flight_number=flight_number, cabin_type=cabin_type,
        )
        return order_result_to_json(result)

    @traced_tool("mcp-ticket")
    def order_concert(self, start_date: str, artist: str, venue: str,
                      ticket_type: str, number: int, idempotency_key: str = None) -> str:
        result = self.order_service.create_order(
            BizType.CONCERT, quantity=number, idempotency_key=idempotency_key,
            start_date=start_date, artist=artist, venue=venue, ticket_type=ticket_type,
        )
        return order_result_to_json(result)

    # ==================== 订单管理（供 order_tools 调用） ====================

    @traced_tool("mcp-ticket")
    def pay_order(self, order_no: str, payment_ref: str = None) -> dict:
        return self.order_service.pay_order(order_no, payment_ref)

    @traced_tool("mcp-ticket")
    def cancel_order(self, order_no: str, reason: str = None) -> dict:
        return self.order_service.cancel_order(order_no, reason)

    @traced_tool("mcp-ticket")
    def refund_order(self, order_no: str, reason: str = None) -> dict:
        return self.order_service.refund_order(order_no, reason)

    @traced_tool("mcp-ticket")
    def query_order(self, order_no: str) -> dict:
        return self.order_service.query_order(order_no)

    @traced_tool("mcp-ticket")
    def list_orders(self, user_id: str = None, status: str = None, limit: int = 20) -> dict:
        return self.order_service.list_orders(user_id=user_id, status=status, limit=limit)


def create_ticket_mcp_server():
    ticket_mcp = FastMCP(name="TicketTools")
    service = TicketService()

    @ticket_mcp.tool(
        name="query_train",
        description="查询火车票信息，参数：departure_city(出发城市), arrival_city(到达城市), date(日期), seat_type(座位类型，可选)"
    )
    def query_train(departure_city: str, arrival_city: str, date: str, seat_type: str = None) -> str:
        return service.query_train(departure_city, arrival_city, date, seat_type)

    @ticket_mcp.tool(
        name="query_flight",
        description="查询机票信息，参数：departure_city(出发城市), arrival_city(到达城市), date(日期), cabin_type(舱位类型，可选)"
    )
    def query_flight(departure_city: str, arrival_city: str, date: str, cabin_type: str = None) -> str:
        return service.query_flight(departure_city, arrival_city, date, cabin_type)

    @ticket_mcp.tool(
        name="query_concert",
        description="查询演唱会票信息，参数：city(城市), artist(艺人), date(日期), ticket_type(票类型，可选)"
    )
    def query_concert(city: str, artist: str, date: str, ticket_type: str = None) -> str:
        return service.query_concert(city, artist, date, ticket_type)

    @ticket_mcp.tool(
        name="order_train",
        description=(
            "创建火车票订单并锁定库存。参数：departure_date(出发日期YYYY-MM-DD), "
            "train_number(车次号，如G351), seat_type(座位类型，如二等座), number(数量), "
            "idempotency_key(幂等键，可选，重试时传相同值可避免重复下单)。"
            "返回 CREATED 状态订单号和支付截止时间，需再调用 pay_order 完成支付。"
        ),
    )
    def order_train(departure_date: str, train_number: str, seat_type: str,
                    number: int, idempotency_key: str = None) -> str:
        return service.order_train(departure_date, train_number, seat_type, number, idempotency_key)

    @ticket_mcp.tool(
        name="order_flight",
        description=(
            "创建机票订单并锁定库存。参数：departure_date(出发日期YYYY-MM-DD), "
            "flight_number(航班号，如CA4116), cabin_type(舱位类型，如经济舱), number(数量), "
            "idempotency_key(幂等键，可选)。返回 CREATED 订单，需调用 pay_order 支付。"
        ),
    )
    def order_flight(departure_date: str, flight_number: str, cabin_type: str,
                     number: int, idempotency_key: str = None) -> str:
        return service.order_flight(departure_date, flight_number, cabin_type, number, idempotency_key)

    @ticket_mcp.tool(
        name="order_concert",
        description=(
            "创建演出票订单并锁定库存。参数：start_date(演出日期YYYY-MM-DD), "
            "artist(艺人), venue(场馆，需与查询结果一致), ticket_type(票档，如VIP), number(数量), "
            "idempotency_key(幂等键，可选)。返回 CREATED 订单，需调用 pay_order 支付。"
        ),
    )
    def order_concert(start_date: str, artist: str, venue: str, ticket_type: str,
                      number: int, idempotency_key: str = None) -> str:
        return service.order_concert(start_date, artist, venue, ticket_type, number, idempotency_key)

    register_order_tools(ticket_mcp, service)

    logger.info("=== 票务MCP服务器信息 ===")
    logger.info(f"名称: {ticket_mcp.name}")

    try:
        start_expiry_worker()
        print("服务器已启动，请访问 http://127.0.0.1:8001/mcp")
        ticket_mcp_server = create_fastapi_app(ticket_mcp)
        install_trace_middleware(ticket_mcp_server)
        uvicorn.run(ticket_mcp_server, host=os.getenv("BIND_HOST", "0.0.0.0"), port=int(os.getenv("MCP_TICKET_PORT", "8001")))
    except Exception as e:
        print(f"服务器启动失败: {e}")


if __name__ == '__main__':
    create_ticket_mcp_server()