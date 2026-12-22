"""会话级 ChatService 缓存。

每个会话持有独立的 ConversationMemory 与 messages 状态；这里用 LRU
缓存避免每次请求重复加载记忆。超过上限时淘汰最久未使用的会话
（内存状态可随时从 MySQL 重新加载）。
"""

import threading
from collections import OrderedDict

from app.settings import Config
from infra.request_context import DEFAULT_SESSION_ID, normalize_session_id


class SessionManager:
    def __init__(self, max_sessions: int = None):
        self.max_sessions = max(1, int(max_sessions or Config().max_cached_sessions))
        self._services = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session_id: str):
        sid = normalize_session_id(session_id) or DEFAULT_SESSION_ID
        with self._lock:
            service = self._services.get(sid)
            if service is not None:
                self._services.move_to_end(sid)
                return service

        # 延迟导入，避免 app.sessions <-> app.chat 循环依赖
        from app.chat import ChatService
        service = ChatService(session_id=sid)

        with self._lock:
            existing = self._services.get(sid)
            if existing is not None:
                return existing
            self._services[sid] = service
            while len(self._services) > self.max_sessions:
                self._services.popitem(last=False)
            return service

    def drop(self, session_id: str):
        sid = normalize_session_id(session_id) or DEFAULT_SESSION_ID
        with self._lock:
            self._services.pop(sid, None)

    def clear(self):
        with self._lock:
            self._services.clear()

    @property
    def cached_count(self) -> int:
        with self._lock:
            return len(self._services)
