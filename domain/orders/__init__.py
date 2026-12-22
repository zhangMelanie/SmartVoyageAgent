"""订单状态机。

状态：``CREATED → PAID → REFUNDED``，``CREATED → CANCELLED``。
库存扣减使用条件 UPDATE（乐观锁），幂等键保证重复提交不重复扣库存，
超时未支付由后台 worker 自动取消并释放库存。
"""

from domain.orders.models import BizType, OrderStatus
from domain.orders.service import OrderService

__all__ = ["BizType", "OrderStatus", "OrderService"]