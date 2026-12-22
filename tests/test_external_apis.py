"""真实外部 API（汇率 / 公共假期）单元测试，不访问网络。"""

import json
import os
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from infra.external import (  # noqa: E402
    ExternalAPIError,
    query_exchange_rate,
    query_public_holidays,
)


def _fake_response(status_code=200, payload=None):
    response = Mock()
    response.status_code = status_code
    response.json.return_value = payload
    return response


class TestExchangeRate(unittest.TestCase):
    @patch("infra.external.requests.get")
    def test_success(self, mock_get):
        mock_get.return_value = _fake_response(payload={
            "amount": 1.0, "base": "CNY", "date": "2026-12-21",
            "rates": {"USD": 0.14},
        })
        data = query_exchange_rate("cny", "usd", 100)
        self.assertEqual(data["base"], "CNY")
        self.assertEqual(data["quote"], "USD")
        self.assertAlmostEqual(data["rate"], 0.14)
        self.assertAlmostEqual(data["converted"], 14.0)
        self.assertIn("frankfurter", data["source"])
        args, kwargs = mock_get.call_args
        self.assertIn("from=CNY&to=USD", args[0])
        self.assertEqual(kwargs["timeout"], 8)

    def test_invalid_currency_code(self):
        with self.assertRaises(ExternalAPIError):
            query_exchange_rate("人民币", "USD")

    def test_invalid_amount(self):
        with self.assertRaises(ExternalAPIError):
            query_exchange_rate("CNY", "USD", -5)

    def test_same_currency(self):
        data = query_exchange_rate("CNY", "CNY", 10)
        self.assertEqual(data["rate"], 1.0)
        self.assertEqual(data["converted"], 10.0)

    @patch("infra.external.requests.get")
    def test_unsupported_quote(self, mock_get):
        mock_get.return_value = _fake_response(payload={"rates": {"USD": 0.14}})
        with self.assertRaises(ExternalAPIError):
            query_exchange_rate("CNY", "XYZ")

    @patch("infra.external.requests.get")
    def test_http_error(self, mock_get):
        mock_get.return_value = _fake_response(status_code=500, payload={})
        with self.assertRaises(ExternalAPIError):
            query_exchange_rate("CNY", "USD")


class TestPublicHolidays(unittest.TestCase):
    @patch("infra.external.requests.get")
    def test_success_sorted(self, mock_get):
        mock_get.return_value = _fake_response(payload=[
            {"date": "2027-02-06", "localName": "春节", "name": "CNY", "global": True},
            {"date": "2027-01-01", "localName": "元旦", "name": "New Year", "global": True},
        ])
        data = query_public_holidays("cn", 2027)
        self.assertEqual(data["country_code"], "CN")
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["holidays"][0]["date"], "2027-01-01")
        self.assertEqual(data["holidays"][0]["local_name"], "元旦")
        self.assertIn("nager", data["source"])

    def test_invalid_country_code(self):
        with self.assertRaises(ExternalAPIError):
            query_public_holidays("CHN", 2027)

    def test_invalid_year(self):
        with self.assertRaises(ExternalAPIError):
            query_public_holidays("CN", 1999)

    @patch("infra.external.requests.get")
    def test_not_found(self, mock_get):
        mock_get.return_value = _fake_response(status_code=404, payload={})
        with self.assertRaises(ExternalAPIError):
            query_public_holidays("ZZ", 2027)


class TestTripServiceExternalTools(unittest.TestCase):
    @patch("infra.external.requests.get")
    def test_mcp_trip_tool_returns_json(self, mock_get):
        from agents.mcp_trip import TripService

        mock_get.return_value = _fake_response(payload={
            "amount": 1.0, "base": "CNY", "date": "2026-12-21",
            "rates": {"JPY": 21.5},
        })
        service = TripService()
        result = json.loads(service.query_exchange_rate("CNY", "JPY", 100))
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["data"]["quote"], "JPY")
        self.assertAlmostEqual(result["data"]["converted"], 2150.0)

    def test_mcp_trip_tool_returns_error_json(self):
        from agents.mcp_trip import TripService

        service = TripService()
        result = json.loads(service.query_exchange_rate("bad", "USD"))
        self.assertEqual(result["status"], "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
