"""真实数据源占位实现。

个人开发者拿不到 12306 / 航司 / 保险出单接口，因此这里不伪造成功结果。
设置 ``DATA_SOURCE=real`` 后，工具会返回明确的“未接入”错误，Agent / MCP
不需要改任何代码。接入真实 API 时，用同样的方法签名实现本类即可。
"""

from typing import Any

from domain.providers.base import InventoryItem, UnsupportedDataSource

_MESSAGE = (
    "真实票务/行程数据源尚未接入。当前项目使用 DATA_SOURCE=mock 的 MySQL 模拟数据；"
    "接入第三方 API 时，请在 domain/providers/real.py 中实现对应方法。"
)


def _unsupported(*args, **kwargs):
    raise UnsupportedDataSource(_MESSAGE)


class RealTicketProvider:
    """真实票务 Adapter 占位。"""

    query_train = staticmethod(_unsupported)
    query_flight = staticmethod(_unsupported)
    query_concert = staticmethod(_unsupported)
    find_train = staticmethod(_unsupported)
    find_flight = staticmethod(_unsupported)
    find_concert = staticmethod(_unsupported)

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool:
        return _unsupported()

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None:
        _unsupported()


class RealTripProvider:
    """真实行程 Adapter 占位。"""

    query_car_rental = staticmethod(_unsupported)
    query_insurance = staticmethod(_unsupported)
    find_car_rental = staticmethod(_unsupported)
    find_insurance = staticmethod(_unsupported)
    find_tour_group = staticmethod(_unsupported)

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool:
        return _unsupported()

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None:
        _unsupported()