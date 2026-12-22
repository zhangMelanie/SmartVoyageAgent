"""订单管理工具：票务 MCP 与行程 MCP 共用。

这些工具只负责状态流转与查询，不关心业务类型；下单仍由各业务的
``order_train`` / ``order_car_rental`` 等工具创建。
"""

from domain.orders.serializers import order_result_to_json
from infra.request_context import get_session_id


def register_order_tools(mcp, service):
    """把支付/取消/退款/查询/列表注册到指定 FastMCP 实例。"""

    @mcp.tool(
        name="pay_order",
        description=(
            "支付订单（模拟支付）。参数：order_no(订单号)。"
            "只有 CREATED 状态可以支付；超时订单会被自动取消并返回 expired。"
        ),
    )
    def pay_order(order_no: str, payment_ref: str = None) -> str:
        return order_result_to_json(service.pay_order(order_no, payment_ref))

    @mcp.tool(
        name="cancel_order",
        description=(
            "取消未支付订单并释放库存。参数：order_no(订单号), reason(取消原因，可选)。"
            "只有 CREATED 状态可以取消；已支付订单请使用 refund_order。"
        ),
    )
    def cancel_order(order_no: str, reason: str = None) -> str:
        return order_result_to_json(service.cancel_order(order_no, reason))

    @mcp.tool(
        name="refund_order",
        description=(
            "对已支付订单退款并释放库存（模拟退款）。参数：order_no(订单号), reason(退款原因，可选)。"
            "只有 PAID 状态可以退款。"
        ),
    )
    def refund_order(order_no: str, reason: str = None) -> str:
        return order_result_to_json(service.refund_order(order_no, reason))

    @mcp.tool(
        name="query_order",
        description="查询订单状态、金额、支付截止时间和状态流转记录。参数：order_no(订单号)。",
    )
    def query_order(order_no: str) -> str:
        return order_result_to_json(service.query_order(order_no))

    @mcp.tool(
        name="list_orders",
        description=(
            "查询当前用户（会话）的订单列表。参数：status(状态过滤，可选：CREATED/PAID/CANCELLED/REFUNDED), "
            "limit(返回条数，默认 20)。"
        ),
    )
    def list_orders(status: str = None, limit: int = 20) -> str:
        user_id = get_session_id() or "anonymous"
        return order_result_to_json(
            service.list_orders(user_id=user_id, status=status, limit=limit)
        )
