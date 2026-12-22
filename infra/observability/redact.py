"""日志 / trace 脱敏工具。

目标：在不影响排障的前提下，避免手机号、邮箱、身份证号、密钥等
敏感信息原样落盘。可通过 ``TRACE_REDACT_PII=0`` 关闭。
"""

import re

_PATTERNS = [
    # 邮箱
    (re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})"),
     r"\1***@\2"),
    # 中国大陆手机号（避免误伤订单号里的长数字：要求前后不是字母数字）
    (re.compile(r"(?<![A-Za-z0-9])1[3-9]\d{9}(?![A-Za-z0-9])"), "1**********"),
    # 18 位身份证号
    (re.compile(r"(?<![A-Za-z0-9])\d{17}[\dXx](?![A-Za-z0-9])"), "******************"),
    # Bearer token / API key
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+"), r"\1***"),
    (re.compile(r"\bsk-[A-Za-z0-9]{8,}\b"), "sk-***"),
]
_API_KEY_ASSIGN_RE = re.compile(r"(?i)((?:api[_-]?key|password|passwd|secret|token)\s*[=:]\s*)([^\s,;\"']+)")


def redact_text(value, enabled: bool = True, max_len: int = None) -> str:
    """对字符串做 PII 脱敏，并按需截断。"""
    if value is None:
        return value
    text = str(value)
    if enabled:
        for pattern, replacement in _PATTERNS:
            text = pattern.sub(replacement, text)
        text = _API_KEY_ASSIGN_RE.sub(r"\1***", text)
    if max_len is not None and len(text) > max_len:
        text = text[:max_len] + "..."
    return text
