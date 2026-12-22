"""真实外部 API（免 Key）：汇率换算 + 公共假期。

- 汇率：Frankfurter（欧洲央行参考汇率，支持 CNY 等 30 种货币）
  https://frankfurter.app
- 公共假期：Nager.Date（覆盖 100+ 国家/地区）
  https://date.nager.at

两个接口都不需要 API Key，适合本地演示；网络不可用时返回明确错误，
不会影响其他工具。结果会写入 trace span，便于定位外部依赖耗时。
"""

import copy
import re
import threading
import time

import requests

from app.settings import Config
from infra.observability import trace_span

_conf = Config()

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")

# 轻量 TTL 缓存：汇率 / 假期数据变化慢，避免同一会话重复请求外部 API
_CACHE_TTL_SECONDS = 300
_cache = {}
_cache_lock = threading.Lock()


def _cached(key, loader):
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > now:
            return copy.deepcopy(hit[1])
    value = loader()
    with _cache_lock:
        _cache[key] = (now + _CACHE_TTL_SECONDS, copy.deepcopy(value))
    return value


def clear_cache():
    with _cache_lock:
        _cache.clear()


class ExternalAPIError(Exception):
    """外部 API 调用失败或返回非法数据。"""


def _get_json(url: str, operation: str, attributes: dict = None):
    timeout = _conf.external_api_timeout
    with trace_span(operation, component="external", kind="api",
                    attributes={**(attributes or {}), "url": url}) as span:
        try:
            response = requests.get(url, timeout=timeout,
                                    headers={"User-Agent": "SmartVoyage/1.0"})
        except requests.RequestException as exc:
            span.set_error(exc)
            raise ExternalAPIError(f"外部 API 网络异常：{exc}") from exc
        span.set_attribute("http_status", response.status_code)
        if response.status_code != 200:
            span.set_error(f"HTTP {response.status_code}")
            raise ExternalAPIError(f"外部 API 返回 HTTP {response.status_code}")
        try:
            return response.json()
        except ValueError as exc:
            span.set_error("invalid json")
            raise ExternalAPIError("外部 API 返回了非 JSON 数据") from exc


def query_exchange_rate(base_currency: str, quote_currency: str,
                        amount: float = 1.0) -> dict:
    """查询两种货币之间的汇率并换算金额（带 5 分钟缓存）。"""
    base = (base_currency or "").strip().upper()
    quote = (quote_currency or "").strip().upper()
    try:
        amount_value = float(amount)
    except (TypeError, ValueError):
        amount_value = None
    key = ("exchange", base, quote, amount_value)
    return _cached(key, lambda: _query_exchange_rate_uncached(base_currency, quote_currency, amount))


def _query_exchange_rate_uncached(base_currency: str, quote_currency: str,
                                  amount: float = 1.0) -> dict:
    base = (base_currency or "").strip().upper()
    quote = (quote_currency or "").strip().upper()
    if not _CURRENCY_RE.match(base) or not _CURRENCY_RE.match(quote):
        raise ExternalAPIError("货币代码必须是 3 位字母，例如 CNY、USD、JPY、EUR。")
    try:
        amount = float(amount)
    except (TypeError, ValueError) as exc:
        raise ExternalAPIError("金额必须是数字。") from exc
    if amount <= 0 or amount > 1e12:
        raise ExternalAPIError("金额必须大于 0 且在合理范围内。")

    if base == quote:
        return {
            "base": base, "quote": quote, "amount": amount,
            "rate": 1.0, "converted": round(amount, 4),
            "date": None, "source": "same currency",
        }

    url = f"{_conf.exchange_api_url.rstrip('/')}/latest?from={base}&to={quote}"
    data = _get_json(url, "external.exchange_rate",
                     {"base": base, "quote": quote})
    rate = (data.get("rates") or {}).get(quote)
    if rate is None:
        supported = ", ".join(sorted((data.get("rates") or {}).keys())[:12])
        raise ExternalAPIError(
            f"暂不支持该货币对（{base}→{quote}）。Frankfurter 支持主要货币，"
            f"例如：{supported}"
        )
    rate = float(rate)
    return {
        "base": base,
        "quote": quote,
        "amount": amount,
        "rate": round(rate, 6),
        "converted": round(amount * rate, 4),
        "date": data.get("date"),
        "source": "frankfurter.app (ECB reference rates)",
    }


def query_public_holidays(country_code: str, year: int = None) -> dict:
    """查询某国家/地区指定年份的公共假期（带 5 分钟缓存）。"""
    code = (country_code or "").strip().upper()
    try:
        year_value = int(year) if year is not None else None
    except (TypeError, ValueError):
        year_value = year
    key = ("holidays", code, year_value)
    return _cached(key, lambda: _query_public_holidays_uncached(country_code, year))


def _query_public_holidays_uncached(country_code: str, year: int = None) -> dict:
    """查询某国家/地区指定年份的公共假期。

    country_code 使用 ISO 3166-1 alpha-2（如 CN、JP、TH、FR）。
    """
    code = (country_code or "").strip().upper()
    if not _COUNTRY_RE.match(code):
        raise ExternalAPIError("国家代码必须是 2 位字母，例如 CN、JP、TH、FR。")
    from datetime import datetime
    year = int(year or datetime.now().year)
    if year < 2000 or year > 2100:
        raise ExternalAPIError("年份需在 2000～2100 之间。")

    url = f"{_conf.holiday_api_url.rstrip('/')}/PublicHolidays/{year}/{code}"
    try:
        data = _get_json(url, "external.public_holidays",
                         {"country_code": code, "year": year})
    except ExternalAPIError as exc:
        if "HTTP 404" in str(exc):
            raise ExternalAPIError(f"未找到国家代码 {code} 的假期数据。") from exc
        raise
    if not isinstance(data, list):
        raise ExternalAPIError("假期接口返回格式异常。")

    holidays = [
        {
            "date": item.get("date"),
            "local_name": item.get("localName") or item.get("name"),
            "name": item.get("name"),
            "global": bool(item.get("global", True)),
        }
        for item in data
        if isinstance(item, dict)
    ]
    holidays.sort(key=lambda item: item.get("date") or "")
    return {
        "country_code": code,
        "year": year,
        "count": len(holidays),
        "holidays": holidays[:30],
        "truncated": len(holidays) > 30,
        "source": "date.nager.at",
    }
