"""Provider 工厂与 MCP 服务注入测试（不依赖 MySQL / 网络）。

验证路线图 4.1 的验收标准：
- DATA_SOURCE 只影响 Provider 工厂；
- MCP Service 通过构造注入 Provider，不需要改查询代码。
"""

import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agents.mcp_ticket import TicketService  # noqa: E402
from domain.providers.base import (  # noqa: E402
    InsuranceProvider,
    RentalProvider,
    TicketProvider,
    TripProvider,
    UnsupportedDataSource,
)
from domain.providers.factory import (  # noqa: E402
    get_insurance_provider,
    get_rental_provider,
    get_ticket_provider,
    get_trip_provider,
)
from domain.providers.mock import MockTicketProvider, MockTripProvider  # noqa: E402
from domain.providers.real import RealTicketProvider, RealTripProvider  # noqa: E402


class FakeTicketProvider:
    def query_train(self, departure_city, arrival_city, date, seat_type=None):
        return [{
            "train_number": "FAKE1",
            "departure_city": departure_city,
            "arrival_city": arrival_city,
            "seat_type": seat_type,
        }]

    def query_flight(self, *args, **kwargs):
        return []

    def query_concert(self, *args, **kwargs):
        return []

    def find_train(self, *args, **kwargs):
        return None

    def find_flight(self, *args, **kwargs):
        return None

    def find_concert(self, *args, **kwargs):
        return None

    def reserve(self, conn, item, quantity):
        return True

    def release(self, conn, item, quantity):
        return None


class TestProviderFactory(unittest.TestCase):
    def test_mock_source_returns_mock_providers(self):
        with patch.dict(os.environ, {"DATA_SOURCE": "mock"}):
            ticket = get_ticket_provider()
            trip = get_trip_provider()
            self.assertIsInstance(ticket, MockTicketProvider)
            self.assertIsInstance(trip, MockTripProvider)
            self.assertIsInstance(trip, RentalProvider)
            self.assertIsInstance(trip, InsuranceProvider)
            self.assertIsInstance(ticket, TicketProvider)
            self.assertIsInstance(trip, TripProvider)
            self.assertIsInstance(get_rental_provider(), RentalProvider)
            self.assertIsInstance(get_insurance_provider(), InsuranceProvider)

    def test_real_source_returns_real_providers(self):
        with patch.dict(os.environ, {"DATA_SOURCE": "real"}):
            self.assertIsInstance(get_ticket_provider(), RealTicketProvider)
            self.assertIsInstance(get_trip_provider(), RealTripProvider)

    def test_unknown_source_raises(self):
        with patch.dict(os.environ, {"DATA_SOURCE": "unknown"}):
            with self.assertRaises(UnsupportedDataSource):
                get_ticket_provider()

    def test_real_provider_fails_explicitly(self):
        with patch.dict(os.environ, {"DATA_SOURCE": "real"}):
            provider = get_ticket_provider()
            with self.assertRaises(UnsupportedDataSource):
                provider.query_train("北京", "成都", "2027-01-01")


class TestServiceInjection(unittest.TestCase):
    def test_ticket_service_uses_injected_provider(self):
        service = TicketService(provider=FakeTicketProvider())
        result = json.loads(service.query_train("北京", "成都", "2027-01-01", "二等座"))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["data"][0]["train_number"], "FAKE1")

    def test_real_provider_error_is_returned_as_json(self):
        with patch.dict(os.environ, {"DATA_SOURCE": "real"}):
            service = TicketService()
            result = json.loads(service.query_train("北京", "成都", "2027-01-01"))
            self.assertEqual(result["status"], "error")
            self.assertIn("尚未接入", result["message"])


if __name__ == "__main__":
    unittest.main(verbosity=2)