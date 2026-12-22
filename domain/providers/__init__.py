"""数据源抽象层。

- ``base``：Provider 协议与统一的库存条目模型
- ``mock``：MySQL 模拟数据实现（当前默认）
- ``real``：真实第三方 Adapter 占位
- ``factory``：按 ``DATA_SOURCE`` 选择实现

Agent / MCP 层只依赖协议，不直接写 SQL；接入真实票务 API 时
只需新增一个 Provider 并在 factory 中注册。
"""

from domain.providers.base import (
    InsuranceProvider,
    InventoryItem,
    ProductNotFound,
    ProviderError,
    RentalProvider,
    TicketProvider,
    TripProvider,
    UnsupportedDataSource,
)
from domain.providers.factory import (
    get_insurance_provider,
    get_rental_provider,
    get_ticket_provider,
    get_trip_provider,
)

__all__ = [
    "InsuranceProvider",
    "InventoryItem",
    "ProductNotFound",
    "ProviderError",
    "RentalProvider",
    "TicketProvider",
    "TripProvider",
    "UnsupportedDataSource",
    "get_insurance_provider",
    "get_rental_provider",
    "get_ticket_provider",
    "get_trip_provider",
]