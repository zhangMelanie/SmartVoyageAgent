"""Provider 协议与库存条目模型。

设计目标：
- 查询与下单都通过 Provider，MCP / Agent 不感知底层是 MySQL 还是真实 API；
- ``InventoryItem`` 统一描述「一个可预订的资源」：表/主键、名称、单价、余量；
- 库存的扣减与回滚由 Provider 实现，订单状态机只负责事务与状态流转。

真实接入时：
- ``query_*`` 换成真实 API 结果；
- ``find_*`` 返回外部系统里的资源 ID 和报价；
- ``reserve`` / ``release`` 调用外部占座/释放接口。
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Optional, Protocol, runtime_checkable


class ProviderError(Exception):
    """Provider 层的统一异常基类。"""


class UnsupportedDataSource(ProviderError):
    """请求了尚未接入的数据源（如 DATA_SOURCE=real）。"""


class ProductNotFound(ProviderError):
    """按用户条件找不到可预订的资源。"""


@dataclass(frozen=True)
class InventoryItem:
    """一个可预订资源。

    ``available`` 为 None 表示该资源不参与库存扣减（如保险）。
    ``attributes`` 保存日期、座位类型等业务字段，写入订单快照。
    """

    resource_type: str
    resource_id: str
    name: str
    unit_price: Decimal
    available: Optional[int] = None
    attributes: dict = field(default_factory=dict)


@runtime_checkable
class TicketProvider(Protocol):
    """票务数据源：火车票 / 机票 / 演唱会票。"""

    def query_train(self, departure_city: str, arrival_city: str,
                    date: str, seat_type: str = None) -> list: ...

    def query_flight(self, departure_city: str, arrival_city: str,
                     date: str, cabin_type: str = None) -> list: ...

    def query_concert(self, city: str, artist: str,
                      date: str, ticket_type: str = None) -> list: ...

    def find_train(self, departure_date: str, train_number: str,
                   seat_type: str) -> Optional[InventoryItem]: ...

    def find_flight(self, departure_date: str, flight_number: str,
                    cabin_type: str) -> Optional[InventoryItem]: ...

    def find_concert(self, start_date: str, artist: str, venue: str,
                     ticket_type: str) -> Optional[InventoryItem]: ...

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool: ...

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None: ...


@runtime_checkable
class RentalProvider(Protocol):
    """租车数据源（TripProvider 的子集）。"""

    def query_car_rental(self, pickup_city: str, return_city: str,
                         date: str, car_type: str = None) -> list: ...

    def find_car_rental(self, date: str, car_type: str,
                        company: str = None, car_model: str = None) -> Optional[InventoryItem]: ...

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool: ...

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None: ...


@runtime_checkable
class InsuranceProvider(Protocol):
    """保险数据源（TripProvider 的子集）。"""

    def query_insurance(self, insurance_type: str = None) -> list: ...

    def find_insurance(self, insurance_type: str,
                       name: str = None) -> Optional[InventoryItem]: ...

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool: ...

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None: ...


@runtime_checkable
class TripProvider(Protocol):
    """行程数据源：租车 / 保险 / 旅游团库存（聚合三个细粒度能力）。"""

    def query_car_rental(self, pickup_city: str, return_city: str,
                         date: str, car_type: str = None) -> list: ...

    def query_insurance(self, insurance_type: str = None) -> list: ...

    def find_car_rental(self, date: str, car_type: str,
                        company: str = None, car_model: str = None) -> Optional[InventoryItem]: ...

    def find_insurance(self, insurance_type: str,
                       name: str = None) -> Optional[InventoryItem]: ...

    def find_tour_group(self, tour_name: str) -> Optional[InventoryItem]: ...

    def reserve(self, conn: Any, item: InventoryItem, quantity: int) -> bool: ...

    def release(self, conn: Any, item: InventoryItem, quantity: int) -> None: ...