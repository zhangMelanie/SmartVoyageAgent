"""
需求：SmartVoyage FastAPI 后端服务器，提供 REST API 接口
- 会话隔离（X-Session-ID / session_id）：多会话对话与记忆
- SSE 流式回复
- 健康检查 / Prometheus 指标 / trace 查询
- 可选 API Key 与内存限流
"""

import json
import os
import socket
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
import uvicorn

from app.security import RateLimiter, check_api_key
from app.session_manager import SessionManager
from app.session_store import (
    delete_session,
    ensure_session,
    get_session,
    list_sessions,
    rename_session,
)
from app.settings import Config
from infra.db import get_connection_with_retry
from infra.observability import get_trace_id, new_trace_id
from infra.observability.context import normalize_trace_id
from infra.observability.fastapi_trace import install_trace_middleware
from infra.observability.metrics import render_prometheus
from infra.observability.trace import _TRACE_FILE
from infra.request_context import (
    DEFAULT_SESSION_ID,
    bind_session_id,
    new_session_id,
    normalize_session_id,
)

conf = Config()

app = FastAPI(
    title="SmartVoyage API",
    description="基于 A2A + MCP + RAG 的多 Agent 旅行助手",
    version="1.0.0",
)
install_trace_middleware(app)

if conf.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=conf.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# 会话级 ChatService 缓存（替代原来的全局单例）
session_manager = SessionManager()
rate_limiter = RateLimiter(limit_per_minute=conf.rate_limit_per_minute)


# ==================== 请求模型 ====================

class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=conf.max_message_length)
    session_id: str | None = Field(default=None, max_length=64)


class ProfileRequest(BaseModel):
    profile: dict
    session_id: str | None = Field(default=None, max_length=64)


class SessionCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=100)


class SessionRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)


# ==================== 中间件 / 异常处理 ====================

@app.middleware("http")
async def api_key_guard(request: Request, call_next):
    """设置了 SMARTVOYAGE_API_KEY 时校验 /api/*（健康检查除外）。"""
    if conf.api_access_key and request.url.path.startswith("/api/"):
        if request.url.path not in ("/api/health",):
            provided = request.headers.get("X-API-Key", "")
            if not provided:
                auth = request.headers.get("Authorization", "")
                if auth.lower().startswith("bearer "):
                    provided = auth[7:]
            if not check_api_key(conf.api_access_key, provided):
                return JSONResponse(
                    status_code=401,
                    content={"status": "error", "message": "API Key 缺失或无效"},
                )
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(part) for part in first.get("loc", []) if part != "body")
    reason = first.get("msg", "请求参数不合法")
    return JSONResponse(
        status_code=422,
        content={
            "status": "error",
            "message": f"请求参数不合法：{field or 'body'} - {reason}",
        },
    )


# ==================== 工具函数 ====================

def _resolve_session_id(raw: str | None, default: str = DEFAULT_SESSION_ID) -> str:
    if raw is None or str(raw).strip() == "":
        return default
    normalized = normalize_session_id(str(raw))
    if not normalized:
        raise HTTPException(status_code=400, detail="非法的 session_id")
    return normalized


def _get_service(session_id: str):
    return session_manager.get(session_id)


def _check_rate_limit(request: Request, session_id: str):
    client = request.client.host if request.client else "unknown"
    key = f"{client}:{session_id}"
    if not rate_limiter.allow(key):
        raise HTTPException(
            status_code=429,
            detail="请求过于频繁，请稍后再试",
            headers={"Retry-After": str(rate_limiter.retry_after())},
        )


def _tcp_check(host: str, port: int, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _url_check(url: str) -> bool:
    parsed = urlparse(url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return _tcp_check(host, port)


def _mysql_check() -> bool:
    conn = None
    cursor = None
    try:
        conn = get_connection_with_retry(timeout=1.5)
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        cursor.fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False
    finally:
        if cursor is not None:
            cursor.close()
        if conn is not None:
            conn.close()


# ==================== 页面 / 运行状态 ====================

@app.get("/")
async def index():
    """返回前端页面"""
    static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
    return FileResponse(os.path.join(static_dir, "index.html"))


@app.get("/api/health")
async def health():
    """健康检查：MySQL / Milvus / A2A 子代理。"""
    checks = {
        "mysql": {"ok": _mysql_check(), "target": f"{conf.host}:{conf.port}"},
        "milvus": {
            "ok": _tcp_check(conf.milvus_host, conf.milvus_port),
            "target": f"{conf.milvus_host}:{conf.milvus_port}",
            "note": "不可用时 RAG 自动降级 BM25",
        },
        "a2a": {
            "weather": _url_check(conf.weather_agent_url),
            "ticket": _url_check(conf.ticket_agent_url),
            "trip": _url_check(conf.trip_agent_url),
        },
    }
    agents_ok = sum(1 for ok in checks["a2a"].values() if ok)
    all_ok = checks["mysql"]["ok"] and checks["milvus"]["ok"] and agents_ok == 3
    status = "ok" if all_ok else ("degraded" if checks["mysql"]["ok"] else "unavailable")
    return {
        "status": status,
        "checks": checks,
        "agents_online": agents_ok,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


@app.get("/metrics")
async def metrics():
    """Prometheus 文本格式指标。"""
    return PlainTextResponse(
        render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )


# ==================== 会话管理 ====================

@app.post("/api/sessions")
async def create_session(request: SessionCreateRequest = None):
    """创建新会话。"""
    session_id = new_session_id()
    title = (request.title if request and request.title else "新对话").strip() or "新对话"
    try:
        ensure_session(session_id, title=title)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"会话创建失败：{exc}") from exc
    return {"status": "success", "data": {"session_id": session_id, "title": title}}


@app.get("/api/sessions")
async def get_sessions(limit: int = Query(default=30, ge=1, le=100)):
    try:
        return {"status": "success", "data": list_sessions(limit=limit)}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"会话列表读取失败：{exc}") from exc


@app.get("/api/sessions/{session_id}")
async def get_session_detail(session_id: str):
    sid = _resolve_session_id(session_id)
    try:
        session = get_session(sid)
        if session is None:
            if sid == DEFAULT_SESSION_ID:
                ensure_session(sid, title="默认会话")
                session = get_session(sid)
            else:
                raise HTTPException(status_code=404, detail="会话不存在")
        service = _get_service(sid)
        return {
            "status": "success",
            "data": {
                "session": session,
                "messages": service.get_history_messages(),
                "memory": service.get_memory_state(),
            },
        }
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"会话详情读取失败：{exc}") from exc


@app.patch("/api/sessions/{session_id}")
async def update_session(session_id: str, request: SessionRenameRequest):
    sid = _resolve_session_id(session_id)
    try:
        if not rename_session(sid, request.title):
            raise HTTPException(status_code=404, detail="会话不存在")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"会话重命名失败：{exc}") from exc
    return {"status": "success", "message": "会话已重命名"}


@app.delete("/api/sessions/{session_id}")
async def remove_session(session_id: str):
    sid = _resolve_session_id(session_id)
    try:
        deleted = delete_session(sid)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=f"会话删除失败：{exc}") from exc
    session_manager.drop(sid)
    if not deleted:
        raise HTTPException(status_code=404, detail="会话不存在")
    return {"status": "success", "message": "会话已删除"}


# ==================== 对话 ====================

@app.post("/api/chat")
async def chat(request: ChatRequest, http_response: Response, raw_request: Request):
    """发送消息，获取回复"""
    session_id = _resolve_session_id(request.session_id)
    _check_rate_limit(raw_request, session_id)
    trace_id = get_trace_id() or new_trace_id()
    bind_session_id(session_id)
    service = _get_service(session_id)
    answer = await service.chat(request.message, trace_id=trace_id)
    http_response.headers["X-Trace-ID"] = trace_id
    http_response.headers["X-Session-ID"] = session_id
    return {
        "status": "success",
        "message": answer,
        "trace_id": trace_id,
        "session_id": session_id,
    }


async def sse_generator(message: str, trace_id: str, session_id: str):
    """SSE 生成器：meta 事件 + 逐字回复 + done 事件。"""
    started = time.perf_counter()
    yield f"data: {json.dumps({'type': 'meta', 'trace_id': trace_id, 'session_id': session_id}, ensure_ascii=False)}\n\n"
    service = _get_service(session_id)
    async for chunk in service.chat_stream(message, trace_id=trace_id):
        yield f"data: {json.dumps({'chunk': chunk}, ensure_ascii=False)}\n\n"
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    yield f"data: {json.dumps({'type': 'done', 'trace_id': trace_id, 'session_id': session_id, 'elapsed_ms': elapsed_ms}, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest, raw_request: Request):
    """发送消息，流式获取回复（SSE）"""
    session_id = _resolve_session_id(request.session_id)
    _check_rate_limit(raw_request, session_id)
    trace_id = get_trace_id() or new_trace_id()
    bind_session_id(session_id)
    return StreamingResponse(
        sse_generator(request.message, trace_id, session_id),
        media_type="text/event-stream",
        headers={
            "X-Trace-ID": trace_id,
            "X-Session-ID": session_id,
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ==================== 记忆 ====================

@app.get("/api/memory")
async def get_memory(session_id: str = None):
    """获取指定会话的记忆状态"""
    sid = _resolve_session_id(session_id)
    service = _get_service(sid)
    return {"status": "success", "data": service.get_memory_state()}


@app.post("/api/memory/clear")
async def clear_memory(session_id: str = Query(default=None)):
    """清空指定会话的记忆"""
    sid = _resolve_session_id(session_id)
    service = _get_service(sid)
    service.clear_memory()
    return {"status": "success", "message": "记忆已清空", "session_id": sid}


@app.post("/api/memory/profile")
async def update_profile(request: ProfileRequest):
    """更新用户偏好"""
    sid = _resolve_session_id(request.session_id)
    service = _get_service(sid)
    service.update_user_profile(request.profile)
    return {"status": "success", "message": "用户偏好已更新", "session_id": sid}


@app.get("/api/agents")
async def get_agents(session_id: str = None):
    """获取代理卡片信息"""
    sid = _resolve_session_id(session_id)
    service = _get_service(sid)
    return {"status": "success", "data": service.get_agent_cards()}


# ==================== Trace 查询 ====================

@app.get("/api/traces/{trace_id}")
async def get_trace(trace_id: str):
    """读取一条 trace 的所有 span（用于前端展示调用链）。"""
    normalized = normalize_trace_id(trace_id)
    if not normalized:
        raise HTTPException(status_code=400, detail="非法的 trace_id")
    spans = []
    try:
        if os.path.exists(_TRACE_FILE):
            with open(_TRACE_FILE, "r", encoding="utf-8") as fh:
                for line in fh:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if record.get("trace_id") == normalized:
                        spans.append(record)
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"trace 日志读取失败：{exc}") from exc
    if not spans:
        raise HTTPException(status_code=404, detail="未找到该 trace（可能已轮转或不存在）")
    spans.sort(key=lambda item: item.get("start_time", ""))
    return {"status": "success", "data": {"trace_id": normalized, "spans": spans}}


if __name__ == "__main__":
    uvicorn.run(
        app,
        host=conf.app_host,
        port=conf.app_port,
        log_level=conf.log_level.lower(),
    )
