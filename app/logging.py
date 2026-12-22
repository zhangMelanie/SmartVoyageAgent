"""应用日志：控制台可读文本 + 文件 JSON Lines（含 trace_id / session_id）。

- 文件日志使用 RotatingFileHandler，默认 10MB × 5；
- 每条日志自动附带当前上下文的 trace_id 与 session_id；
- 可通过 ``LOG_JSON=0`` 关闭 JSON 文件格式。
"""

import json
import logging
import os
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from app.settings import Config


class ContextFilter(logging.Filter):
    """把 trace/session 上下文注入日志记录。"""

    def filter(self, record):
        try:
            from infra.observability.context import get_trace_id
            from infra.request_context import get_session_id

            record.trace_id = get_trace_id() or "-"
            record.session_id = get_session_id() or "-"
        except Exception:  # noqa: BLE001 - 日志不能因为上下文导入失败而中断
            record.trace_id = "-"
            record.session_id = "-"
        return True


class JsonFormatter(logging.Formatter):
    """一行一个 JSON 对象，便于 grep / jq / 日志采集。"""

    def format(self, record):
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc)
            .isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": getattr(record, "trace_id", "-"),
            "session_id": getattr(record, "session_id", "-"),
        }
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class ConsoleFormatter(logging.Formatter):
    """控制台格式：时间 级别 模块 [trace/session] 消息。"""

    def format(self, record):
        trace_id = getattr(record, "trace_id", "-")
        trace_short = trace_id[:8] if trace_id and trace_id != "-" else "-"
        base = (
            f"{self.formatTime(record, '%Y-%m-%d %H:%M:%S')} "
            f"{record.levelname:<7} {record.name} [{trace_short}] {record.getMessage()}"
        )
        if record.exc_info:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup_logger(name: str, log_file: str = None):
    conf = Config()
    log_file = log_file or conf.log_file
    os.makedirs(os.path.dirname(log_file), exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if not logger.handlers:
        context_filter = ContextFilter()

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(ConsoleFormatter())
        console_handler.setLevel(getattr(logging, conf.log_level, logging.INFO))
        console_handler.addFilter(context_filter)

        file_handler = RotatingFileHandler(
            filename=log_file,
            maxBytes=conf.log_max_bytes,
            backupCount=conf.log_backup_count,
            encoding="utf-8",
            mode="a",
        )
        file_handler.setFormatter(JsonFormatter() if conf.log_json else ConsoleFormatter())
        file_handler.setLevel(logging.DEBUG)
        file_handler.addFilter(context_filter)

        logger.addHandler(console_handler)
        logger.addHandler(file_handler)

    return logger


logger = setup_logger("SmartVoyage")
