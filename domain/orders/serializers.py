"""订单结果 -> MCP 工具可读 JSON。"""

import json

from infra.format import DateEncoder


_DEFAULT_MESSAGES = {
    "out_of_stock": "库存不足，请减少数量或选择其他班次/产品。",
    "not_found": "未找到符合条件的产品，请先查询并确认参数。",
    "invalid_state": "当前订单状态不允许该操作。",
    "expired": "订单已超时取消，库存已释放。",
    "validation_error": "请求参数不合法。",
    "error": "订单处理失败，请稍后重试。",
}


def order_result_to_json(result: dict) -> str:
    """把 OrderService 的返回值转成统一的 JSON 字符串。"""
    ok = bool(result.get("ok"))
    code = result.get("code") or ("SUCCESS" if ok else "ERROR")
    payload = {
        "status": "success" if ok else code.lower(),
        "message": result.get("message") or _DEFAULT_MESSAGES.get(code.lower(), ""),
    }
    if result.get("replayed"):
        payload["replayed"] = True
    if result.get("order"):
        payload["order"] = result["order"]
    if result.get("orders") is not None:
        payload["orders"] = result["orders"]
    if result.get("events"):
        payload["events"] = result["events"]
    if result.get("available") is not None:
        payload["available"] = result["available"]
    return json.dumps(payload, cls=DateEncoder, ensure_ascii=False)