"""超时未支付订单的后台扫描 worker。

多个 MCP 进程可以各自启动一个 worker：``expire_overdue`` 内部用
``SELECT ... FOR UPDATE`` + 状态条件更新，重复扫描不会重复释放库存。
"""

import logging
import os
import threading

from app.settings import Config
from infra.observability import bind_trace_id, new_trace_id, trace_span
from domain.orders.service import OrderService

logger = logging.getLogger(__name__)

_started = False
_lock = threading.Lock()
_stop_event = threading.Event()


def start_expiry_worker():
    """启动守护线程；重复调用只启动一次。"""
    global _started
    if os.getenv("DISABLE_ORDER_EXPIRY_WORKER") == "1":
        logger.info("DISABLE_ORDER_EXPIRY_WORKER=1，跳过超时订单 worker")
        return None

    with _lock:
        if _started:
            return None
        _started = True

    interval = Config().order_expiry_interval_seconds
    service = OrderService()

    def loop():
        while True:
            try:
                bind_trace_id(new_trace_id())
                with trace_span("order.expire_overdue", component="order-worker",
                                kind="job") as span:
                    span.set_attribute("cancelled", service.expire_overdue())
            except Exception:  # noqa: BLE001 - worker 不能因为一次异常退出
                logger.exception("超时订单扫描失败")
            if _stop_event.wait(interval):
                break

    thread = threading.Thread(target=loop, name="order-expiry-worker", daemon=True)
    thread.start()
    logger.info("超时订单 worker 已启动，扫描间隔 %ss", interval)
    return thread


def stop_expiry_worker():
    _stop_event.set()
    global _started
    _started = False