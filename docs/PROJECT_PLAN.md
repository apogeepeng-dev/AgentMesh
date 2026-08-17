# Multimodal Multi-Agent Platform — 详细项目执行方案

> 面向 AI Agent Engineer / LLM Engineer / Agent Infra Engineer 实习/校招简历的可落地项目
>
> 设计基准：ByteDance **UI-TARS Desktop** 源码（已下载至 `E:\code\UI-TARS-desktop-main` 并逐文件研读）
>
> 一句话定位：**"借鉴 UI-TARS Desktop 里 `multimodal/tarko` 框架的 Agent Runtime 思想，用 Python 自研一套解耦的 Agent 执行内核，用 LangGraph 做多智能体编排，用 MCP 做统一工具接入，最终交付一个带完整 Observability / Memory / RAG / HITL 的多模态 Multi-Agent Web 平台。"**

---

## 0. 核心结论（TL;DR）

| 问题 | 结论 |
|---|---|
| 本项目是什么 | 一个**多模态多智能体平台**，后端 FastAPI + 自研 Agent Runtime + LangGraph 编排，前端 React |
| Agent Runtime 是什么 | **自研、独立、可复用的单 Agent 执行内核**（观察→思考→行动循环），负责 Model/Tool/Operator/Memory/Event/State/Retry，**不依赖任何编排框架** |
| LangGraph 是什么 | **Workflow / Multi-Agent 编排层**，把多个 Runtime Agent 当节点编排成图 |
| 与 UI-TARS 的关系 | **借思想、不抄代码**。UI-TARS 有两代架构：旧版 `packages/ui-tars`（GUI Agent）与新版 `multimodal/tarko`（通用 Agent Runtime）。本项目主要借鉴**新版 tarko 框架**（事件流、ToolCallEngine 策略、Environment 抽象、分层继承），用 Python 重写，并补上 UI-TARS 没有的 Memory/RAG/多智能体/企业级 RBAC |
| 最大卖点 | **清晰的分层边界**（Runtime ≠ Workflow ≠ Tool/MCP ≠ Operator ≠ Model ≠ Memory ≠ Observability）+ **完整 Agent Infra** |
| MVP 规模 | 单个开发者 8–12 周可完成，模型调用用薄封装（不套 LangChain） |

---

## 1. 项目定位

- **项目名**：**AgentMesh**（多模态多智能体平台），仓库根目录 `E:\code\AgentMesh`。
- **形态**：可通过 Web 前端访问的 **Agent 服务后端 + SPA 前端 + Docker Compose** 完整产品（不是脚本、不是 demo notebook）。
- **领域**：多模态 Agent —— 能看图、能操作浏览器/电脑/文件、能生成并自检图片、能查知识库。
- **技术主线**：Agent Infra（Agent Runtime / Multi-Agent / Observability / MCP）优先于业务功能；业务（图片生成、知识库）是**证明 Infra 能力**的载体。
- **目标读者**：简历评审、技术面试官。

---

## 2. 项目目标

### 2.1 功能目标（MVP 必达）
1. 用户创建 Task（文本 + 图片），平台调度多智能体协作完成。
2. 三大 Demo（见 §21）：图像生成自检、网页任务自动化、企业知识库问答 + HITL。
3. 全链路实时流式回放：Thinking / Planning / Tool Call / Agent Switching / Image Generation / Critic / Retry / Final Result。
4. 完整 Trace、Token/Cost、Latency、Error 统计。

### 2.2 架构目标（简历卖点）
1. **自研独立 Agent Runtime**，与编排框架、执行环境、模型、工具完全解耦。
2. **LangGraph 只做编排**，绝不当 Runtime 用。
3. **MCP 作为唯一工具协议**，第三方工具零改造接入。
4. **事件流作为系统唯一事实源**，同时驱动前端渲染、上下文/记忆构建、持久化、回放、审计、成本核算。
5. **Human-in-the-loop** 原生支持（暂停/确认/恢复）。
6. 保留移动端/桌面端扩展能力。

### 2.3 非目标（防范围蔓延）
- 不做多租户 SaaS（单租户起步，预留字段）。
- 不训练/微调模型。
- 不做生产级分布式调度（K8s/消息队列集群）——Docker Compose 单机即可。

---

## 3. 总体架构

### 3.1 分层图

```
┌─────────────────────────────────────────────────────────────┐
│  Frontend (React + TS)      Chat / Trace / Workflow / HITL   │
└──────────────────────────────┬──────────────────────────────┘
                               │ SSE / WebSocket + REST
┌──────────────────────────────▼──────────────────────────────┐
│  API Gateway (FastAPI)                                        │
│   auth / task / session / memory / rag / tools / trace /     │
│   approval / file / stream                                    │
└──────────────┬───────────────────────────────┬───────────────┘
               │                               │
┌──────────────▼──────────────┐   ┌────────────▼───────────────┐
│  Agent Service (编排入口)     │   │  Auth / RBAC / RateLimit   │
│  - 选 Workflow               │   │  Security / Permission      │
│  - 注入 Runtime 工厂          │   └────────────────────────────┘
└──────────────┬──────────────┘
               │
┌──────────────▼───────────────────────────────────────────────┐
│  Workflow Engine = LangGraph (多智能体编排)                    │
│   Planner → Research → Vision → Image → Critic → (refine loop) │
│   每个节点 = 一个 Runtime Agent（由 AgentFactory 构造）         │
└──────────────┬───────────────────────────────────────────────┘
               │ 调用
┌──────────────▼───────────────────────────────────────────────┐
│  Agent Runtime (自研内核，核心卖点，参考 tarko 框架)            │
│   Agent → BaseAgent → AgentRunner(LLMProcessor/ToolProcessor/ │
│   LoopExecutor/StreamAdapter) → ExecutionController →         │
│   EventStream → ToolManager → MessageHistory → Model          │
└──────┬──────────┬──────────┬──────────┬──────────┬────────────┘
       │          │          │          │          │
┌──────▼───┐ ┌────▼─────┐ ┌──▼──────┐ ┌─▼───────┐ ┌▼────────────┐
│ MCP/Tool │ │ Operator │ │ Model   │ │ Memory  │ │ Observability│
│ 层       │ │ 层       │ │ Provider│ │ (Redis/ │ │ (EventBus→   │
│ (stdlib/ │ │(Browser/ │ │ (OpenAI/│ │ PG/Qdrant│ │  TraceStore) │
│ SSE/HTTP)│ │Computer/ │ │ Claude/ │ │)        │ │              │
│          │ │ File/Img)│ │ 本地VLM │ │         │ │              │
└──────────┘ └──────────┘ └─────────┘ └─────────┘ └──────────────┘
```

### 3.2 一条请求的生命周期（高层）

```
用户创建 Task → API 鉴权/落库 → AgentService 起 Workflow (LangGraph)
→ Supervisor 选 Planner → 拆解子任务 → 分发到 Agent 节点
→ 每个节点 = AgentFactory 构造 Runtime Agent（注入 Model+Operator+Tools+Memory）
→ Runtime Agent 跑 Observe→Think→Act 循环，每个动作发 Event
→ EventBus 广播：LangGraph checkpoint / Trace 持久化 / 前端 SSE / 成本统计
→ 需要人工确认时挂起 → 前端弹审批 → 恢复/终止
→ 任务结束 → FinalResult 落库 + 产物管理
```

### 3.3 关键边界（本项目最重要的设计主张）

| 关注点 | 归属 | 为什么 |
|---|---|---|
| 单 Agent 怎么循环执行 | Agent Runtime | 可复用、可单测、与编排无关 |
| 多个 Agent 怎么协作/分支/循环 | LangGraph | 图语义 + checkpoint + interrupt |
| 工具怎么接入 | MCP | 统一协议，第三方零改造 |
| 动作怎么落到环境 | Operator | 执行环境解耦 |
| 模型怎么调 | Model Provider | 薄封装，可换供应商 |
| 状态/历史怎么存 | Memory + State | 短期/长期分离 |
| 发生了什么 | EventBus + Observability | 事件流是唯一事实源 |

---

## 4. UI-TARS Desktop 源码调研结论（设计依据，已逐文件研读）

> 本节基于对 `E:\code\UI-TARS-desktop-main` 的实际源码阅读，纠正了此前仅凭 README/检索的若干误解。

### 4.1 关键纠正：UI-TARS 有两代架构

| | 旧版（GUI Agent） | 新版（通用 Agent Runtime） |
|---|---|---|
| 位置 | `packages/ui-tars/sdk`、`packages/ui-tars/operators` | `multimodal/tarko/*`、`multimodal/agent-tars/*`、`multimodal/omni-tars/*` |
| 核心类 | `GUIAgent`、`Operator`(screenshot/execute)、`ActionSpace` | `Agent`→`MCPAgent`→`AgentTARS`、`AgentRunner`、`AgentEventStream`、`ToolCallEngine`、`Environment` |
| 用途 | 用 VLM 做屏幕/浏览器 GUI 自动化 | 通用多模态 Agent（浏览器+文件+搜索+代码+MCP） |
| 事件 | 简单 onData 回调 | 17 种强类型事件流（唯一事实源） |
| 工具调用 | 动作空间文本解析 | ToolCallEngine 三策略（native/prompt/structured_outputs） |

**结论**：本项目要借鉴的是**新版 `multimodal/tarko` 框架**（它才是"Agent Runtime"内核），旧版 `packages/ui-tars` 只借鉴其 **Operator 抽象 + 坐标归一化 + 动作空间**思想。

### 4.2 真正值得借鉴的设计（附源码路径）

1. **三层继承 `Agent → MCPAgent → AgentTARS`**（`tarko/agent`、`tarko/mcp-agent`、`agent-tars/core`）
   - 基座 `Agent` 提供循环/事件/工具/历史；`MCPAgent` 加 MCP server 管理；`AgentTARS` 加 Environment（浏览器/文件/搜索）。**"能力逐层叠加、内核稳定"是本项目分层的范本。**

2. **`AgentRunner` 作为组合根**（`tarko/agent/src/agent/agent-runner.ts` + `runner/`）
   - 内部拆成四个子组件：`LLMProcessor`（调模型）、`ToolProcessor`（执行工具）、`LoopExecutor`（循环）、`StreamAdapter`（事件流→AsyncIterable）。**职责细分、可替换，是本项目 Runtime 的骨架。**

3. **事件流是唯一事实源**（`tarko/agent-interface/src/agent-event-stream.ts` + `agent/src/agent/event-stream.ts`）
   - `AgentEventStreamProcessor` + `BaseEvent`（id/type/timestamp）+ 17 种事件 + `subscribe/subscribeToTypes/subscribeToStreamingEvents`。`MessageHistory` 每次迭代从事件流**重建** LLM 消息；UI/持久化都是事件消费者。**这是本项目 Observability 与 Memory 的核心借鉴。**

4. **`ToolCallEngine` 策略模式**（`tarko/agent-interface/src/tool-call-engine.ts` + `agent/src/tool-call-engine/`）
   - 三种引擎：`native`（OpenAI function calling）、`prompt_engineering`（工具内联进 prompt + `<tool_call>` 标签 + 状态机解析）、`structured_outputs`（JSON schema）。**让不原生支持 function-call 的模型也能用工具，不改一行 Agent 代码。**

5. **`ToolManager` 与 `ToolProcessor` 分工**（`agent/src/agent/tool-manager.ts` + `runner/tool-processor.ts`）
   - ToolManager = 注册表（`Map<name, Tool>`），executeTool 捕获异常不抛出；ToolProcessor = 执行生命周期（JSON 解析参数→onBeforeToolCall hook→发 tool_call 事件→执行→onAfterToolCall/onToolCallError→发 tool_result 事件）。

6. **`Environment` 抽象**（`agent-tars/core/src/environments/base/index.ts`）
   - `AgentTARSBaseEnvironment` 提供 `initialize(registerTool, eventStream)`、`getMCPServerRegistry()`、`onEachAgentLoopStart/onBeforeToolCall/onAfterToolCall/onDispose`。**把浏览器/文件/搜索/AIO 沙箱统一成"环境"，Agent 内核与执行环境彻底解耦 —— 这是比旧版 Operator 更高级的抽象，本项目 Operator 层借鉴它。**

7. **`AgentExecutionController`**（`agent/src/agent/execution-controller.ts`）
   - 集中管理 `AbortController`（abort signal 贯穿 LLM 调用与工具调用）+ 状态（IDLE/EXECUTING/ABORTED/ERROR）+ 防并发。

8. **MCP 多 transport + glob 过滤**（`packages/agent-infra/mcp-client/src/index.ts`）
   - `activate()` 按结构特征选 transport：`command`→stdio、`url`+type→SSE/StreamableHTTP、`mcpServer`→InMemory；工具用 minimatch `allow`→`block` 过滤；每 server 可设 timeout。

9. **`context-engineer`**（`tarko/context-engineer/src/node/`）
   - `ImageProcessor`（base64→webp 压缩省 token）、`ContextReferenceProcessor`（`@file:`/`@dir:` 引用展开 + 路径穿越防护）、`WorkspacePack`（目录→XML）。**对应本项目的 Memory/上下文工程。**

10. **服务端分层**（`tarko/agent-server-next/src/`）
    - `controllers`（薄控制）→ `routes` → `services`（AgentSession/AgentSessionPool/AgentSessionFactory、SandboxManager/Scheduler）→ `dao`（IDAOFactory + SQLite/MongoDB 实现）→ `middlewares`（auth/access-log/error-handling/request-id/session-restore）→ `hooks`（HookManager）。**这是本项目 FastAPI 后端的直接参照。**
11. **omni-tars 组合式架构**（`multimodal/omni-tars/`）
    - `ComposableAgent`/`AgentPlugin`/`AgentComposer`（插件化 hook 扇出 + system prompt 拼接）+ `ComposableToolCallEngine`/`ToolCallEngineProvider`（priority + canHandle 选引擎）。真实优先级 MCP=100 > GUI=90 > Code=80。

### 4.3 旧版 `packages/ui-tars` 值得借鉴的部分

- **`Operator` 接口**（`sdk/src/types.ts`）：`screenshot(): Promise<ScreenshotOutput>` + `execute(params): Promise<ExecuteOutput>`；`static MANUAL.ACTION_SPACES` 声明能力。
- **坐标归一化 `[0,1000]×[0,1000]`**（`sdk/src/constants.ts` `DEFAULT_FACTORS=[1000,1000]`）：模型输出归一化 box，`parseBoxToScreenCoords` 取 box 中心换算成物理像素。
- **动作空间全集**（`sdk/src/constants.ts` SYSTEM_PROMPT）：`click/left_double/right_single/drag/hotkey/type/scroll/wait/finished/call_user`。
- **状态机**（`packages/ui-tars/shared/src/types/agent.ts`）：`StatusEnum = INIT/RUNNING/PAUSE/END/CALL_USER/USER_STOPPED/ERROR` + `ErrorStatusEnum`（截图/调用/执行重试失败、MAX_LOOP 等）。

### 4.4 事实性修正（相对早前检索）

- 截图格式：`nut-js`（电脑）→ **PNG 无损**；`browser-operator` → **JPEG q75**；`browserbase` → PNG。**WebP q80 压缩**在 `agent-tars/core/.../browser-gui-agent.ts`，不是 `ui-tars` operator。
- 模型侧图像缩放 `preprocessResizeImage` 用 **PNG q60** + 版本相关 `MAX_PIXELS_*` 阈值（`shared/src/constants/vlm.ts`）。
- 动作解析器是**正则/字符串切分**（`actionParser.ts`），不是 Python AST；支持 `bc`/`o1` 两种输出模式。
- `packages/agent-infra/shared` 只是遗留工具（`Memory` 环形缓冲、`Message`、`PromiseQueue`），**不是** Agent Runtime。

---

## 5. Agent Runtime 架构（核心，忠实移植 tarko）

### 5.1 设计原则
- Runtime 是"单 Agent 执行内核"，与编排、模型、工具、环境全部解耦，可独立单测。
- **一切副作用通过事件流发出**，Runtime 本身不直接写库、不直接推前端。
- **依赖倒置**：Runtime 依赖抽象接口，具体实现注入。

### 5.2 组件清单（Python 映射）

```
backend/app/runtime/
├── core/
│   ├── agent.py           # Agent: 单 Agent 循环入口（对应 tarko/agent.ts）
│   ├── base_agent.py      # BaseAgent: 全部生命周期 hook（对应 base-agent.ts）
│   ├── agent_runner.py    # AgentRunner: 组合根（对应 agent-runner.ts）
│   ├── execution_controller.py  # 状态机/abort/防并发（execution-controller.ts）
│   ├── runner/
│   │   ├── llm_processor.py     # 调模型（llm-processor.ts）
│   │   ├── tool_processor.py    # 执行工具（tool-processor.ts）
│   │   ├── loop_executor.py     # 循环（loop-executor.ts）
│   │   └── stream_adapter.py    # 事件流→AsyncIterator（stream-adapter.ts）
│   └── error_handler.py   # 重试/降级/熔断（本项目新增）
├── model/
│   ├── base.py            # Model/AgentModel 抽象（model-provider/types.ts）
│   ├── resolver.py        # resolve_model（model-resolver.ts）
│   ├── client.py          # create_client → OpenAI 兼容（llm-client.ts）
│   └── registry.py
├── tool/
│   ├── base.py            # Tool（id/description/schema/function，tool.ts）
│   ├── registry.py        # ToolManager（Map 注册表，tool-manager.ts）
│   ├── engine/
│   │   ├── base.py        # ToolCallEngine 抽象（tool-call-engine.ts）
│   │   ├── native.py      # NativeToolCallEngine
│   │   ├── prompt.py      # PromptEngineeringToolCallEngine
│   │   └── structured.py  # StructuredOutputsToolCallEngine
│   └── mcp_client.py      # MCPClient（多 transport）
├── operator/
│   ├── base.py            # Operator/Environment 抽象（environments/base）
│   ├── browser.py / computer.py / file.py / image.py
├── action/
│   └── parser.py          # ActionParser（借鉴 actionParser.ts）
├── memory/
│   ├── message_history.py # MessageHistory（events→LLM messages，message-history.ts）
│   ├── context_engineer.py# 图像压缩/@file/@dir 展开（context-engineer）
│   ├── short_term.py / long_term.py / conversation.py
└── event/
    ├── events.py          # BaseEvent + 17 种事件（agent-event-stream.ts）
    └── bus.py             # EventStreamProcessor（event-stream.ts）
```

### 5.3 执行循环

```python
async def _run_loop(self, task: Task) -> None:
    self.execution_controller.status = AgentStatus.EXECUTING
    await self.event_stream.send_event(AgentEvent(type="agent_run_start", ...))
    while self._should_continue():                    # 未 FINISH / 未达 max_iterations / 未 abort
        # ① Observe（Environment/Operator）
        observation = await self.operator.observe()
        await self.event_stream.send_event(Event(type="environment_input", content=observation, ...))
        # ② 历史 + 上下文（MessageHistory 从事件流重建 + context_engineer 处理图片）
        messages = self.message_history.to_message_history(engine, system_prompt, tools)
        # ③ Think：调模型（内部强制 stream，StreamAdapter 收口）
        response = await self.llm_processor.process(messages, tools, self.execution_controller.signal)
        await self.event_stream.send_event(Event(type="assistant_message", content=..., ttft_ms=..., ttlt_ms=...))
        # ④ 解析 → ToolCallEngine 决定如何解析模型输出
        parsed = self.tool_call_engine.finalize_stream_processing(state)
        # ⑤ Act：路由到 Tool(MCP) 或 Operator
        if parsed.tool_calls:
            results = await self.tool_processor.process_tool_calls(parsed.tool_calls, ...)
        elif parsed.finished:
            break
        else:
            result = await self.operator.execute(parsed.action)
        # ⑥ 失败重试 / 降级
        # ⑦ 记忆更新（订阅事件流的 MemoryService 自动处理）
    await self.event_stream.send_event(Event(type="agent_run_end", ...))
```

### 5.4 15 个"如何"的答案

| # | 问题 | 实现（对应 tarko 源码） |
|---|---|---|
| 1 | Agent 如何启动 | `AgentRuntime.create(agent_type, config)` 工厂装配依赖（仿 `Agent` 构造函数） |
| 2 | 如何接收任务 | `agent.run(task)` → `AgentRunner` 编排（string / object / streaming 三种重载） |
| 3 | 如何 Observation | `operator.observe()` → 发 `environment_input` 事件（screenshot/text/codebase 元数据） |
| 4 | 如何调 LLM/VLM | `LLMProcessor` → OpenAI 兼容 `chat.completions.create`，内部强制 stream |
| 5 | 如何解析输出 | `ToolCallEngine`（native/prompt/structured_outputs 三选一）解析 |
| 6 | 如何选 Tool | 模型 function-call / `ToolCallEngine` 从输出提取 tool_call |
| 7 | 如何通过 MCP 调工具 | `MCPClient.call_tool(name, args)`（transport 由配置决定） |
| 8 | 如何通过 Operator 执行动作 | `operator.execute(action)` |
| 9 | 如何获取新 Observation | 循环回到 ① |
| 10 | 如何继续循环 | `LoopExecutor` + `max_iterations`（默认 1000）+ abort 检查 |
| 11 | 如何判断完成 | `onBeforeLoopTermination` hook 返回 `{finished: bool}`；或 `finished()` 动作 |
| 12 | 如何失败重试 | `ErrorHandler`（指数退避/重试/降级/熔断）+ `onToolCallError` hook |
| 13 | 如何暂停等人工 | `ExecutionController` → 状态 `APPROVAL_PENDING` → 发审批事件 |
| 14 | 如何恢复 | `ExecutionController.resume(approval)` → 继续循环 |
| 15 | 如何流式返回 | `StreamAdapter` 把事件流转成 `AsyncIterator` → SSE 推前端 |

### 5.5 状态机

```
IDLE → EXECUTING ⇄ (PAUSED / APPROVAL_PENDING) → FINISHED
                ↘ ERROR(带 retry 计数) ↘ ABORTED / MAX_ITERATIONS
```

对应 tarko `AgentStatus = IDLE/EXECUTING/ABORTED/ERROR` + 本项目增加 `PAUSED`/`APPROVAL_PENDING`/`FINISHED`。

### 5.6 生命周期 Hook（扩展点，仿 BaseAgent）

`on_llm_request / on_llm_response / on_llm_streaming_response / on_before_tool_call / on_after_tool_call / on_tool_call_error / on_each_loop_start / on_each_loop_end / on_before_loop_termination / on_prepare_request`。
这些 hook 是本项目接 Observability、HITL、成本统计、mock 测试的**统一入口**，不侵入循环。

---

## 6. LangGraph Workflow 架构

### 6.1 定位
LangGraph 只负责**把多个 Runtime Agent 编排成图**。**节点内部**一律调用 Runtime Agent，LangGraph 不触碰"单 Agent 如何循环"。

### 6.2 状态

```python
class WorkflowState(TypedDict, total=False):
    task: Task
    plan: list[SubTask]
    messages: Annotated[list[dict], operator.add]
    research_result: str | None
    vision_result: VisionResult | None
    images: Annotated[list[ImageResult], operator.add]
    critic: CriticResult | None
    retry_count: int
    final_result: FinalResult | None
    pending_approval: ApprovalRequest | None
```

### 6.3 主图

```mermaid
graph TD
  START([user task]) --> PLANNER[Planner Agent]
  PLANNER --> ROUTE{Supervisor 路由}
  ROUTE -->|检索/网页| RESEARCH[Research Agent]
  ROUTE -->|看图/OCR| VISION[Vision Agent]
  ROUTE -->|生成图| IMAGE[Image Agent]
  RESEARCH --> VISION --> IMAGE --> CRITIC[Critic Agent]
  CRITIC -->|score<阈值 & retry<N| IMAGE
  CRITIC -->|通过| APPROVE{高危?}
  APPROVE -->|是| HITL[Human Approval]
  APPROVE -->|否| FINAL[Finalize]
  HITL --> FINAL
```

### 6.4 与 Runtime 的桥接（节点薄壳）

```python
def build_node(runtime_factory, agent_type):
    async def node(state):
        agent = runtime_factory.create(agent_type, state)
        async for event in agent.run(state["task"]):
            global_event_bus.publish(event)   # 桥接事件到全局流
        return {f"{agent_type}_result": agent.final_output}
    return node
```

> **关键点**：LangGraph 节点只关心"这个 Agent 完成后往 state 写什么"；Agent 内部事件通过全局 EventBus 统一对外流式输出。这就是"编排层"与"执行层"的清晰解耦。

---

## 7. Multi-Agent 架构

### 7.1 Agent 清单

| Agent | 职责 | 依赖 |
|---|---|---|
| **Planner Agent** | 拆解任务、输出子任务计划、选后续 Agent | LLM / 无 Operator / 纯规划（输出 JSON，对应事件 `plan_start/update/finish`） |
| **Research Agent** | Web 搜索、浏览网页、检索知识库 | LLM / Browser Operator / MCP: search、browser、RAG retriever |
| **Vision Agent** | 图片理解、OCR、视觉分析 | VLM / Image Operator / MCP: ocr |
| **Image Agent** | 生成 Prompt、生成/编辑图片 | LLM / Image Operator / MCP: comfyui、image_edit |
| **Critic Agent** | 检查生成结果、评分、给建议 | VLM / Image Operator / 无 |
| **Supervisor** | 管理多 Agent、路由、Retry/Continue/Finish | LLM / 无 |

### 7.2 与 UI-TARS omni-tars 的对比（重要）

UI-TARS 新版的"多能力"实现是 **omni-tars 组合式架构**，本质是**单 Agent 内多插件/多引擎组合，不是多 Agent 协作**：

- **`ComposableAgent extends Agent`**（`omni-tars/core/src/ComposableAgent.ts`）：接收 `plugins`，把每个生命周期 hook 委托给 `AgentComposer` 扇出到所有插件；`initialize()` 里把 `composer.getAllTools()` 注册进 ToolManager。
- **`AgentPlugin` / `AgentComposer`**：插件携带 `name` + `environmentSection`（`MCP_ENVIRONMENT`/`CODE_ENVIRONMENT`/`COMPUTER_USE_ENVIRONMENT`）+ `tools` + 可选 hook；Composer 负责拼接 system prompt、聚合工具、扇出 hook。
- **`ComposableToolCallEngine`**（`core/src/ComposableToolCallEngine.ts`）：按 `priority` 降序排序 `ToolCallEngineProvider`，用 `canHandle(context)`（匹配 tool 名或 `<mcp_env>`/`<code_env>`/`<computer_env>` 标签）按需选引擎。真实优先级：**MCP=100、GUI=90、Code=80**（排序后 MCP→GUI→Code）。流式解析统一由默认（最高优先级）引擎处理（共享 T5 parser），仅在 `finalizeStreamProcessing` 时按 `canHandle` 选引擎收敛。
- **`OmniTARSAgent extends ComposableAgent`**：`getComposableOption()`（`omni-agent/src/options.ts`）把 GUI+MCP+Code 三插件、三引擎 provider 组装起来。

**本项目选择 LangGraph 做真正的多 Agent 编排**，理由：
1. 需求硬约束（§1.2 指定 LangGraph）；
2. 每个 Agent 有独立的 Model/Operator/Tools/Memory/状态，是真正解耦的实体，而非一个 Agent 内的多个引擎；
3. LangGraph 的 checkpoint + interrupt 原生支撑 HITL 与断点恢复。

> 面试区分点：**omni-tars = 单 Agent 多引擎（能力路由）；本项目 = 多 Agent 图编排（实体协作）。**

### 7.3 典型流程

```
User(文本+图片) → Planner(拆解) → [Research + Vision] → Image(生成) → Critic(评分)
  → 不合格 → Image(refine) → Critic ... (≤3 次)
  → 合格 → Final Result
```

### 7.4 可扩展性
新增 `Code/Data/Document Agent` 只需：定义 `Agent` 子类 → `AgentFactory` 注册 → LangGraph 加节点 + 路由。**无需改动 Runtime 内核。**

---

## 8. FastAPI Backend 架构（参照 agent-server-next 分层）

### 8.1 分层（对应 tarko 的 agent-server-next）

```
backend/app/
├── api/routes/        # 对应 routes/（薄路由）
├── api/controllers/   # 对应 controllers/（薄控制，参数绑定）
├── api/schemas/       # Pydantic
├── api/deps.py        # 依赖注入
├── services/          # 对应 services/（AgentSession/AgentSessionPool/AgentSessionFactory/SandboxManager）
├── dao/               # 对应 dao/（IDAOFactory + PostgreSQL 实现）
├── middlewares/       # 对应 middlewares/（auth/access-log/error-handling/request-id/session-restore）
├── hooks/             # 对应 hooks/（HookManager + builtInHooks，事件驱动）
└── core/              # config/db/redis/qdrant/security/logging
```

### 8.2 关键借鉴点

| tarko 概念 | 本项目落地 |
|---|---|
| `AgentSession` / `AgentSessionFactory` / `AgentSessionPool` | 会话生命周期 + Runtime 工厂 + 会话池 |
| `IDAOFactory` + `SQLite/MongoDB DAO` | `IDAOFactory` + PostgreSQL 实现（Repository 模式） |
| `HookManager` + `builtInHooks` | 事件 hook 系统（接 Observability/HITL） |
| `middlewares`（auth/request-id/access-log/error-handling/session-restore） | FastAPI 中间件同构实现 |
| `SandboxManager` / `SandboxScheduler` | 沙箱管理（Phase 2 引入 AIO 沙箱思想） |
| `event-stream.ts` | SSE 流服务 + 事件回放 |

> **关键澄清**：`AgentSession` **不在 Runtime 核心**（`Agent` 类不持有 Session），而在 server 层。它是"会话包装器"：从注册的 agent 构造器建 Agent → 注入 `initialEvents`（从 DAO 恢复历史）→ 订阅事件流（`shouldStoreEvent()` 过滤掉 streaming 类事件，只持久化 durable 事件）→ `run/abort/dispose`。本项目把这一职责放在 `services/session/`，与 §5 的 Runtime 内核严格分离。

### 8.3 调用链

```
API Gateway → AgentService → Runtime(工厂) → LangGraph → Tools/MCP
```

### 8.4 SSE / WebSocket 选择
- **SSE**：Agent 事件流（单向，简单，HTTP 友好，可断线重连）。**主通道**。
- **WebSocket**：可选双向控制（暂停/恢复/审批）。MVP 用 SSE + REST 控制端点替代，Phase 2 上 WS。

---

## 9. MCP / Tool 架构

### 9.1 链路

```
Agent → ToolProcessor → ToolManager → MCPClient → MCP Server → External Tool
```

### 9.2 组件
- **Tool**（`tool/base.py`）：`name/description/schema(JSON Schema)/function`。参数 schema 用 Pydantic 生成 JSON Schema（对应 tarko 的 Zod→JSON Schema）。
- **ToolManager**（`tool/registry.py`）：`Map[name, Tool]`，`register_tool/get_tools/execute_tool`；`execute_tool` 捕获异常返回 `{result, error}` 不抛出（仿 tarko）。
- **ToolProcessor**（`runner/tool_processor.py`）：执行生命周期（JSON 解析参数 → on_before_tool_call → 发 tool_call 事件 → 执行 → on_after_tool_call/on_tool_call_error → 发 tool_result 事件 → abort 检查）。
- **ToolCallEngine**（`tool/engine/`）：**策略模式**，三实现（见 §5.2），让非 function-call 模型也能用工具。
- **MCPClient**（`tool/mcp_client.py`）：封装官方 `mcp` Python SDK，多 transport。

### 9.3 工具注册/发现/调用/校验/权限/重试/追踪

| 问题 | 方案 |
|---|---|
| 注册 | `ToolManager.register_tool` + MCP server 连接后 `list_tools()` 注入 |
| 发现 | `get_tools()` 按权限过滤 |
| 调用 | `ToolProcessor.process_tool_calls` → 本地 Tool 直调 / MCP `call_tool` |
| 参数校验 | JSON Schema（Pydantic）调用前 validate，失败返回结构化错误给模型重试 |
| 权限控制 | RBAC + 工具白名单 + 高危工具 `requires_approval` |
| 失败重试 | `ToolProcessor` 超时/重试（幂等工具才重试）+ `on_tool_call_error` |
| Trace | 每次调用发 `tool_call`/`tool_result` 事件（含耗时/参数/结果摘要） |

### 9.4 内置 MCP Server（Python 实现）
`mcp-server-search`（Web Search）、`mcp-server-browser`（Playwright）、`mcp-server-filesystem`、`mcp-server-commands`（沙箱）、`mcp-server-comfyui`（图像）、`mcp-server-database`（只读）。

---

## 10. Operator 架构

### 10.1 抽象（融合旧版 Operator + 新版 Environment）

```python
class Observation(BaseModel):
    type: Literal["screenshot","dom","text","image","file"]
    content: Any
    metadata: dict = {}

class Action(BaseModel):
    type: str               # click/type/scroll/browse/generate_image/tool_call/finish/...
    inputs: dict
    thought: str
    reflection: str | None = None

class ActionResult(BaseModel):
    success: bool
    output: Any
    error: str | None = None

class Operator(ABC):
    name: str
    action_space: ActionSpace          # 借鉴旧版 Operator.MANUAL.ACTION_SPACES
    @abstractmethod
    async def observe(self) -> Observation: ...
    @abstractmethod
    async def execute(self, action: Action) -> ActionResult: ...
    async def close(self): ...
```

### 10.2 实现

| Operator | observe | execute | 技术 |
|---|---|---|---|
| BrowserOperator | 页面截图(JPEG q75) + DOM 摘要 | click/type/scroll/navigate/form | Playwright |
| ComputerOperator | 桌面截图(PNG) | 鼠标/键盘/应用操作 | pyautogui |
| FileOperator | 目录/文件内容 | read/write/delete/search | pathlib + 权限校验 |
| ImageOperator | 读取/解析图片（喂 VLM） | 生成/编辑图片 | ComfyUI HTTP API + VLM |

### 10.3 动作空间与坐标归一化（借鉴旧版 `packages/ui-tars`）
- Operator 声明 `action_space`：`click/left_double/right_single/drag/hotkey/type/scroll/wait/finished/call_user`。
- VLM 输出坐标归一化到 `[0,1000]×[0,1000]`（`DEFAULT_FACTORS=[1000,1000]`），`ActionParser` 取 box 中心乘回物理像素。
- `type()` 对引号/转义特殊处理，支持剪贴板粘贴。

---

## 11. Memory 架构

### 11.1 分类

| 类型 | 存储 | 内容 | 生命周期 |
|---|---|---|---|
| Short-term（工作记忆） | Redis | 当前 Task 最近 N 步观察/动作 | 单次 Task |
| Conversation | PostgreSQL | 对话历史 | 跨 Task 会话 |
| Long-term（情景/偏好） | PostgreSQL | 用户偏好、历史任务摘要 | 长期 |
| Task Memory | PostgreSQL | 计划、子任务、产物 | 单次 Task |
| Vector Memory（RAG） | Qdrant | 文档 chunk 向量 | 长期 |

### 11.2 事件驱动记忆（借鉴 tarko MessageHistory + context-engineer）
- **MessageHistory**：每次迭代从事件流重建 LLM 消息（只取 `user_message/assistant_message/environment_input/plan_update`，跳过 streaming/tool 事件）。
- **图像省 token**：`max_images_count`（默认 5），超出用 `"[Image omitted to conserve context]"` 占位（仿 tarko `getImagesToOmit`）。
- **上下文工程**（仿 context-engineer）：
  - `ImageProcessor`：base64 图片 → webp 压缩。
  - `ContextReferenceProcessor`：`@file:`/`@dir:` 引用展开 + 路径穿越防护。
  - `WorkspacePack`：目录 → XML（文件大小/扩展名/深度过滤）。

---

## 12. RAG 架构

```
Document → Chunk → Embedding(本地或 API) → Qdrant → Retriever(向量+可选 rerank) → Agent(作为 MCP 工具 knowledge_search)
```

- MVP：PDF + Markdown；递归/语义分块。
- 向量模型：OpenAI text-embedding 或本地 `bge`；rerank 为 Phase 2。

---

## 13. Image Generation 架构

```
Image Agent → (Prompt Generation) → ImageOperator → ComfyUI(工作流 JSON) → 产物
            → Critic Agent(VLM 观察生成图) → 评分/建议 → refine → 重生成
```

- **ComfyUI** 通过 HTTP API + workflow JSON 调用；**抽象 Provider**（ComfyUI / diffusers / 云端）。
- **Critic 闭环**：Critic Agent 用 VLM 输出 `{score, passed, suggestions}`，驱动 refine 循环。

---

## 14. Observability 架构（重要卖点）

### 14.1 事件驱动 Trace（借鉴 tarko 17 种事件）

所有观测指标从事件流派生，**单一事实源**：

| 事件类别 | 事件类型 |
|---|---|
| 会话流 | `user_message`、`assistant_message`、`assistant_thinking_message` |
| 实时流 | `assistant_streaming_message`、`assistant_streaming_thinking_message`、`assistant_streaming_tool_call` |
| 工具 | `tool_call`、`tool_result` |
| 生命周期 | `system`、`agent_run_start`、`agent_run_end` |
| 环境/规划 | `environment_input`、`plan_start`、`plan_update`、`plan_finish` |
| 最终输出 | `final_answer`、`final_answer_streaming` |

`AssistantMessageEvent` 携带 `ttft_ms`/`ttlt_ms`/`messageId`/`finish_reason`（性能指标）。

| 需求 | 事件/来源 |
|---|---|
| Agent Trace / Step | `agent_run_start/end` + step 事件 |
| LLM Call | `assistant_message`（含 ttft/ttlt）+ usage |
| Tool/MCP Call | `tool_call`/`tool_result` |
| Token / Cost | 模型响应 usage + 单价表 |
| Latency | 事件时间戳差 |
| Error / Retry | `system`(error) + retry 事件 |
| Evaluation | 离线评估集 + 指标 |

### 14.2 三层可观测（分阶段）

| 层 | MVP（必做） | Phase 2（扩展） |
|---|---|---|
| 结构化 Trace 持久化 | 自研 `TraceStore`（PG）+ 前端回放 | — |
| Token/Cost 统计 | 自研 usage 累加 + 单价表 + 报表 API | — |
| 分布式 Tracing | 预留 `trace_id/span_id` | **Langfuse**（OTel 兼容） |
| 指标/告警 | 基础日志 | **Prometheus + Grafana** |

> **选型修正**：MVP 自研 TraceStore（简历"自研 Observability"硬卖点），Phase 2 接 Langfuse/OTel 展示工程化能力。

---

## 15. Auth / RBAC 架构

- **认证**：JWT（access + refresh）+ 可选 OAuth2（Phase 2）。
- **RBAC**：`user`/`admin` 两级（MVP），预留 `role → permissions` 扩展。
- **权限对象**：Tool 权限（白名单）、Agent 权限、File 权限（目录级）、API Key。
- **敏感操作**：`delete/drop/rm -rf/大额生成` 标 `risk=high` → HITL 审批。
- **Rate Limit**：Redis 令牌桶，按 user/api_key。
- 密码 bcrypt，密钥环境变量管理。

---

## 16. 数据库设计

### 16.1 PostgreSQL 表（核心）

| 表 | 关键字段 |
|---|---|
| `users` | id, email, hashed_password, role, created_at |
| `api_keys` | id, user_id, key_hash, scopes, revoked |
| `sessions` | id, user_id, title, created_at |
| `tasks` | id, session_id, user_id, goal, attachments, status, workflow_type |
| `subtasks` | id, task_id, plan_index, agent_type, status, result |
| `agent_runs` | id, task_id, agent_type, model, status, started_at, ended_at |
| `steps` | id, agent_run_id, step_no, observation_meta, action, status |
| `llm_calls` | id, agent_run_id, model, prompt_tokens, completion_tokens, cost, latency_ms, ttft_ms, ttlt_ms |
| `tool_calls` | id, agent_run_id, tool_name, args_summary, result_summary, latency_ms, success, mcp_server |
| `events` | id, task_id, agent_run_id, type, payload(jsonb), trace_id, ts |
| `artifacts` | id, task_id, type, storage_path, metadata |
| `memories` | id, user_id, kind, content, embedding_ref |
| `documents` / `chunks` | 文档与分块 |
| `approvals` | id, task_id, action_desc, risk, status, decided_at |
| `usage_records` | id, user_id, date, tokens, cost |

### 16.2 Redis
`session:{id}`、`runtime:{run_id}`、`memory:short:{run_id}`、`stream:{task_id}`、`ratelimit:{key}`、`approval:{id}`。

### 16.3 Qdrant
collection `chunks`（向量 + user_id/document_id 过滤）。

---

## 17. API 设计

| 模块 | 端点 |
|---|---|
| 认证 | `POST /api/auth/login` `/refresh` `/register` |
| Task | `POST /api/tasks`、`GET /api/tasks` `/tasks/{id}`、`POST /api/tasks/{id}/stop` |
| 执行 | `POST /api/tasks/{id}/run`、`GET /api/tasks/{id}/stream`(SSE)、`GET /api/tasks/{id}/events?after=`(回放) |
| Session | `GET/POST /api/sessions` |
| 文件 | `POST /api/files`、`GET /api/files/{id}` |
| 产物 | `GET /api/tasks/{id}/artifacts` |
| Memory | `GET/POST /api/memory` |
| RAG | `POST /api/knowledge/documents`、`POST /api/knowledge/search` |
| Tool/MCP | `GET /api/tools`、`POST /api/mcp-servers`、`GET /api/mcp-servers/{id}/tools` |
| Trace | `GET /api/traces/{task_id}`、`GET /api/usage` `/usage/report` |
| 审批 | `GET /api/approvals`、`POST /api/approvals/{id}/approve|deny` |
| 系统 | `GET /api/health` |

---

## 18. 项目目录结构（Monorepo）

```
multimodal-agent-platform/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/                  # config/db/redis/qdrant/security/logging
│   │   ├── api/                   # routes + controllers + schemas + deps
│   │   ├── services/              # agent_service/task_service/stream_service/memory_service/rag_service/approval_service/session
│   │   ├── dao/                   # IDAOFactory + PostgreSQL 实现
│   │   ├── middlewares/           # auth/access-log/error-handling/request-id/session-restore
│   │   ├── hooks/                 # HookManager + builtInHooks
│   │   ├── runtime/               # ★ 自研 Agent Runtime（见 §5.2）
│   │   ├── agents/                # ★ Agent 子类 + AgentFactory
│   │   ├── workflows/             # ★ LangGraph 图
│   │   ├── operators/             # ★ browser/computer/file/image
│   │   ├── tools/                 # 内置 Python Tool
│   │   ├── mcp/                   # MCPClient + server 管理
│   │   ├── memory/                # message_history/context_engineer/short/long/conversation
│   │   ├── rag/                   # loader/splitter/embedder/retriever
│   │   ├── models/                # resolver/client/registry
│   │   ├── observability/         # TraceStore/usage/cost
│   │   └── auth/                  # jwt/rbac/permission/approval
│   ├── alembic/
│   ├── tests/
│   └── Dockerfile
├── mcp-servers/                   # search/browser/filesystem/commands/comfyui/database
├── frontend/                      # React + TS + Vite
├── docker/                        # compose + nginx + env
├── docs/                          # PROJECT_PLAN.md / architecture.md / api.md / ui-tars-analysis.md
├── scripts/
├── README.md
└── Makefile
```

**目录设计解释**：`runtime/`（引擎）与 `agents/`（引擎实例）与 `workflows/`（编排）三者解耦，是本项目架构主张的直接体现；`operators/`、`tools/`、`models/`、`memory/` 是 Runtime 的"依赖注入"来源。

---

## 19. 核心类和接口设计（忠实 Python 移植）

### 19.1 Agent 内核（映射 tarko）

```python
class AgentStatus(str, Enum):
    IDLE = "idle"; EXECUTING = "executing"; ABORTED = "aborted"; ERROR = "error"
    PAUSED = "paused"; APPROVAL_PENDING = "approval_pending"; FINISHED = "finished"

class Agent(BaseModel):                      # 对应 tarko Agent
    def __init__(self, options: AgentOptions):
        self.instructions = options.instructions or self.default_prompt()
        self.max_iterations = options.max_iterations or 1000
        self.model = resolve_model(options.model)                 # 对应 model-resolver
        self.event_stream = EventStreamProcessor(options.event_stream_options, options.initial_events)
        self.tool_manager = ToolManager()
        self.runner = AgentRunner(
            instructions, max_iterations, tool_call_engine, event_stream,
            tool_manager, agent=self, context_awareness=..., ...
        )
        self.execution_controller = ExecutionController()
    async def run(self, input) -> AsyncIterator[Event]            # 三种重载
    def abort(self) -> bool
    def status(self) -> AgentStatus
    async def dispose(self)
    def register_tool(self, tool) / get_tools()
    async def call_llm(self, params, options)

class AgentRunner:                           # 对应 agent-runner.ts（组合根）
    def __init__(self, ...):
        self.llm_processor = LLMProcessor(self)
        self.tool_processor = ToolProcessor(self)
        self.loop_executor = LoopExecutor(self)
        self.stream_adapter = StreamAdapter(self.event_stream)

class ExecutionController:                   # 对应 execution-controller.ts
    status: AgentStatus
    def abort(self) / def get_abort_signal(self) -> asyncio.Event

class BaseAgent(ABC):                        # 对应 base-agent.ts（全部 hook）
    async def on_llm_request(self, ...): ...
    async def on_before_tool_call(self, ...): ...
    async def on_after_tool_call(self, ...): ...
    async def on_tool_call_error(self, ...): ...
    async def on_before_loop_termination(self, ...) -> LoopTerminationResult: ...
```

### 19.2 Model 抽象（映射 model-provider）

```python
class AgentModel(BaseModel):                 # 对应 model-provider/types.ts
    id: str; provider: str; base_url: str | None; api_key: str | None
    display_name: str | None; params: dict = {}

def resolve_model(agent_model, run_model=None) -> AgentModel      # 对应 model-resolver
def create_client(model) -> OpenAICompatibleClient                # 对应 llm-client（chat.completions.create）

ContentPart = TextPart | ImagePart          # 对应 ChatCompletionContentPart
# {"type":"text","text":...} | {"type":"image_url","image_url":{"url":"data:image/...;base64,..."}}
```

> **关键边界**：Agent 只调用 OpenAI 兼容 `chat.completions.create`（含 stream），图片用 `data:image/...;base64` 内联。这是与 tarko 完全一致的抽象边界。

**模型供应商注册表（兼容国内外主流模型）**：DeepSeek、Qwen（DashScope）、Moonshot、智谱 GLM 等国内外主流模型均暴露 OpenAI 兼容的 `/chat/completions` 端点，因此**换模型 = 换 `base_url` + `model_id`**，无需改 Agent 代码：

```python
DEFAULT_MODEL_PROVIDERS = {
    "openai":   ModelProvider(base_url="https://api.openai.com/v1",              models=("gpt-4o", "gpt-4o-mini")),
    "deepseek": ModelProvider(base_url="https://api.deepseek.com/v1",            models=("deepseek-chat", "deepseek-reasoner")),
    "qwen":     ModelProvider(base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                              models=("qwen-vl-max", "qwen-max")),
    "moonshot": ModelProvider(base_url="https://api.moonshot.cn/v1",             models=("moonshot-v1-8k",)),
    "zhipu":    ModelProvider(base_url="https://open.bigmodel.cn/api/paas/v4",   models=("glm-4v",)),
}
```

> 视觉/多模态优先 `qwen-vl-max` / `gpt-4o` / `glm-4v`；推理优先 `deepseek-reasoner`。Phase 2 落 `Model Registry` + 薄 client。

### 19.3 Tool / ToolCallEngine（映射 tool-call-engine）

```python
class Tool(BaseModel):                       # 对应 tool.ts
    name: str; description: str; schema: dict  # JSON Schema（Pydantic 生成）
    function: Callable[..., Awaitable[Any]]

class ToolCallEngine(ABC):                   # 对应 tool-call-engine.ts（策略）
    def prepare_prompt(self, instructions: str, tools: list[Tool]) -> str | list[str]: ...
    def prepare_request(self, ctx: ToolCallEngineContext) -> dict: ...
    def init_stream_state(self) -> StreamState: ...
    def process_stream_chunk(self, chunk, state) -> StreamChunkResult: ...
    def finalize_stream(self, state) -> ParsedModelResponse: ...
    def build_historical_assistant_message(self, event) -> dict: ...
    def build_historical_tool_result_messages(self, results) -> list[dict]: ...

# 三实现：NativeToolCallEngine / PromptEngineeringToolCallEngine / StructuredOutputsToolCallEngine
# 引擎工厂（对应 AgentRunner.createToolCallEngine）：engineType 可为字符串或自定义构造函数，
# 解析顺序 runOptions.toolCallEngine > options.toolCallEngine > 'native'

# omni-tars 组合式扩展（对应 omni-tars/core）——单 Agent 内多能力路由，非多 Agent：
class ToolCallEngineProvider(ABC):          # name/priority/create_engine/can_handle，lazy 单例
    name: str; priority: int
    def get_engine(self) -> ToolCallEngine: ...
    def can_handle(self, ctx: ToolCallEngineContext) -> bool: ...

class ComposableToolCallEngine(ToolCallEngine):   # 按 priority 降序 + canHandle 选引擎
    def __init__(self, config: ToolCallEngineCompositionConfig):
        self.engines = sorted(config.engines, key=lambda p: -p.priority)
        self.default = config.default_engine or self.engines[0]
    def _select(self, ctx) -> ToolCallEngine: ...
    # 注：流式(state)由 default 引擎统一处理，仅 preparePrompt/prepareRequest/finalize 按 canHandle 路由

class AgentPlugin:                          # name + environment_section + tools + 可选 hook
class AgentComposer:                        # 聚合 prompt/工具 + hook 扇出
class ComposableAgent(Agent):               # plugins + 把 hook 委托给 composer
```

### 19.4 事件流（映射 agent-event-stream）

```python
class BaseEvent(BaseModel):                  # id/type/timestamp
    id: str; type: str; timestamp: float

class EventStreamProcessor:                  # 对应 event-stream.ts
    def create_event(self, type, data) -> Event: ...
    def send_event(self, event): ...
    def get_events(self, filter=None, limit=None) -> list[Event]: ...
    def subscribe(self, callback) -> Callable  # 返回 unsubscribe
    def subscribe_to_types(self, types, callback): ...
    def subscribe_to_streaming_events(self, callback): ...
    def get_latest_tool_results(self): ...
    def dispose(self): ...
```

### 19.5 事件 → 上下文（映射 message-history）

```python
class MessageHistory:
    def __init__(self, event_stream: EventStreamProcessor, max_images_count: int = 5): ...
    def to_message_history(self, engine, system_prompt, tools) -> list[dict]:
        # 1. system prompt（+当前时间）→ engine.prepare_prompt
        # 2. 遍历事件：只取 user_message/assistant_message/environment_input/plan_update
        # 3. assistant 的 toolCalls 后紧跟 tool_result → engine.build_historical_tool_result_messages
        # 4. 图片超过 max_images_count → "[Image omitted to conserve context]"
```

### 19.6 Workflow（LangGraph 薄壳）

```python
def build_orchestrator(runtime: AgentRuntime) -> CompiledGraph:
    g = StateGraph(WorkflowState)
    for name in ["planner","research","vision","image","critic"]:
        g.add_node(name, wrap_agent(runtime, name))
    g.add_edge(START, "planner")
    g.add_conditional_edges("planner", supervisor_route)
    g.add_conditional_edges("critic", critic_route)   # refine 回边 或 finalize
    return g.compile(checkpointer=postgres_checkpointer, interrupt_before=["finalize"])
```

---

## 20. Agent 执行时序（单 Agent Runtime 内部）

```mermaid
sequenceDiagram
  participant A as Agent(loop)
  participant R as AgentRunner
  participant M as LLMProcessor
  participant T as ToolProcessor
  participant O as Operator
  participant E as EventStream
  A->>R: run(task)
  A->>E: agent_run_start
  loop status==EXECUTING
    A->>O: observe() → Observation
    A->>E: environment_input
    A->>R: to_message_history(events)
    R->>M: process(messages, tools)
    M-->>A: ParsedModelResponse
    A->>E: assistant_message(ttft/ttlt)
    alt tool calls
      A->>T: process_tool_calls
      T->>E: tool_call → tool_result
    else operator action
      A->>O: execute(action)
      A->>E: action/result
    end
  end
  A->>E: agent_run_end + final_answer
  E-->>前端: SSE
```

---

## 21. Multi-Agent 执行时序（三大 Demo）

### 21.1 Demo 1：图像生成自检
```
User(图片+文本) → Planner → Vision(理解原图) → Image(生成) → Critic(评分)
  → 不合格 → Image(refine) → Critic ... (≤3) → Final(图)
```

### 21.2 Demo 2：复杂网页任务自动化
```
User → Planner → Browser Agent(Runtime) → BrowserOperator(observe/execute) + MCP(DOM 精确操作) → 完成
```

### 21.3 Demo 3：企业知识库问答 + HITL
```
User → Research Agent → RAG Retriever → 工具(可能高危:写库/删) → HITL 审批 → 结构化答案(带引用)
```

---

## 22. Phase 0–14 开发计划

> 每阶段：目标 / 任务 / 模块 / 核心接口 / 难点 / 验收 / 依赖 / 产物。

### Phase 0：UI-TARS 源码调研（已完成大半）
- 读 `multimodal/tarko`（Agent/AgentRunner/ToolCallEngine/EventStream/MessageHistory）、`agent-tars/core`（Environment）、`packages/ui-tars`（Operator/ActionSpace）、`agent-server-next`（后端分层）。
- 产物：`docs/ui-tars-analysis.md`（借鉴点/差异点，本文档 §4/§30/§31 即其核心）。

### Phase 1：项目基础架构
- FastAPI 骨架、配置（pydantic-settings）、PG/Redis/Qdrant、日志、Docker Compose、Alembic、健康检查。
- 验收：`docker compose up` 后 `GET /api/health` OK。

### Phase 2：Agent Runtime（核心）
- 实现 Model 薄封装、EventStream、MessageHistory、ToolManager、ToolCallEngine 三策略、ExecutionController、AgentRunner（四子组件）、循环、重试。
- 核心接口：`Agent.run()`、`EventStreamProcessor`、`ToolCallEngine`、`Operator.observe/execute`。
- 难点：状态机与并发（asyncio）、事件流不阻塞循环、重试不产生副作用。
- 验收：纯文本 Agent 单测跑通"观察→思考→行动→结束"，事件全可订阅，mock 模型即可测。

### Phase 3：FastAPI Backend
- Task/Session/文件、run 端点、SSE 流、AgentService 桥接。
- 难点：SSE 断线重连（`events?after=`）、后台任务生命周期。

### Phase 4：LangGraph Multi-Agent
- WorkflowState、orchestrator 图、节点薄壳、checkpointer、路由。
- 难点：Agent 事件与全局流桥接、refine 上限、状态跨节点传递。

### Phase 5：MCP / Tool System
- MCPClient（多 transport）、mcp-servers、ToolManager 权限/超时/重试/追踪。

### Phase 6：Multimodal / VLM
- Model 支持 image content、Vision Agent、OCR、ImageOperator.observe。

### Phase 7：Image Generation + Critic
- ComfyUI Operator、Image Agent、Critic Agent（VLM 评分）、refine 循环。

### Phase 8：Memory + RAG
- MessageHistory、短期/长期记忆、RAG（loader/splitter/embed/retriever/Qdrant）。

### Phase 9：Observability
- TraceStore、usage 统计、成本报表、前端 Trace 回放。

### Phase 10：Auth / RBAC / Security
- JWT、RBAC、Tool/Agent/File 权限、Rate Limit、敏感操作审批。

### Phase 11：Frontend
- Chat Console、实时 Trace、Workflow 图、Tool Call 面板、图片预览、审批卡片、Memory/Knowledge/Task。
- **UI 设计参考 UI-TARS Desktop 界面风格**（聊天 + 实时 Trace 的"交互骨架"），并使用 **`ui-ux-pro-max` 设计技能**产出可视化设计稿后再实现。

### Phase 12：Docker / Deployment
- compose（api/frontend/pg/redis/qdrant/comfyui/mcp-servers/nginx）、env、健康检查。

### Phase 13：Evaluation / Benchmark
- 评估集（图像/网页/问答各 N 条）、指标（成功率、Critic 通过率、平均 refine、token 成本、端到端延迟）。

### Phase 14：项目优化与求职展示
- README（架构图 + 3 Demo 录屏）、docs 补全、简历描述 + 面试 QA。

---

## 23. MVP 范围（个人开发者可控）

**必做**：自研 Runtime（文本+VLM、File/Browser/Image Operator 最小集）；LangGraph 编排 Planner+4 Agent+Critic refine；MCP（stdio+StreamableHTTP）+3 个 server；FastAPI+SSE+回放；Memory（Redis 短期+PG 会话）+RAG（PDF/MD→Qdrant）；Image Gen+Critic 闭环；Observability（自研 Trace+token/cost）；Auth+敏感操作 HITL；React 前端；Docker Compose；三大 Demo+评估脚本。

**Phase 2**：WebSocket 双向控制、Langfuse/OTel、Prometheus/Grafana、OAuth2、rerank、Code/Data Agent、AIO 沙箱思想、跨端 API 复用。

**后续扩展**：分布式调度、模型微调、多 GPU 图生成。

---

## 24. 后续增强功能
- 双向 WebSocket 控制、Langfuse+OTel、Prometheus/Grafana、OAuth2、细粒度 RBAC。
- 跨会话 Long-term 记忆 + 用户画像 + 偏好学习。
- RAG rerank、多模态检索（文搜图）。
- Code Agent（沙箱）、Data Agent（SQL/图表）。
- 移动端/桌面端：复用 API+SSE，前端换壳。
- 任务队列（Celery/Arq）承接长任务 + 重试/优先级。

---

## 25. 测试方案

| 层 | 工具 | 覆盖 |
|---|---|---|
| Runtime 单测 | pytest + pytest-asyncio | EventStream、MessageHistory、ToolCallEngine（三策略）、ToolManager、状态机、重试 |
| Model 层 | 依赖注入 mock | fake Model 模拟输出，不真实调 API |
| Operator | fake operator | Browser/Computer 用 mock 替代真实环境 |
| Workflow | 图快照 + 断言 | 节点/边/路由/refine 上限 |
| API 集成 | httpx + TestClient | 鉴权、CRUD、SSE 事件序列 |
| E2E | 手动 + 脚本 | 三大 Demo |

**原则**：Runtime 100% 不依赖真实模型/环境即可测（依赖注入 mock），这是"解耦"的直接证据。

---

## 26. Evaluation / Benchmark

- 评估集：图像生成 10 条、网页任务 5 条、问答 10 条。
- 指标：任务成功率、Critic 通过率、平均 refine 次数、refine 收敛率、平均 token/成本、端到端延迟、TTFT/TTLT、工具/MCP 调用成功率、图像质量（Critic 评分 + 人工抽样）。
- 方法：跑评估脚本 → JSON/CSV 报告 + 失败样例分析 → 写入 README Benchmark 节。

---

## 27. Docker 部署方案

```yaml
services:
  api:         backend（uvicorn，SSE 支持）
  frontend:    React build（nginx 托管）
  postgres:    业务数据
  redis:       状态/缓存/限流
  qdrant:      向量库
  comfyui:     GPU 可选（无 GPU 用云端图像 API 兜底）
  mcp-servers: search/filesystem/comfyui
  nginx:       反向代理（SSE 需 proxy_buffering off + X-Accel-Buffering: no）
```

---

## 28. 项目难点（简历"挑战"素材）

1. **Runtime 与编排解耦边界**：Runtime 只依赖抽象接口、事件驱动副作用、LangGraph 节点薄壳。
2. **事件流不阻塞循环**：异步 EventBus + 订阅者独立协程，避免 Trace 写入拖慢 Agent。
3. **VLM 输出不可靠**：ToolCallEngine 三策略兜底 + JSON Schema 校验 + 失败回喂重试。
4. **Critic refine 收敛**：阈值 + 次数上限 + 建议注入提示词。
5. **长任务可控性**：状态机 + checkpoint + 暂停/恢复/中断。
6. **SSE 断线重连**：事件持久化 + `after` 游标回放。
7. **高危操作安全**：权限 + 风险标记 + HITL + 审计。

---

## 29. 技术选型理由

| 选择 | 理由 |
|---|---|
| Python + FastAPI | 需求硬约束；异步/SSE 原生 |
| LangGraph | 需求硬约束；图+checkpoint+interrupt 适合多 Agent 编排 |
| 自研 Runtime | 需求硬约束；展示 Agent Infra 能力，避免 LangChain 绑定 |
| 模型薄封装 | 不引 LangChain；对应 tarko 的"OpenAI 兼容边界"，走 OpenAI 兼容协议，兼容 DeepSeek/Qwen/Moonshot/GLM 等国内外主流模型（换 base_url 即换模型），可选 LiteLLM 兜底 |
| MCP（官方 mcp SDK） | 统一协议，第三方零改造 |
| Playwright | 浏览器自动化事实标准 |
| ComfyUI | 本地免费、工作流可扩展；抽象 Provider 以便无 GPU 切云端 |
| PostgreSQL/Redis/Qdrant | 需求给定；可选 pgvector 替代 Qdrant 省服务 |
| SSE（主）+ REST 控制 | 事件流单向，SSE 简单；控制用幂等 REST |
| Langfuse/OTel（Phase 2） | MVP 自研讲"自研"，Phase 2 接开源讲"工程化" |

---

## 30. UI-TARS 借鉴点（浓缩，附源码定位）

1. 三层继承 `Agent → MCPAgent → AgentTARS`（能力逐层叠加）。
2. `AgentRunner` 组合根 + 四子组件（LLMProcessor/ToolProcessor/LoopExecutor/StreamAdapter）。
3. 事件流唯一事实源（17 种事件 + MessageHistory 派生上下文）。
4. `ToolCallEngine` 策略模式（native/prompt_engineering/structured_outputs）。
5. `ToolManager`（注册表）与 `ToolProcessor`（执行生命周期）分离。
6. `Environment` 抽象（浏览器/文件/搜索/AIO 沙箱统一为环境）。
7. `ExecutionController`（abort 集中管理 + 状态机）。
8. MCP 多 transport + glob 过滤 + 超时。
9. `context-engineer`（图像压缩 + `@file:`/`@dir:` 引用 + WorkspacePack）。
10. 旧版 `Operator` 抽象 + 坐标归一化 `[0,1000]` + 动作空间。

---

## 31. 与 UI-TARS 的区别

| 维度 | UI-TARS Desktop | 本项目 |
|---|---|---|
| 定位 | GUI 自动化工具 + 通用 Agent 栈 | Agent Infra 平台 |
| 语言 | TypeScript/Electron | Python/FastAPI |
| 编排 | 单 Agent 循环 + omni-tars 组合式引擎 | LangGraph 多 Agent 图编排 |
| 多智能体 | 单 Agent 内多引擎路由（ComposableAgent） | 独立多 Agent 实体协作 |
| Memory/RAG | 无跨会话长期记忆 | 完整短期/长期/会话/向量记忆 + RAG |
| Observability | 事件流（侧重 UI） | 事件流 + 自研 Trace/成本 + Langfuse 扩展 |
| 企业级 | 无 RBAC/HITL | JWT/RBAC/HITL/限流/审计 |
| 交付 | 桌面 App + CLI | Web 服务 + 跨端预留 |

---

## 32. 项目求职亮点

- **Agent Runtime**：自研、依赖倒置、组合根、状态机、重试、事件驱动。
- **Multi-Agent**：LangGraph 编排、Supervisor 路由、refine 闭环。
- **Multimodal / VLM**：图像理解 + 生成 + 视觉自检（Critic）。
- **MCP / Tool Orchestration**：多 transport、ToolCallEngine 策略、权限、追踪。
- **Memory / RAG**：短期/长期/会话/向量 + 检索增强。
- **Observability**：全链路 Trace + Token/Cost/Latency。
- **Evaluation / HITL / FastAPI / Async / Streaming / Docker / Enterprise Architecture**。

---

## 33. 简历项目描述

**项目名：Multimodal Multi-Agent Platform（多模态多智能体平台）**

> 独立设计并实现一个多模态多智能体平台：后端 Python/FastAPI + 自研 Agent Runtime + LangGraph 编排 + MCP 统一工具接入，前端 React/TypeScript，支持 VLM 图像理解/生成、视觉自检（Critic）闭环、Memory/RAG、Human-in-the-loop 与全链路可观测。

**核心 Bullet（可选 4–6 条）**：

- 自研**独立 Agent Runtime**（观察→思考→行动循环、状态机、重试、事件驱动），参考 UI-TARS Desktop 的 tarko 框架设计：`AgentRunner` 组合根（LLM/Tool/Loop/Stream 四子组件）、`ToolCallEngine` 策略模式（native/prompt/structured_outputs 三引擎），与编排框架完全分离，可用 mock 全量单测。
- 基于 **LangGraph** 实现 Supervisor 多智能体编排（Planner/Research/Vision/Image/Critic），支持条件路由与 Critic-refine 自动迭代收敛。
- 基于 **MCP** 统一接入 Web Search/Browser/File/ComfyUI 等工具，支持 stdio/SSE/StreamableHTTP 多传输、权限校验、超时重试与调用追踪。
- 设计**事件流驱动的 Agent Observability**：17 种事件 + 全链路 Trace、Token/Cost/Latency 统计、SSE 实时回放与断线重连，后续接入 Langfuse/OTel。
- 实现 Memory（短期/长期/会话/向量）+ **RAG**（文档→分块→嵌入→Qdrant→检索→Agent）。
- 实现 **Human-in-the-loop**（高危操作审批）、JWT/RBAC/限流，Docker Compose 一键部署，三大 Demo + 评估 Benchmark。

---

## 34. 面试可能被问到的问题

1. **Agent Runtime 和 LangGraph 怎么分工？为什么不直接用 LangGraph 当 Runtime？**
   → Runtime 负责"单 Agent 怎么跑"（循环/状态/重试/事件），LangGraph 负责"多 Agent 怎么协作"（图/路由/checkpoint/中断）。解耦后 Runtime 可单测、可复用、可替换编排框架。

2. **为什么事件流是唯一事实源？**
   → 所有行为序列化事件 → 前端渲染、记忆构建、持久化、回放、成本统计都从同一事件流派生；MessageHistory 每次迭代从事件流重建 LLM 消息。

3. **ToolCallEngine 三策略是什么？为什么需要？**
   → native（OpenAI function calling）/ prompt_engineering（工具内联 + 标签状态机解析）/ structured_outputs（JSON schema）。让不原生支持 function-call 的模型也能用工具，不改 Agent 代码。

4. **VLM 输出坐标/格式不可靠怎么办？**
   → 动作空间协议约束 + 坐标归一化 [0,1000] 再缩放 + JSON Schema 校验 + 失败回喂重试。

5. **Critic 怎么保证 refine 收敛？**
   → 评分阈值 + 次数上限 + 建议注入 Image Agent 提示词，闭环有硬上限防死循环。

6. **MCP 和直接调函数区别？为什么用 MCP？**
   → 统一协议，第三方零改造（stdio 子进程隔离、远程 SSE/HTTP），动态发现/过滤/超时。

7. **怎么算 Token 成本？怎么统计 Trace？**
   → 模型响应 usage + 单价表；Trace 从事件流落库，带 trace_id/span_id 便于接 OTel/Langfuse。

8. **Human-in-the-loop 怎么实现暂停/恢复？**
   → 状态机 APPROVAL_PENDING + LangGraph interrupt + 审批 API 恢复 + ExecutionController 防并发。

9. **为什么模型层不直接用 LangChain？**
   → 保持 Runtime 纯净、少依赖；薄封装 OpenAI 兼容接口（对应 tarko 的抽象边界）。

10. **这个项目哪里体现"Agent Infra"能力？**
    → Runtime 抽象、事件流、ToolCallEngine 策略、MCP 编排、Memory/RAG、Observability、HITL、Evaluation。

---

## 附录：参考来源

- [UI-TARS-desktop (bytedance) GitHub](https://github.com/bytedance/UI-TARS-desktop)（源码已下载至 `E:\code\UI-TARS-desktop-main`）
- 关键源码（本地）：
  - `multimodal/tarko/agent-interface/src/agent-event-stream.ts`（事件流 17 类型）
  - `multimodal/tarko/agent/src/agent/{agent,base-agent,agent-runner,execution-controller,event-stream,message-history,tool-manager}.ts`
  - `multimodal/tarko/agent/src/tool-call-engine/{Native,PromptEngineering,StructuredOutputs}ToolCallEngine.ts`
  - `multimodal/tarko/model-provider/src/{types,model-resolver,llm-client}.ts`
  - `multimodal/tarko/mcp-agent/src/{mcp-agent,mcp-client-v2}.ts`
  - `multimodal/tarko/context-engineer/src/node/{image-processor,context-reference-processor,workspace-pack}.ts`
  - `multimodal/tarko/agent-server-next/src/{controllers,routes,services,dao,middlewares,hooks}`
  - `multimodal/agent-tars/core/src/{agent-tars.ts,environments/base,environments/local/browser/*}`
  - `packages/ui-tars/sdk/src/{GUIAgent,Model,constants,types,utils}.ts`
  - `packages/ui-tars/action-parser/src/actionParser.ts`
  - `packages/ui-tars/operators/{nut-js,browser-operator}`
  - `packages/agent-infra/mcp-client/src/index.ts`
- [DeepWiki: UI-TARS-desktop Overview](https://deepwiki.com/bytedance/UI-TARS-desktop/1-overview)
- [DeepWiki: Event Stream Architecture](https://deepwiki.com/bytedance/UI-TARS-desktop/6.4-event-stream-architecture)
