"""API 安全辅助：简单内存限流 + API Key 校验。"""

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    """滑动窗口限流（单进程内存实现）。

    多进程 / 多实例部署时应换成 Redis 等集中式限流；本地演示与单机部署足够。
    """

    def __init__(self, limit_per_minute: int = 60, window_seconds: float = 60.0):
        self.limit = max(0, int(limit_per_minute))
        self.window = window_seconds
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        if self.limit <= 0:
            return True
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            cutoff = now - self.window
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.limit:
                return False
            bucket.append(now)
            # 顺手清理过期 key，避免长期运行内存增长
            if len(self._hits) > 10000:
                stale = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                for k in stale:
                    self._hits.pop(k, None)
            return True

    def retry_after(self) -> int:
        return int(self.window)


def check_api_key(expected: str, provided: str) -> bool:
    """常量时间比较 API Key；expected 为空表示未启用鉴权。"""
    if not expected:
        return True
    if not provided:
        return False
    import hmac
    return hmac.compare_digest(expected, provided.strip())
