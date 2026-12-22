"""
行程 MCP Server
================
提供租车 / 旅游团 / 保险的查询与下单工具。

数据来源：
- 租车、保险：``providers.TripProvider``（默认 MySQL 模拟数据）
- 旅游团：Milvus 向量 + BM25 混合检索（RAG）；报名库存走 MySQL
  ``tour_group_inventory``，保证并发扣减和超时释放。

下单同样走 ``orders.OrderService`` 状态机；支付/取消/退款/查询工具
由 ``order_tools`` 统一注册。
"""

import os
import json

from python_a2a import FastMCP, create_fastapi_app
import uvicorn

from app.settings import Config
from infra.db import get_connection_with_retry
from app.logging import logger
from agents.order_tools import register_order_tools
from infra.observability import traced_tool
from infra.observability.fastapi_trace import install_trace_middleware
from domain.orders.expiry import start_expiry_worker
from domain.orders.models import BizType
from domain.orders.serializers import order_result_to_json
from domain.orders.service import OrderService
from domain.providers.base import ProviderError
from domain.providers.factory import get_trip_provider
from domain.rag.retrieval import search_tour_groups as rag_search_tour_groups
from infra.format import DateEncoder
from infra.external import ExternalAPIError, query_exchange_rate, query_public_holidays


conf = Config()


class TripService:
    """行程查询与订单服务。"""

    def __init__(self, provider=None, order_service: OrderService = None):
        self.provider = provider or get_trip_provider()
        self.order_service = order_service or OrderService(trip_provider=self.provider)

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
            logger.error("行程数据源错误: %s", exc)
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            logger.error("行程查询错误: %s", exc)
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)

    # ==================== 查询 ====================

    @traced_tool("mcp-trip")
    def query_car_rental(self, pickup_city: str, return_city: str,
                         date: str, car_type: str = None) -> str:
        logger.info(f"查询租车: {pickup_city} -> {return_city}, {date}, {car_type}")
        return self._query("query_car_rental", "未找到行程数据，请确认查询条件。",
                           pickup_city, return_city, date, car_type)

    @traced_tool("mcp-trip")
    def query_insurance(self, insurance_type: str = None) -> str:
        logger.info(f"查询保险: {insurance_type}")
        return self._query("query_insurance", "未找到保险数据，请确认查询条件。",
                           insurance_type)

    @traced_tool("mcp-trip")
    def query_tour_group(self, query_text: str, city: str = None,
                         max_price: float = None, min_days: int = None,
                         max_days: int = None) -> str:
        logger.info(f"查询旅游团: query='{query_text}', city='{city}', "
                    f"max_price={max_price}, days={min_days}-{max_days}, "
                    f"mode='{conf.tour_retrieval_mode}'")
        try:
            tour_list = rag_search_tour_groups(
                query_text,
                city=city,
                limit=5,
                mode=conf.tour_retrieval_mode,
                candidate_limit=conf.tour_retrieval_candidates,
                max_price=max_price,
                min_days=min_days,
                max_days=max_days,
            )
            if not tour_list:
                return json.dumps({
                    "status": "no_data",
                    "message": f"未找到匹配的旅游团。{'请确认城市名称，' if city else ''}或尝试其他搜索条件。"
                }, ensure_ascii=False)

            self._enrich_tour_inventory(tour_list)
            return json.dumps({"status": "success", "data": tour_list}, ensure_ascii=False)
        except Exception as e:  # noqa: BLE001
            logger.error(f"旅游团 RAG 查询错误: {str(e)}")
            return json.dumps({"status": "error", "message": f"旅游团查询出错：{str(e)}"},
                              ensure_ascii=False)

    @staticmethod
    def _enrich_tour_inventory(tour_list: list):
        """用 MySQL 的实时库存覆盖 Milvus 中的展示余位。"""
        tour_ids = [row.get("tour_id") for row in tour_list if row.get("tour_id")]
        if not tour_ids:
            return
        conn = None
        cursor = None
        try:
            conn = get_connection_with_retry()
            cursor = conn.cursor(dictionary=True)
            placeholders = ",".join(["%s"] * len(tour_ids))
            cursor.execute(
                f"SELECT tour_id, remaining_seats FROM tour_group_inventory "
                f"WHERE tour_id IN ({placeholders})",
                tour_ids,
            )
            stock = {row["tour_id"]: row["remaining_seats"] for row in cursor.fetchall()}
            for row in tour_list:
                if row.get("tour_id") in stock:
                    row["remaining_seats"] = stock[row["tour_id"]]
        except Exception as exc:  # noqa: BLE001 - 库存表未初始化时不影响检索
            logger.warning("读取旅游团实时库存失败: %s", exc)
        finally:
            if cursor is not None:
                cursor.close()
            if conn is not None:
                conn.close()

    # ==================== 下单 ====================

    @traced_tool("mcp-trip")
    def order_car_rental(self, date: str, car_type: str, number: int,
                         idempotency_key: str = None, company: str = None,
                         car_model: str = None) -> str:
        logger.info(f"预订租车: {date}, {car_type}, {number}辆")
        result = self.order_service.create_order(
            BizType.CAR_RENTAL, quantity=number, idempotency_key=idempotency_key,
            date=date, car_type=car_type, company=company, car_model=car_model,
        )
        return order_result_to_json(result)

    @traced_tool("mcp-trip")
    def order_tour_group(self, date: str, tour_name: str, number: int,
                         idempotency_key: str = None) -> str:
        logger.info(f"报名旅游团: {date}, {tour_name}, {number}人")
        result = self.order_service.create_order(
            BizType.TOUR_GROUP, quantity=number, idempotency_key=idempotency_key,
            date=date, tour_name=tour_name,
        )
        return order_result_to_json(result)

    @traced_tool("mcp-trip")
    def order_insurance(self, insurance_type: str, date: str, number: int,
                        idempotency_key: str = None, name: str = None) -> str:
        logger.info(f"购买保险: {insurance_type}, {date}, {number}份")
        result = self.order_service.create_order(
            BizType.INSURANCE, quantity=number, idempotency_key=idempotency_key,
            date=date, insurance_type=insurance_type, name=name,
        )
        return order_result_to_json(result)

    # ==================== 真实外部 API（汇率 / 公共假期） ====================

    @traced_tool("mcp-trip")
    def query_exchange_rate(self, base_currency: str, quote_currency: str,
                            amount: float = 1.0) -> str:
        logger.info(f"查询汇率: {base_currency}->{quote_currency}, amount={amount}")
        try:
            data = query_exchange_rate(base_currency, quote_currency, amount)
            return json.dumps({"status": "success", "data": data},
                              ensure_ascii=False, default=str)
        except ExternalAPIError as exc:
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)

    @traced_tool("mcp-trip")
    def query_public_holidays(self, country_code: str, year: int = None) -> str:
        logger.info(f"查询公共假期: {country_code}, {year}")
        try:
            data = query_public_holidays(country_code, year)
            return json.dumps({"status": "success", "data": data},
                              ensure_ascii=False, default=str)
        except ExternalAPIError as exc:
            return json.dumps({"status": "error", "message": str(exc)}, ensure_ascii=False)

    # ==================== 订单管理（供 order_tools 调用） ====================

    @traced_tool("mcp-trip")
    def pay_order(self, order_no: str, payment_ref: str = None) -> dict:
        return self.order_service.pay_order(order_no, payment_ref)

    @traced_tool("mcp-trip")
    def cancel_order(self, order_no: str, reason: str = None) -> dict:
        return self.order_service.cancel_order(order_no, reason)

    @traced_tool("mcp-trip")
    def refund_order(self, order_no: str, reason: str = None) -> dict:
        return self.order_service.refund_order(order_no, reason)

    @traced_tool("mcp-trip")
    def query_order(self, order_no: str) -> dict:
        return self.order_service.query_order(order_no)

    @traced_tool("mcp-trip")
    def list_orders(self, user_id: str = None, status: str = None, limit: int = 20) -> dict:
        return self.order_service.list_orders(user_id=user_id, status=status, limit=limit)


def create_trip_mcp_server():
    trip_mcp = FastMCP(name="TripTools")
    service = TripService()

    @trip_mcp.tool(
        name="query_car_rental",
        description="查询租车信息，参数：pickup_city(取车城市), return_city(还车城市), date(日期，格式YYYY-MM-DD), car_type(车型类型，可选：经济型/SUV/豪华型/MPV)"
    )
    def query_car_rental(pickup_city: str, return_city: str, date: str, car_type: str = None) -> str:
        return service.query_car_rental(pickup_city, return_city, date, car_type)

    @trip_mcp.tool(
        name="query_tour_group",
        description=(
            "查询旅游团信息（语义搜索 + 结构化过滤）。参数：query_text(查询描述，如'想看雪山的地方')，"
            "city(城市过滤，可选)，max_price(人均最高预算，可选)，min_days(最少天数，可选)，"
            "max_days(最多天数，可选)"
        )
    )
    def query_tour_group(query_text: str, city: str = None, max_price: float = None,
                         min_days: int = None, max_days: int = None) -> str:
        return service.query_tour_group(query_text, city, max_price, min_days, max_days)

    @trip_mcp.tool(
        name="query_exchange_rate",
        description=(
            "查询真实汇率并换算金额（数据来源 Frankfurter / 欧洲央行参考汇率）。参数："
            "base_currency(源货币，3位代码如CNY), quote_currency(目标货币如USD/JPY/EUR), "
            "amount(金额，默认1)"
        )
    )
    def query_exchange_rate_tool(base_currency: str, quote_currency: str,
                                 amount: float = 1.0) -> str:
        return service.query_exchange_rate(base_currency, quote_currency, amount)

    @trip_mcp.tool(
        name="query_public_holidays",
        description=(
            "查询目的地国家/地区的公共假期（数据来源 Nager.Date）。参数："
            "country_code(ISO两位国家代码，如CN、JP、TH、FR), year(年份，可选，默认今年)"
        )
    )
    def query_public_holidays_tool(country_code: str, year: int = None) -> str:
        return service.query_public_holidays(country_code, year)

    @trip_mcp.tool(
        name="query_insurance",
        description="查询旅行保险产品，参数：insurance_type(保险类型，可选：综合型/意外型/医疗型/境外型)"
    )
    def query_insurance(insurance_type: str = None) -> str:
        return service.query_insurance(insurance_type)

    @trip_mcp.tool(
        name="order_car_rental",
        description=(
            "创建租车订单并锁定车辆。参数：date(取车日期YYYY-MM-DD), car_type(车型), "
            "number(数量), company(租车公司，可选), car_model(具体车型，可选), "
            "idempotency_key(幂等键，可选)。返回 CREATED 订单，需调用 pay_order 支付。"
        ),
    )
    def order_car_rental(date: str, car_type: str, number: int,
                         company: str = None, car_model: str = None,
                         idempotency_key: str = None) -> str:
        return service.order_car_rental(date, car_type, number, idempotency_key,
                                        company, car_model)

    @trip_mcp.tool(
        name="order_tour_group",
        description=(
            "创建旅游团报名订单并锁定名额。参数：date(出发日期YYYY-MM-DD), "
            "tour_name(团名，必须与查询结果完全一致), number(人数), "
            "idempotency_key(幂等键，可选)。返回 CREATED 订单，需调用 pay_order 支付。"
        ),
    )
    def order_tour_group(date: str, tour_name: str, number: int,
                         idempotency_key: str = None) -> str:
        return service.order_tour_group(date, tour_name, number, idempotency_key)

    @trip_mcp.tool(
        name="order_insurance",
        description=(
            "创建保险订单（无库存扣减）。参数：insurance_type(保险类型), "
            "date(生效日期YYYY-MM-DD), number(份数), name(产品名，可选), "
            "idempotency_key(幂等键，可选)。返回 CREATED 订单，需调用 pay_order 支付。"
        ),
    )
    def order_insurance(insurance_type: str, date: str, number: int,
                        name: str = None, idempotency_key: str = None) -> str:
        return service.order_insurance(insurance_type, date, number,
                                       idempotency_key, name)

    register_order_tools(trip_mcp, service)

    start_expiry_worker()
    app = create_fastapi_app(mcp_server=trip_mcp)
    install_trace_middleware(app)
    uvicorn.run(app, host=os.getenv("BIND_HOST", "0.0.0.0"), port=int(os.getenv("MCP_TRIP_PORT", "8003")))


if __name__ == '__main__':
    create_trip_mcp_server()