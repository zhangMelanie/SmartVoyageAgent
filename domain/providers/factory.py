"""Provider 工厂：按 DATA_SOURCE 选择实现。

切换数据源只改环境变量 / 配置，MCP 工具和 A2A Agent 完全不变：

    set DATA_SOURCE=mock   # 默认，MySQL 模拟数据
    set DATA_SOURCE=real   # 走 domain/providers/real.py 的真实 Adapter
"""

import os

from app.settings import Config
from domain.providers.base import UnsupportedDataSource
from domain.providers.mock import MockTicketProvider, MockTripProvider
from domain.providers.real import RealTicketProvider, RealTripProvider


def current_data_source() -> str:
    """优先读环境变量，便于不改代码做 A/B 切换。"""
    return (os.getenv("DATA_SOURCE") or Config().data_source or "mock").strip().lower()


def get_ticket_provider():
    source = current_data_source()
    if source == "mock":
        return MockTicketProvider()
    if source == "real":
        return RealTicketProvider()
    raise UnsupportedDataSource(f"未知的 DATA_SOURCE={source}，可选 mock / real")


def get_trip_provider():
    source = current_data_source()
    if source == "mock":
        return MockTripProvider()
    if source == "real":
        return RealTripProvider()
    raise UnsupportedDataSource(f"未知的 DATA_SOURCE={source}，可选 mock / real")


def get_rental_provider():
    """租车能力入口；当前与 TripProvider 共用实现。"""
    return get_trip_provider()


def get_insurance_provider():
    """保险能力入口；当前与 TripProvider 共用实现。"""
    return get_trip_provider()