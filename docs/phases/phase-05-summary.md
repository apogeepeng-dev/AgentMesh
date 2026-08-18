# Phase 05 总结

> MCP / Tool System：统一工具接入——让 Agent 从"空谈"变"能动手"，且第三方工具零改造接入。

## 与前一阶段的承接（承上）

- Phase 2 定义了 `Tool`/`ToolManager`/`ToolCallEngine`，但 Agent 的 `ToolManager` 一直是**空的**（`Agent._act_on_tools` 里直接调 `tool_manager.execute`，无工具可调）。
- Phase 4 把 Agent 编排成图，但每个节点 Agent 依然"只能空谈"——没有工具能查资料、操作文件、调外部服务。
- **本阶段**补齐工具链路：① 抽取 `ToolProcessor`（把 Phase 2 里内联在 `Agent._act_on_tools` 的执行逻辑变成独立生命周期）；② 定义 `MCPClient` 契约 + 真实 stdio 实现，让**任何 MCP server**（第三方零改造）的工具能被发现、注册、调用、追踪；③ 给 `ToolManager` 加权限/白名单/审批标记。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `runtime/tool/mcp_client.py` | `MCPClient` 契约 + `MCPTool` + `mcp_tools_to_runtime_tools`（MCP 工具→Runtime Tool） |
| `runtime/tool/mcp_stdio.py` | `StdioMCPClient`（封装官方 mcp 2.0 SDK，stdio transport） |
| `runtime/tool/processor.py` | `ToolProcessor`（执行生命周期 + hook + 超时 + 事件追踪） |
| `mcp-servers/echo_server.py` | 内置 MCP server（`MCPServer` + `@tool`，stdio 运行） |

### 修改文件

- `runtime/tool/base.py`：`Tool` 加 `requires_approval` 字段
- `runtime/tool/registry.py`：`ToolManager` 加白名单过滤 + `requires_approval()`
- `runtime/core/agent.py`：`Agent` 委托 `ToolProcessor.process_tool_calls`（移除内联的 `_act_on_tools`/`_tool_result_data`）
- `pyproject.toml` / `environment.yml`：加 `mcp>=2.0`

### 关键接口 / 类

- `MCPClient(ABC)`：`list_tools() -> list[MCPTool]` / `call_tool(name, arguments)` / `close()`
- `StdioMCPClient(command, args)`：真实 stdio 实现（`AsyncExitStack` 管理会话生命周期）
- `mcp_tools_to_runtime_tools(client) -> list[Tool]`：MCP 工具 → 可注册的 Runtime Tool
- `ToolProcessor(tool_manager, event_stream, timeout_seconds, on_before/on_after/on_error)` → `process_tool_calls(tool_calls)`
- `ToolManager(allowlist=...)`：`get_tools()` 白名单过滤 + `requires_approval(name)`

### 关键设计决策

1. **MCPClient 契约 + 多 transport 解耦**：契约模块 `mcp_client.py` **不 import `mcp` SDK**，真实实现 `mcp_stdio.py` 才 import。换 transport（stdio→SSE/HTTP）只加实现，业务零改动。
2. **MCP 工具 → Runtime Tool 的桥**：`mcp_tools_to_runtime_tools` 把 MCP 的 `list_tools()` 结果包成 `Tool`（`function` = 对 `call_tool` 的封装），直接注册进 `ToolManager`——Agent 完全无感知"这个工具来自 MCP 还是本地"。
3. **ToolProcessor 抽取**：把 Phase 2 内联在 Agent 里的工具执行抽成独立生命周期（发 tool_call 事件 → on_before → 执行/超时 → on_after/on_error → 发 tool_result 事件），事件即追踪。
4. **白名单在"发现"层过滤**：`get_tools()` 只返回白名单内工具，模型看不到、也调不到未授权工具（防御性）。
5. **真实 SDK 集成用 stdio**：`StdioMCPClient` 拉起 MCP server 子进程走 stdio，是 MCP 最通用的 transport；用 `AsyncExitStack` 优雅管理 `stdio_client` + `ClientSession` 两个异步上下文。

### 说明（诚实记录的范围取舍）

- 只做了 **stdio** transport（SSE/HTTP 后置）。
- 内置 server 只做了 **echo**，真正的 search/browser/filesystem 等（§9.4）后置到 Phase 6/7。
- `requires_approval` 只是**标记**，审批流（暂停→人工→恢复）未接，留 Phase 10。
- Agent 尚未**自动注册 MCP 工具**：`AgentService`/`AgentRuntime` 仍是空 `ToolManager`，MCP 工具的接线（连接 server → 注入 tools）在 Phase 6 一并做。

## 验证结果

- pytest：`87 passed` ✅（新增 10：mcp_client 2 + 权限 3 + processor 4 + stdio 集成 1）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 52 source files` ✅
- git：P5.1–P5.4 共 4 个 commit（`593ee53`→`81fd9b4`）✅

### 遇到并解决的问题

- mcp 2.0.0 API 重构（`FastMCP`→`MCPServer`，字段 `input_schema` snake_case）→ 逐一探查字段名后对齐。
- ruff UP041 `asyncio.TimeoutError` 是内置 `TimeoutError` 的别名 → 改 `TimeoutError`。
- stdio 子进程测试：`sys.executable` 定位 venv python，`Path.parents[2]` 定位 repo-root 的 server 脚本。

## 数据流（本阶段视角）

```mermaid
flowchart LR
  A[Agent] --> TP[ToolProcessor]
  TP -->|tool_call/tool_result 事件| E[EventStream]
  TP --> TM[ToolManager]
  TM -->|本地 Tool| F[Tool.function]
  TM -->|MCP Tool| MC[MCPClient]
  MC --> MS[MCP Server 子进程]
  MS --> ET[外部工具/服务]
```

## 当前不足（启下）

1. **Agent 还没接上 MCP**：`AgentService`/`AgentRuntime` 的 `ToolManager` 仍是空的，MCP 工具尚未自动注册进 Agent。→ 后续接线。
2. **只有 stdio + echo**：SSE/HTTP transport、真实 search/browser/filesystem/comfyui server 未做。→ Phase 6/7。
3. **多模态缺失**：模型还不能看图（image content）、没有 Vision Agent/OCR。→ **Phase 6 Multimodal/VLM**。
4. **审批流未接**：`requires_approval` 只是标记。→ Phase 10 HITL。

## 下一步

- Phase 6：Multimodal / VLM（Model 支持 image content、Vision Agent、OCR、ImageOperator.observe）。
- 前置依赖：✅ Phase 5 已就绪（工具链路贯通；`ContentPart`/`ImageContentPart` 契约 Phase 2 已备）。
