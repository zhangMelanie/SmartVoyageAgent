"""
需求：把 python-a2a 的 MCP 工具转换为 LangChain 工具，并保留多参数 schema

背景：
    python-a2a 0.5.4 自带的 to_langchain_tool() 使用旧版 LangChain Tool，
    会把所有 MCP 工具都暴露成单参数 input，导致多参数工具（如
    query_tour_group(query_text, city)）在 Agent 调用时参数名丢失，
    MCP 服务端收到 input 后报 “unexpected keyword argument”。

实现思路：
    1. 请求 MCP 服务的 GET /tools，拿到每个工具的 JSON Schema
       （parameters.properties / parameters.required）
    2. 用 pydantic.create_model 动态生成参数模型，交给 StructuredTool
    3. StructuredTool 的 _run 把 kwargs 原样 POST 到 /tools/{name}
    4. 解析 MCP 返回的 {"content": [{"type": "text", "text": "..."}]}

这样 LLM 就能看到正确的参数名、类型和必填项，工具调用链可以正常工作。
"""

import json
from typing import Any, Dict, List, Optional

import requests
from langchain_core.tools import StructuredTool
from pydantic import Field, create_model

from infra.observability import bind_trace_id, get_current_span_id, get_trace_id, trace_span
from infra.request_context import bind_session_id, get_session_id


# MCP JSON Schema 类型 -> Python 类型
_MCP_TYPE_MAP = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _fetch_tool_schemas(mcp_url: str) -> List[Dict[str, Any]]:
    """从 MCP 服务获取工具列表及其参数 schema。"""
    response = requests.get(f"{mcp_url.rstrip('/')}/tools", timeout=15)
    response.raise_for_status()
    return response.json()


def _build_args_model(tool_name: str, parameters: Dict[str, Any]):
    """根据 MCP 的 parameters（JSON Schema）动态生成 Pydantic 参数模型。"""
    properties = (parameters or {}).get("properties", {}) or {}
    required = set((parameters or {}).get("required", []) or [])

    fields: Dict[str, tuple] = {}
    for param_name, param_info in properties.items():
        python_type = _MCP_TYPE_MAP.get(param_info.get("type", "string"), str)
        description = param_info.get("description") or f"参数 {param_name}"

        if param_name in required:
            fields[param_name] = (python_type, Field(..., description=description))
        else:
            fields[param_name] = (Optional[python_type],
                                  Field(default=None, description=description))

    # 没有参数的兜底，避免 create_model 生成空模型
    if not fields:
        fields["input"] = (str, Field(default="", description="工具输入"))

    model_name = f"{tool_name.title().replace('_', '')}Args"
    return create_model(model_name, **fields)


def _parse_mcp_response(result: Dict[str, Any]) -> str:
    """把 MCP 工具响应转成 Agent 可读的字符串。"""
    if result.get("isError"):
        return f"工具执行失败: {result}"

    content = result.get("content")
    if isinstance(content, list) and content:
        texts = [item.get("text", "") for item in content
                 if isinstance(item, dict) and item.get("type") == "text"]
        if texts:
            return "\n".join(texts)

    # 兼容直接返回字典的 MCP 实现
    if "error" in result:
        return f"工具执行失败: {result['error']}"
    return json.dumps(result, ensure_ascii=False)


def _make_langchain_tool(mcp_url: str, tool_info: Dict[str, Any]) -> StructuredTool:
    """为单个 MCP 工具生成带正确参数 schema 的 LangChain StructuredTool。"""
    name = tool_info["name"]
    description = tool_info.get("description", f"MCP 工具: {name}")
    args_schema = _build_args_model(name, tool_info.get("parameters", {}))
    endpoint = f"{mcp_url.rstrip('/')}/tools/{name}"

    # 在创建工具时捕获当前 trace（此时仍在 A2A handler 的 span 内）；
    # LangChain 可能在别的线程执行工具，不能只依赖 contextvars。
    trace_id = get_trace_id()
    parent_span_id = get_current_span_id()
    session_id = get_session_id()

    def _run(**kwargs) -> str:
        # 可选参数为 None 时不发送，避免服务端把 None 当成有效值
        payload = {key: value for key, value in kwargs.items() if value is not None}
        if trace_id:
            bind_trace_id(trace_id, parent_span_id)
        if session_id:
            bind_session_id(session_id)
        with trace_span(f"mcp.client.{name}", component="mcp-client",
                        kind="mcp_client",
                        attributes={"tool": name, "url": endpoint}) as span:
            headers = {"X-Parent-Span-ID": span.span_id}
            if trace_id:
                headers["X-Trace-ID"] = trace_id
            if session_id:
                headers["X-Session-ID"] = session_id
            try:
                response = requests.post(endpoint, json=payload, headers=headers, timeout=120)
                span.set_attribute("http_status", response.status_code)
                if response.status_code != 200:
                    span.set_error(f"HTTP {response.status_code}")
                    return f"工具调用失败: HTTP {response.status_code} - {response.text[:300]}"
                return _parse_mcp_response(response.json())
            except Exception as exc:  # 网络异常等
                span.set_error(exc)
                return f"工具调用异常: {exc}"

    return StructuredTool.from_function(
        func=_run,
        name=name,
        description=description,
        args_schema=args_schema,
    )


def to_langchain_tool(mcp_url: str, tool_name: Optional[str] = None):
    """
    把 MCP 服务上的工具转换为 LangChain StructuredTool。

    参数：
        mcp_url: MCP 服务地址，如 http://127.0.0.1:8003
        tool_name: 只转换指定工具；None 表示转换全部

    返回值：
        StructuredTool 或 StructuredTool 列表
    """
    tool_infos = _fetch_tool_schemas(mcp_url)

    if tool_name is not None:
        tool_infos = [info for info in tool_infos if info.get("name") == tool_name]
        if not tool_infos:
            raise ValueError(f"MCP 服务 {mcp_url} 上不存在工具: {tool_name}")

    tools = [_make_langchain_tool(mcp_url, info) for info in tool_infos]

    if tool_name is not None and len(tools) == 1:
        return tools[0]
    return tools