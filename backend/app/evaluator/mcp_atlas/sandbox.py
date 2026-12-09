"""MCP-Atlas agent-environment 的 HTTP 客户端与 Tool 适配。

## 为什么需要这一层

MCP-Atlas 的 Docker 沙箱不是标准 MCP 连接，而是三个 HTTP 端点：

- ``GET  /enabled-servers``：哪些 server 在线；
- ``POST /list-tools``：返回所有工具的 ``name / description / inputSchema``；
- ``POST /call-tool``：``{"tool_name": ..., "tool_args": {...}}``。

AgentMesh 的 Agent 只认识 ``Tool``。这里把 HTTP 端点翻译成 ``Tool``，
并保证**每题只暴露数据集 ``ENABLED_TOOLS`` 里的工具**——这是工具选对率的分母。

## 为什么用 StaticToolManager 而不是改 AgentService

AgentService 的构建路径已经支持注入 ``MCPManager``；评测只需要一个
“工具快照固定、不启动子进程”的实现。子类化比重构产品代码干净，
评测结束后也不会把 MCP-Atlas 的特殊逻辑带进产品链路。

## 失败语义

工具调用失败不应该让整条任务炸掉：把错误文本作为工具结果回喂给模型，
让模型有机会换工具/换参数；传输层错误额外标记 server，便于报告归因。
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.runtime.tool.base import Tool
from app.runtime.tool.mcp_manager import MCPManager

#: 数据集工具名与沙箱工具名的已知 server 别名（来自 EvalScope 适配器）。
SERVER_ALIASES = {
    "brave": "brave-search",
    "MongoDB": "mongodb",
}

#: 传输层错误的标记；用于区分“server 挂了”与“工具业务报错”。
_TRANSPORT_MARKERS = (
    "econnrefused",
    "etimedout",
    "enotfound",
    "eai_again",
    "connection refused",
    "connection timed out",
    "connection closed",
    "connect timeout",
    "read timeout",
    "timed out",
    "failed to establish a new connection",
    "failed to connect",
    "cannot connect to host",
    "fetch failed",
    "connection issue",
    "econnreset",
    "socket hang up",
    "server unavailable",
    "not online",
)


class SandboxError(RuntimeError):
    """沙箱调用失败。"""


class SandboxServerUnavailable(SandboxError):
    """某个 MCP server 在传输层不可用。"""

    def __init__(self, tool_name: str, message: str) -> None:
        self.tool_name = tool_name
        self.server = tool_name_to_server(tool_name)
        self.message = message
        super().__init__(message)


def tool_name_to_server(tool_name: str) -> str:
    """``<server>_<tool>`` → server 名；带已知别名映射。"""
    for alias, real in SERVER_ALIASES.items():
        if tool_name.startswith(f"{alias}_"):
            return real
    return tool_name.split("_", 1)[0]


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def _tool_suffix(tool_name: str) -> str:
    return tool_name.split("_", 1)[1] if "_" in tool_name else tool_name


def resolve_tool_name(
    dataset_name: str, sandbox_tools: dict[str, dict[str, Any]]
) -> str | None:
    """把数据集工具名解析成沙箱工具名。

    只接受三种匹配：精确、忽略大小写/符号、**同 server 内唯一**后缀匹配。
    最后一条限制是必要的：曾经出现过 ``e2b-server_run_code`` 被唯一后缀
    匹配成 ``mcp-server-code-runner_run-code`` 的 bug——把别的 server 的
    工具冒充进来，比缺工具更糟。``MongoDB_find`` vs ``mongodb_find`` 这类
    历史命名由 ``tool_name_to_server`` 的别名处理，server 仍然相同。
    """
    dataset_server = tool_name_to_server(dataset_name)
    if dataset_name in sandbox_tools:
        return dataset_name

    normalized = [
        name
        for name in sandbox_tools
        if tool_name_to_server(name) == dataset_server
        and _normalize(name) == _normalize(dataset_name)
    ]
    if len(normalized) == 1:
        return normalized[0]

    candidates = [
        name
        for name in sandbox_tools
        if tool_name_to_server(name) == dataset_server
        and _normalize(_tool_suffix(name)) == _normalize(_tool_suffix(dataset_name))
    ]
    return candidates[0] if len(candidates) == 1 else None


def format_tool_response(value: Any) -> str:
    """把 ``/call-tool`` 的 JSON 返回压成模型可读文本。"""
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
        return "\n\n".join(part for part in parts if part)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def is_transport_error(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _TRANSPORT_MARKERS)


def _truncate(text: str, limit: int = 1000) -> str:
    return text if len(text) <= limit else f"{text[:limit]}..."


class MCPAtlasSandboxClient:
    """MCP-Atlas ``agent-environment`` 的异步 HTTP 客户端。"""

    def __init__(
        self,
        base_url: str = "http://localhost:1984",
        *,
        request_timeout: float = 60.0,
        list_tools_timeout: float = 180.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.request_timeout = request_timeout
        self.list_tools_timeout = list_tools_timeout
        self._client = httpx.AsyncClient(timeout=request_timeout, transport=transport)

    async def close(self) -> None:
        await self._client.aclose()

    async def enabled_servers(self) -> list[str]:
        response = await self._client.get(
            f"{self.base_url}/enabled-servers", timeout=self.list_tools_timeout
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and isinstance(data.get("servers"), list):
            return [
                str(item[0])
                for item in data["servers"]
                if isinstance(item, (list, tuple))
                and len(item) >= 2
                and item[1] == "OK"
            ]
        if isinstance(data, dict) and isinstance(data.get("enabled_servers"), list):
            return [str(item) for item in data["enabled_servers"]]
        raise SandboxError(f"无法解析 /enabled-servers 响应: {data!r}")

    async def list_tools(self) -> list[dict[str, Any]]:
        response = await self._client.post(
            f"{self.base_url}/list-tools", timeout=self.list_tools_timeout
        )
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, list):
            raise SandboxError(f"/list-tools 应返回列表，实际 {type(data).__name__}")
        return [item for item in data if isinstance(item, dict) and item.get("name")]

    async def call_tool(self, tool_name: str, tool_args: dict[str, Any]) -> str:
        try:
            response = await self._client.post(
                f"{self.base_url}/call-tool",
                json={"tool_name": tool_name, "tool_args": tool_args},
                timeout=self.request_timeout,
            )
        except (httpx.TimeoutException, httpx.ConnectError) as exc:
            raise SandboxServerUnavailable(tool_name, str(exc)) from exc

        if response.status_code != 200:
            text = _truncate(response.text)
            if is_transport_error(text):
                raise SandboxServerUnavailable(tool_name, text)
            return f"Error calling tool {tool_name} (HTTP {response.status_code}): {text}"
        try:
            return format_tool_response(response.json())
        except ValueError as exc:
            return (
                f"Error decoding tool response JSON from {tool_name}: {exc}. "
                f"Raw response: {_truncate(response.text)}"
            )


def build_tools_for_task(
    task: dict[str, Any],
    sandbox_tools: dict[str, dict[str, Any]],
    client: MCPAtlasSandboxClient,
) -> tuple[dict[str, Tool], list[str]]:
    """按一条任务的 ``ENABLED_TOOLS`` 构造 Tool。

    返回 ``(tools, missing)``；``missing`` 非空时调用方应记 ``skipped``
    （或在 ``--strict`` 下直接失败），不允许静默少工具。
    """
    tools: dict[str, Tool] = {}
    missing: list[str] = []

    for dataset_name in task.get("enabled_tools", []):
        sandbox_name = resolve_tool_name(dataset_name, sandbox_tools)
        if sandbox_name is None:
            missing.append(dataset_name)
            continue
        raw = sandbox_tools[sandbox_name]
        schema = raw.get("inputSchema") or raw.get("input_schema") or {}
        if not isinstance(schema, dict):
            schema = {}
        schema = dict(schema)
        schema.setdefault("type", "object")
        schema.setdefault("properties", {})
        server = tool_name_to_server(dataset_name)

        async def call(
            _sandbox_name: str = sandbox_name,
            **kwargs: Any,
        ) -> Any:
            try:
                return await client.call_tool(_sandbox_name, kwargs)
            except SandboxServerUnavailable as exc:
                return (
                    f"MCP server '{exc.server}' is unavailable for this sample "
                    f"due to a transport error. Error: {exc.message}"
                )

        tools[dataset_name] = Tool(
            name=dataset_name,
            description=(
                f"[MCP server={server}] "
                f"{raw.get('description') or sandbox_name}"
            ),
            parameters=schema,
            function=call,
            # 评测环境没有人工审批；沙箱是隔离的 Docker 容器。
            requires_approval=False,
        )
    return tools, missing


class StaticToolManager(MCPManager):
    """工具快照固定的 MCPManager（不启动子进程、不发现工具）。

    AgentService 只依赖 ``ensure_started`` / ``tools_snapshot`` / ``enabled``，
    这里全部覆写，避免继承 MCPManager 的连接管理逻辑。
    """

    def __init__(self, tools: dict[str, Tool]) -> None:
        super().__init__([])
        self._tools = dict(tools)
        self._started = True

    async def ensure_started(self) -> None:
        return None

    async def refresh(self) -> None:
        return None

    async def close(self) -> None:
        return None

    @property
    def enabled(self) -> bool:
        return bool(self._tools)

    def tools_snapshot(self) -> dict[str, Tool]:
        return dict(self._tools)

    def status_snapshot(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "mcp-atlas",
                "transport": "http",
                "enabled": True,
                "connected": True,
                "tool_count": len(self._tools),
                "error": None,
            }
        ]
