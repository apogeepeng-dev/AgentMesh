"""MCP 产品化：配置解析 + 连接管理 + 工具发现。

对标主流 Agent 的做法：

- **Claude Code**：``.mcp.json`` 里维护 ``mcpServers``，工具按
  ``mcp__<server>__<tool>`` 命名，接入前有权限/审批；
- **Qoder**：把 MCP server 做成可视化接入项，关心连接状态与工具列表；
- **DeepSeek harness**：工具调用必须可追踪、失败可解释。

本模块只做“把配置变成 Runtime 的 Tool”这一段，保持与 ``AgentService`` 解耦：
- 配置可以来自内联 JSON，也可以来自 ``.mcp.json`` / YAML 文件；
- stdio / SSE / Streamable HTTP 三种 transport 统一成 ``MCPClient``；
- 工具名统一加 ``mcp__server__tool`` 前缀，避免和内置工具撞名；
- 第三方工具默认比本地工具更谨慎：远程 server 的工具默认需要人工审批。
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.runtime.tool.base import Tool
from app.runtime.tool.mcp_client import MCPClient, MCPTool
from app.runtime.tool.mcp_remote import RemoteMCPClient
from app.runtime.tool.mcp_stdio import StdioMCPClient

TRANSPORTS = frozenset({"stdio", "sse", "http"})
_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")
_MAX_TOOL_NAME = 64


@dataclass
class MCPServerConfig:
    """一个 MCP server 的接入配置。"""

    name: str
    transport: str = "stdio"
    # stdio
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    cwd: str | None = None
    # remote
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    # 策略
    enabled: bool = True
    tool_allowlist: tuple[str, ...] = ()
    tool_denylist: tuple[str, ...] = ()
    #: 需要人工审批的工具名 pattern（fnmatch）。空元组表示按 transport 默认：
    #: stdio 不审批，远程（sse/http）审批。
    require_approval: tuple[str, ...] = ()
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        self.name = _expand(self.name).strip()
        if not self.name:
            raise ValueError("MCP server 缺少 name")
        self.transport = str(self.transport).lower()
        if self.transport not in TRANSPORTS:
            raise ValueError(
                f"MCP server {self.name}: transport 必须是 {sorted(TRANSPORTS)} 之一"
            )
        self.command = _expand(self.command) if self.command else None
        self.args = [_expand(str(arg)) for arg in self.args]
        self.env = {str(k): _expand(str(v)) for k, v in self.env.items()} if self.env else None
        self.cwd = _expand(self.cwd) if self.cwd else None
        self.url = _expand(self.url) if self.url else None
        self.headers = {str(k): _expand(str(v)) for k, v in self.headers.items()}
        self.timeout_seconds = float(self.timeout_seconds)
        if self.transport == "stdio" and not self.command:
            raise ValueError(f"MCP server {self.name}: stdio 必须提供 command")
        if self.transport in {"sse", "http"} and not self.url:
            raise ValueError(f"MCP server {self.name}: {self.transport} 必须提供 url")

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> MCPServerConfig:
        """从 Claude Code 风格或本项目扩展的字段构造。"""
        data = dict(raw)
        return cls(
            name=str(data.get("name", "")),
            # Claude Code 的 .mcp.json 用 "type" 表示 transport，这里兼容两种写法
            transport=str(
                data.get("transport")
                or data.get("type")
                or ("stdio" if data.get("command") else "http")
            ),
            command=data.get("command"),
            args=list(data.get("args") or []),
            env=data.get("env"),
            cwd=data.get("cwd"),
            url=data.get("url"),
            headers=dict(data.get("headers") or {}),
            enabled=bool(data.get("enabled", True)),
            tool_allowlist=tuple(
                data.get("tool_allowlist") or data.get("allow_tools") or ()
            ),
            tool_denylist=tuple(
                data.get("tool_denylist") or data.get("deny_tools") or ()
            ),
            require_approval=tuple(
                data.get("require_approval") or data.get("approval_tools") or ()
            ),
            timeout_seconds=float(data.get("timeout_seconds", 30.0)),
        )


def _expand(value: str | None) -> str | None:
    """展开 ``${VAR}`` / ``$VAR``（配置里不写死密钥）。"""
    if value is None:
        return None
    return os.path.expandvars(value)


def load_mcp_configs(
    *,
    inline: str | None = None,
    path: str | None = None,
) -> list[MCPServerConfig]:
    """读取 MCP 配置。

    支持三种顶层形状：
    1. ``[{"name": "...", ...}]``
    2. ``{"servers": [...]}``
    3. Claude Code 的 ``{"mcpServers": {"name": {...}}}``

    文件按扩展名选 JSON/YAML；解析失败直接抛错（配置错误应该 fail fast，
    而不是悄悄少接一个 server）。
    """
    if not inline and not path:
        return []

    if inline:
        raw = json.loads(inline)
        source = "AGENTMESH_MCP_SERVERS"
    else:
        config_path = Path(path or "")
        if not config_path.exists():
            raise FileNotFoundError(f"MCP 配置文件不存在: {config_path}")
        text = config_path.read_text(encoding="utf-8")
        if config_path.suffix.lower() in {".yaml", ".yml"}:
            import yaml  # type: ignore[import-untyped]

            raw = yaml.safe_load(text)
        else:
            try:
                raw = json.loads(text)
            except json.JSONDecodeError:
                # 后缀不可靠时给 YAML 一次机会
                import yaml  # type: ignore[import-untyped]

                raw = yaml.safe_load(text)
        source = str(config_path)

    configs = _normalize_config_root(raw)
    names = [cfg.name for cfg in configs]
    duplicates = {name for name in names if names.count(name) > 1}
    if duplicates:
        raise ValueError(f"MCP 配置里 server 名重复: {sorted(duplicates)}（来自 {source}）")
    return configs


def _normalize_config_root(raw: Any) -> list[MCPServerConfig]:
    if isinstance(raw, dict) and "mcpServers" in raw:
        servers = raw.get("mcpServers") or {}
        if not isinstance(servers, dict):
            raise ValueError("mcpServers 必须是对象")
        return [
            MCPServerConfig.from_dict({**value, "name": name})
            for name, value in servers.items()
            if isinstance(value, dict)
        ]

    if isinstance(raw, dict) and "servers" in raw:
        raw = raw.get("servers")

    if not isinstance(raw, Iterable) or isinstance(raw, (str, bytes, dict)):
        raise ValueError("MCP 配置必须是 server 列表，或 {servers/mcpServers: ...}")

    configs: list[MCPServerConfig] = []
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"MCP server 配置项必须是对象: {item!r}")
        configs.append(MCPServerConfig.from_dict(item))
    return configs


def _safe_name(value: str) -> str:
    """把任意名字压成 OpenAI function name 允许的字符集。"""
    cleaned = _NAME_RE.sub("_", value).strip("_")
    return cleaned[:32] or "server"


def mcp_tool_name(server: str, tool: str) -> str:
    """``mcp__<server>__<tool>``，与 Claude Code 的命名习惯对齐。"""
    return f"mcp__{_safe_name(server)}__{_safe_name(tool)}"[:_MAX_TOOL_NAME]


ClientFactory = Callable[[MCPServerConfig], MCPClient]


@dataclass
class _Discovery:
    config: MCPServerConfig
    client: MCPClient | None = None
    tools: list[MCPTool] = field(default_factory=list)
    error: str | None = None


class MCPManager:
    """连接一组 MCP server，发现工具并转换成 Runtime Tool。

    生命周期：
    - ``ensure_started()`` 在第一次 ``run_task`` 时懒连接（失败不阻塞任务，
      只记录到 status，让用户能看到“哪个 server 没接上”）；
    - ``refresh()`` 重新连接（配置/远程服务变更后用）；
    - ``close()`` 在应用关闭时释放子进程/HTTP 连接。

    工具快照是同步读取的，这样 ``AgentService`` 的构建路径（同步方法）不用
    改成 async；真正的连接发生在任务启动前。
    """

    def __init__(
        self,
        configs: Iterable[MCPServerConfig] = (),
        *,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self._configs = list(configs)
        names = [cfg.name for cfg in self._configs]
        if len(names) != len(set(names)):
            raise ValueError(f"MCP server 名重复: {sorted(names)}")
        self._client_factory = client_factory or self._default_client_factory
        self._clients: dict[str, MCPClient] = {}
        self._tools: dict[str, Tool] = {}
        self._server_tools: dict[str, list[str]] = {}
        self._status: dict[str, dict[str, Any]] = {
            cfg.name: {
                "name": cfg.name,
                "transport": cfg.transport,
                "enabled": cfg.enabled,
                "connected": False,
                "tool_count": 0,
                "error": None,
            }
            for cfg in self._configs
        }
        self._lock = asyncio.Lock()
        self._started = False

    # ---- 只读快照 ----
    @property
    def configs(self) -> list[MCPServerConfig]:
        return list(self._configs)

    @property
    def enabled(self) -> bool:
        return any(cfg.enabled for cfg in self._configs)

    def tools_snapshot(self) -> dict[str, Tool]:
        return dict(self._tools)

    def status_snapshot(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self._status.values()]

    def server_tools(self, name: str) -> list[str]:
        return list(self._server_tools.get(name, []))

    # ---- 生命周期 ----
    async def ensure_started(self) -> None:
        if self._started:
            return
        async with self._lock:
            if self._started:
                return
            await self._discover_all()
            self._started = True

    async def refresh(self) -> None:
        async with self._lock:
            await self._close_clients()
            await self._discover_all()
            self._started = True

    async def close(self) -> None:
        async with self._lock:
            await self._close_clients()
            self._started = False

    async def _close_clients(self) -> None:
        for client in self._clients.values():
            try:
                await client.close()
            except Exception:  # noqa: BLE001 - 关闭失败不应阻塞其余清理
                pass
        self._clients.clear()
        self._tools.clear()
        self._server_tools.clear()
        for status in self._status.values():
            status.update(connected=False, tool_count=0)

    # ---- 发现 ----
    async def _discover_all(self) -> None:
        enabled = [cfg for cfg in self._configs if cfg.enabled]
        discoveries = await asyncio.gather(
            *(self._discover_one(cfg) for cfg in enabled), return_exceptions=True
        )

        for cfg in self._configs:
            if not cfg.enabled:
                self._status[cfg.name].update(
                    connected=False, tool_count=0, error=None
                )

        for cfg, item in zip(enabled, discoveries, strict=False):
            if isinstance(item, BaseException):
                self._status[cfg.name].update(
                    connected=False, tool_count=0, error=str(item)
                )
                continue
            if item.error is not None or item.client is None:
                self._status[cfg.name].update(
                    connected=False, tool_count=0, error=item.error or "连接失败"
                )
                continue

            self._clients[cfg.name] = item.client
            public_names: list[str] = []
            for mcp_tool in item.tools:
                public = self._unique_tool_name(cfg.name, mcp_tool.name)
                self._tools[public] = self._build_tool(cfg, item.client, mcp_tool, public)
                public_names.append(public)
            self._server_tools[cfg.name] = public_names
            self._status[cfg.name].update(
                connected=True, tool_count=len(public_names), error=None
            )

    async def _discover_one(self, cfg: MCPServerConfig) -> _Discovery:
        client = self._client_factory(cfg)
        try:
            tools = await client.list_tools()
        except Exception as exc:  # noqa: BLE001 - 单个 server 失败不拖垮其他 server
            try:
                await client.close()
            except Exception:  # noqa: BLE001
                pass
            return _Discovery(config=cfg, error=f"{type(exc).__name__}: {exc}")

        kept = [
            tool
            for tool in tools
            if self._allowed(cfg, tool.name) and not self._denied(cfg, tool.name)
        ]
        return _Discovery(config=cfg, client=client, tools=kept)

    @staticmethod
    def _allowed(cfg: MCPServerConfig, tool_name: str) -> bool:
        if not cfg.tool_allowlist:
            return True
        return any(fnmatch.fnmatch(tool_name, pat) for pat in cfg.tool_allowlist)

    @staticmethod
    def _denied(cfg: MCPServerConfig, tool_name: str) -> bool:
        return any(fnmatch.fnmatch(tool_name, pat) for pat in cfg.tool_denylist)

    def _unique_tool_name(self, server: str, tool: str) -> str:
        base = mcp_tool_name(server, tool)
        candidate = base
        index = 2
        while candidate in self._tools:
            suffix = f"_{index}"
            candidate = base[: _MAX_TOOL_NAME - len(suffix)] + suffix
            index += 1
        return candidate

    def _requires_approval(self, cfg: MCPServerConfig, tool_name: str) -> bool:
        if cfg.require_approval:
            return any(
                fnmatch.fnmatch(tool_name, pat) or fnmatch.fnmatch(f"{cfg.name}/{tool_name}", pat)
                for pat in cfg.require_approval
            )
        # 远程 server 默认更谨慎；本地 stdio server 默认放行（与 Claude Code 的
        # local scope 类似，用户显式配了 command 就视为可信来源）。
        return cfg.transport in {"sse", "http"}

    def _build_tool(
        self,
        cfg: MCPServerConfig,
        client: MCPClient,
        mcp_tool: MCPTool,
        public_name: str,
    ) -> Tool:
        async def call(**kwargs: Any) -> Any:
            try:
                return await asyncio.wait_for(
                    client.call_tool(mcp_tool.name, kwargs),
                    timeout=cfg.timeout_seconds,
                )
            except TimeoutError as exc:
                raise RuntimeError(
                    f"MCP 工具 {cfg.name}/{mcp_tool.name} 超时"
                    f"（{cfg.timeout_seconds}s）"
                ) from exc

        return Tool(
            name=public_name,
            description=(
                f"[MCP server={cfg.name}] {mcp_tool.description or mcp_tool.name}"
            ),
            parameters=mcp_tool.parameters or {"type": "object", "properties": {}},
            function=call,
            requires_approval=self._requires_approval(cfg, mcp_tool.name),
        )

    # ---- 默认 transport 工厂 ----
    @staticmethod
    def _default_client_factory(cfg: MCPServerConfig) -> MCPClient:
        if cfg.transport == "stdio":
            return StdioMCPClient(
                command=cfg.command or "",
                args=list(cfg.args),
                env=cfg.env,
                cwd=cfg.cwd,
            )
        return RemoteMCPClient(
            cfg.url or "",
            transport="sse" if cfg.transport == "sse" else "http",
            headers=dict(cfg.headers),
            timeout=cfg.timeout_seconds,
        )
