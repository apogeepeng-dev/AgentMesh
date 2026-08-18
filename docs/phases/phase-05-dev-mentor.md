# Phase 05 模块详解（dev-mentor 讲解）

> 带徒弟模式：Phase 2 给了 Agent"会思考"的能力，Phase 4 教会它"协作"，Phase 5 给它装上"手"——**工具（MCP）**。
> 核心一句话：**Agent 不能只空谈，得能查资料、操作文件、调外部服务；MCP 让这一切"第三方零改造"接入。**

---

## 0. 与前一阶段的承接（承上）

Phase 2 就定义了 `Tool`/`ToolManager`/`ToolCallEngine`，但那时 Agent 的 `ToolManager` 是**空的**——有"工具系统"的骨架，没有真正的工具。Phase 4 把 Agent 编排成图，但每个 Agent 依然"只能说话不能动手"。

Phase 5 解决"动手"问题，做三件事：
1. **抽取 `ToolProcessor`**：把工具执行从 Agent 里抽成独立生命周期。
2. **接入 MCP**：定义 `MCPClient` 契约 + 真实 stdio 实现，让任何 MCP server 的工具能被发现、调用、追踪。
3. **加安全**：白名单 + 高危工具审批标记。

---

## 1. MCP 是什么：统一工具接入协议

### 是什么 / 用来干什么
MCP（Model Context Protocol）是 Anthropic 提的**工具接入标准协议**，就像 USB：不管设备（工具）是什么牌子，只要遵循 MCP，就能被任何客户端（Agent）插上即用。

### 关键价值（§3.3 的边界）
| 关注点 | 归属 |
|---|---|
| 工具怎么接入 | MCP（统一协议） |
| 单个 Agent 怎么调用工具 | ToolManager/ToolProcessor |

**第三方工具零改造接入**：一个别人写的 MCP server（比如数据库只读查询），我们不用读它的代码、不用写适配器，直接用官方 SDK 连上，`list_tools()` 就能发现它的工具。

### 类比
MCP = 手机充电协议。以前每个手机牌子一种充电口（私有 SDK），现在统一 USB-C（MCP 协议），一根线（MCPClient）通吃所有设备（MCP server）。

---

## 2. `MCPClient` 契约 + 多 transport（依赖倒置）

### 关键设计：契约模块不 import SDK
```python
# mcp_client.py —— 契约（不 import mcp SDK）
class MCPClient(ABC):
    async def list_tools(self) -> list[MCPTool]: ...
    async def call_tool(self, name, arguments) -> Any: ...
    async def close(self) -> None: ...

# mcp_stdio.py —— 真实实现（才 import mcp）
class StdioMCPClient(MCPClient):
    ...
```

这是**依赖倒置**的又一例：业务代码依赖 `MCPClient` 抽象，不依赖 `mcp` SDK。好处：
- 换 transport（stdio→SSE→HTTP）只加一个实现类，业务零改动。
- 测试用 `MockMCPClient`，生产用 `StdioMCPClient`，同一个接口两处复用。

**类比**：你的电脑（业务）依赖"USB 接口"（`MCPClient` 契约），不依赖某个具体设备（SDK）。插 U 盘还是插键盘（换 transport），电脑的代码都不用改。

---

## 3. MCP 工具 → Runtime Tool 的桥（`mcp_tools_to_runtime_tools`）

### 是什么 / 用来干什么
MCP 的 `list_tools()` 返回 MCP 自己的 `Tool` 结构（name/description/input_schema），而我们的 Agent 用的是自己的 `Tool` 结构（name/description/parameters/function）。这个函数是**翻译器**。

### 关键代码
```python
async def mcp_tools_to_runtime_tools(client: MCPClient) -> list[Tool]:
    tools = []
    for mt in await client.list_tools():
        tools.append(Tool(
            name=mt.name,
            description=mt.description,
            parameters=mt.parameters,
            function=_wrap_call(client, mt.name),   # function = 对 call_tool 的封装
        ))
    return tools

def _wrap_call(client, name):
    async def fn(**kwargs):
        return await client.call_tool(name, kwargs)
    return fn
```

**核心洞察**：MCP 工具的 `function` 不是一个真实函数，而是"转发给 `client.call_tool`"的闭包。这样 Agent 调用工具时，走的还是 `ToolManager.execute(tool_call)` 的老路，完全**无感知**这个工具来自 MCP 还是本地。

**类比**：就像"云打印"——你在本地点"打印"（调 Tool.function），实际打印任务被转发到远程打印机（MCP server）。你不需要关心打印机在哪。

---

## 4. `ToolProcessor`：抽取执行生命周期（§9.2）

### 是什么 / 用来干什么
Phase 2 里，工具执行是内联在 `Agent._act_on_tools` 的几行代码。Phase 5 把它抽成独立类，加上了完整生命周期。

### 关键代码 + 生命周期
```python
class ToolProcessor:
    async def process_tool_calls(self, tool_calls):
        for call in tool_calls:
            self.event_stream.create_event(TOOL_CALL, {...})      # ① 发事件（追踪开始）
            if self.on_before: await self.on_before(call)          # ② before hook
            result = await self._execute(call)                     # ③ 执行（可超时）
            if result.error and self.on_error:                     # ④ error hook
                await self.on_error(call, result)
            elif self.on_after: await self.on_after(call, result)  # ⑤ after hook
            self.event_stream.create_event(TOOL_RESULT, {...})     # ⑥ 发事件（追踪结束）
```

**五个关注点**：事件追踪、before hook、执行、after/error hook、超时。其中"事件即追踪"——每次调用都留 `tool_call`/`tool_result` 两条事件（含耗时、参数、结果），这是 §9.3 "Trace" 的实现基础。

### 为什么"抽取"是重要的一步？
把逻辑从 `Agent` 里抽出来，`Agent` 就变薄了（只做"要不要调工具"的判断），工具执行的生命周期（校验/超时/hook/追踪）集中在 `ToolProcessor`。**单一职责**：Agent 管循环，ToolProcessor 管工具。

### 技术栈在这里发挥的作用
- **`asyncio.wait_for`**：给工具加超时。工具可能卡死（网络/死循环），`wait_for` 让它在超时后返回错误而不是永久挂起 Agent。

---

## 5. 权限：白名单 + 高危审批标记（§9.3）

### 关键设计：白名单在"发现"层过滤
```python
class ToolManager:
    def __init__(self, tools=(), allowlist=None):
        self._allowlist = frozenset(allowlist) if allowlist is not None else None

    def get_tools(self):
        tools = list(self._tools.values())
        if self._allowlist is not None:
            tools = [t for t in tools if t.name in self._allowlist]
        return tools
```

**为什么在"发现"层过滤，而不是"执行"层？** 因为 Agent 只会调用 `get_tools()` 返回的、模型能看到的那批工具。在发现层就过滤掉，模型**根本不知道**有"删除数据库"这个工具存在——**根本看不到，自然调不到**，这是比"执行时拦截"更彻底的安全。

**类比**：餐厅的隐藏菜单。白名单外的工具就像"员工才知道的后厨危险操作"，菜单（`get_tools`）上根本不展示，顾客（模型）无从点起。

### `requires_approval` 标记
```python
@dataclass
class Tool:
    ...
    requires_approval: bool = False  # 高危工具需人工审批
```
Phase 5 只做**标记**（数据模型 + `requires_approval(name)` 查询），真正"暂停→人工审批→恢复"的流程留 Phase 10（HITL）。**先把契约埋好，审批流后接**——又是"接口先行"。

---

## 6. `StdioMCPClient`：真实 SDK 集成

### 关键代码：`AsyncExitStack` 管理生命周期
```python
async def _ensure_session(self):
    if self._session is None:
        stack = AsyncExitStack()
        read, write = await stack.enter_async_context(stdio_client(self._params))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        self._stack = stack
        self._session = session
    return self._session
```

**为什么用 `AsyncExitStack`？** 因为 `stdio_client` 和 `ClientSession` 都是**异步上下文管理器**（`async with`），但 `StdioMCPClient` 的 `list_tools`/`call_tool` 是**独立的方法调用**，不能一直包在 `async with` 里。`AsyncExitStack` 让你"延迟进入上下文、稍后统一退出"——第一次调用时进入两个上下文，`close()` 时一次性退出。

**类比**：`AsyncExitStack` 像"记账本"——你把多个需要配对"打开/关闭"的资源记在账上，最后喊一声"收工"（`aclose()`）就全部关掉，不用每个都手动配对。

### 技术栈在这里发挥的作用
- **`mcp` 官方 SDK**：`stdio_client`（拉起子进程 + stdio 传输）、`ClientSession`（MCP 协议会话）。选官方 SDK 而不是手搓 JSON-RPC，是因为 MCP 协议细节多（初始化握手、能力协商、错误码），手搓容易踩坑。
- **`anyio`（SDK 内部）**：处理跨平台子进程和异步 IO。

---

## 7. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant A as Agent
    participant TP as ToolProcessor
    participant TM as ToolManager
    participant MC as MCPClient(stdio)
    participant S as MCP Server 子进程

    A->>TP: process_tool_calls([call])
    TP->>TP: 发 tool_call 事件
    TP->>TM: execute(call)
    TM->>MC: tool.function(**args) → call_tool(name, args)
    MC->>S: JSON-RPC call_tool（stdio）
    S-->>MC: CallToolResult
    MC-->>TM: 结果
    TM-->>TP: ToolResult
    TP->>TP: 发 tool_result 事件
    TP-->>A: [ToolResult]
```

---

## 8. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| `MCPClient` 抽象 + stdio 实现 | 依赖倒置 + 适配器模式 | Phase 6 SSE/HTTP transport |
| MCP 工具 → Runtime Tool 转换 | 适配器/桥接 | Phase 6 browser/filesystem server |
| `ToolProcessor` 生命周期 | 责任链/模板方法 | Phase 10 审批 hook 接入 |
| 白名单发现层过滤 | 最小权限原则 | Phase 10 RBAC |
| `AsyncExitStack` | 资源生命周期管理 | Phase 12 连接池 |

---

## 9. 当前不足（启下）

1. **Agent 还没自动接 MCP**：`AgentService`/`AgentRuntime` 的 `ToolManager` 仍是空的——MCP 工具注册进 Agent 的接线（"连 server → 转 Tool → 注册"）还没串起来。→ 后续接线。
2. **只有 stdio + echo**：SSE/HTTP transport、真实 search/browser/filesystem/comfyui server 未做。→ Phase 6/7。
3. **模型不能看图**：还没有 image content、Vision Agent、OCR。→ **Phase 6 Multimodal/VLM**。
4. **审批流未接**：`requires_approval` 只是标记。→ Phase 10。

## 下一步建议

1. **亲手跑一次 stdio 集成**：`cd backend && .venv\Scripts\python -m pytest tests/test_mcp_stdio.py -s`，看它真实拉起 `echo_server.py` 子进程、发现工具、调用回显——体会"真实 MCP 协议"而非 mock。
2. **给 echo_server 加一个工具**：在 `mcp-servers/echo_server.py` 里再加一个 `@server.tool()`（比如 `add(a, b)`），看 `list_tools` 是否多出一个工具——体会"server 加工具，客户端零改动"。
3. **进入 Phase 6**：让模型能"看图"（多模态/VLM/OCR）。

有什么不明白的地方吗？
