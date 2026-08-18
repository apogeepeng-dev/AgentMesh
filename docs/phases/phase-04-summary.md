# Phase 04 总结

> LangGraph Multi-Agent：把 Phase 2 的 Runtime Agent 编排成图（Planner→…→Final），实现真正的多 Agent 协作。

## 与前一阶段的承接（承上）

- Phase 2 产出了**单个** Runtime Agent（Observe→Think→Act 循环 + 事件流）。
- Phase 3 把单 Agent 接到 HTTP（REST + SSE + 事件回放），但仍是"一次跑一个 Agent"。
- **本阶段**在其上叠加 LangGraph 编排：把多个 Runtime Agent（planner/research/vision/image/critic）组成一张有向图，路由 + 回边 + 状态跨节点传递，且节点内部仍调用 Runtime Agent（`wrap_agent` 节点薄壳）——严格遵循 §6.1"LangGraph 只做编排，不碰单 Agent 循环"。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `workflows/state.py` | `WorkflowState`（TypedDict，跨节点共享状态） |
| `workflows/runtime.py` | `AgentRuntime`（按 agent_type 建 Runtime Agent + 全局事件总线）+ `wrap_agent` 节点薄壳 |
| `workflows/graph.py` | `build_orchestrator` + `supervisor_route`/`critic_route` 路由 + `MAX_REFINE_ROUNDS` |
| `operators/noop.py` | `NoopOperator`（公共化占位环境，services/workflows 共用） |

### 修改文件

- `services/agent_service.py`：`_NoopOperator` → 公共 `NoopOperator`（消除重复）
- `pyproject.toml` / `environment.yml`：加入 `langgraph>=1.0`

### 关键接口 / 类

- `WorkflowState(TypedDict, total=False)`：`goal`/`plan`/`retry_count`/各 agent 结果/`final_result`
- `AgentRuntime(client_factory, operator_factory, global_bus)` → `create_agent(agent_type) -> Agent`
- `wrap_agent(runtime, agent_type) -> 节点函数`：跑 agent → 事件桥接全局流 → 写 `{agent_type}_result`
- `supervisor_route(state) -> str` / `critic_route(state) -> str`：路由函数
- `build_orchestrator(runtime) -> CompiledGraph`：`StateGraph` + `MemorySaver` checkpointer

### 关键设计决策

1. **编排/执行分离（§6.1）**：LangGraph 节点只关心"Agent 完成后往 state 写什么"，Agent 内部事件通过全局 EventBus 对外流式输出——执行层与编排层解耦。
2. **节点薄壳 `wrap_agent`**：每个节点 = 建 Agent → 订阅其事件流到全局 bus → 跑 → 写结果。事件桥接是 §22 点名的难点，用"订阅转发"而非"改 Agent 代码"解决。
3. **refine 有上限**：`critic_route` 用 `retry_count`（critic 节点在判失败时累加）+ `MAX_REFINE_ROUNDS=2`，防止"永远不合格"导致死循环。
4. **MVP 规则路由**：`supervisor_route` 用关键词规则（"图"→image 等），真实 LLM 路由留给 Phase 6+。
5. **内存 checkpointer**：`MemorySaver` 先跑通 checkpoint 语义，PostgreSQL checkpointer 后置（Phase 4/9）。
6. **`Any` 规避 langgraph 泛型**：节点工厂返回 `Any`（langgraph 1.x 的 `_Node` 泛型对 TypedDict 状态过于复杂），节点内部函数保持强类型。

### 说明（诚实记录的范围取舍）

- 各 Agent 仍是 **mock 模型 + `NoopOperator`**，无真实能力（Planner 拆解/Critic 评分是假的）。
- `supervisor_route` 是规则不是 LLM；`messages`/`images` 的 `Annotated` reducer 未用（MVP 简化）。
- `interrupt_before=["finalize"]`（HITL 审批）未做，留给 Phase 10。
- workflow 尚未接入 HTTP（Phase 3 的 REST/SSE 是单 Agent 的；workflow 的 HTTP 暴露 + 事件汇聚后续接）。
- checkpointer 用内存，未接 PostgreSQL。

## 验证结果

- pytest：`77 passed` ✅（新增 8：state 2 + runtime 2 + graph 4）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 49 source files` ✅
- git：P4.1–P4.3 共 3 个 commit（`44b4f66`→`9b350eb`）✅

### 遇到并解决的问题

- mypy `add_node` 类型不匹配：langgraph 1.x 的 `_Node` 泛型不接受 `Callable[[WorkflowState], Awaitable[dict]]` → 节点工厂返回 `Any`，内部节点函数保持强类型。
- refine 回边的 off-by-one：明确 `retry_count` = critic 判失败次数，`critic_route` 用 `< MAX_REFINE_ROUNDS` 控制回边。

## 数据流（本阶段视角）

```mermaid
flowchart TD
  In["ainvoke({goal})"] --> P[planner 节点]
  P -->|supervisor_route| R{路由}
  R -->|"搜/查"| RS[research]
  R -->|"看/OCR"| VS[vision]
  R -->|"图/image"| IS[image]
  R -->|默认| F[finalize]
  RS --> C[critic]
  VS --> C
  IS --> C
  C -->|"pass / 超限"| F
  C -->|"reject 且未超限"| IS
  F --> Out["state.final_result"]
```

每个节点内部：`AgentRuntime.create_agent` 建 Runtime Agent → 订阅其事件流到 `global_bus` → `agent.run(goal)` → 写结果回 state。

## 当前不足（启下）

1. **Agent 无真实能力**：Planner/Critic 等仍是 mock，`NoopOperator` 无环境。→ Phase 6/7/10 接入真实 VLM/图像/环境。
2. **工具缺失**：Agent 的 `ToolManager` 是空的，没有 MCP/工具可调。→ **Phase 5 接入 MCP 工具**。
3. **路由是规则不是智能**：`supervisor_route` 靠关键词。→ Phase 6 换 LLM 路由。
4. **checkpoint 未持久化**：内存 `MemorySaver` 重启即丢。→ Phase 4/9 换 PostgreSQL。
5. **workflow 未暴露 HTTP**：还不能通过 API 触发一张图。→ 后续把 workflow 接入 Phase 3 的 REST/SSE。

## 下一步

- Phase 5：MCP / Tool System（MCPClient 多 transport + ToolProcessor + 权限/超时/追踪 + 内置 MCP server）。
- 前置依赖：✅ Phase 4 已就绪（Agent 可编排成图；`ToolManager` 已存在待接 MCP）。
