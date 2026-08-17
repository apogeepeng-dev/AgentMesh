# Phase 02 总结

> Agent Runtime 自研执行内核。用 mock 模型/环境跑通完整 Observe→Think→Act→Finish 循环，证明"解耦"成立：换真实模型只需换 `ModelClient` 实现。

## 完成内容

### 新建文件（`backend/app/runtime/` 下）

| 文件 | 职责 |
|---|---|
| `event/events.py` | `EventType`（17 种）+ `BaseEvent` 契约 |
| `event/bus.py` | `EventStreamProcessor` 事件流（单一事实来源） |
| `tool/base.py` | `Tool` / `ToolCall` / `ToolResult` 契约 |
| `tool/registry.py` | `ToolManager` 注册表（注册/执行/异常兜底） |
| `tool/engine/base.py` | `ToolCallEngine` 抽象 + `ParsedModelResponse`/`StreamState` |
| `tool/engine/native.py` | native 策略（function calling） |
| `tool/engine/prompt.py` | prompt_engineering 策略（`<tool_calls>` 标记） |
| `tool/engine/structured.py` | structured_outputs 策略（`response_format`） |
| `tool/engine/__init__.py` | `create_tool_call_engine()` 工厂 |
| `memory/message_history.py` | `MessageHistory`：事件→OpenAI 消息重建 |
| `memory/context_engineer.py` | `ContextEngineer`：`@file/@dir` 展开 + webp 压缩 |
| `model/base.py` | `AgentModel` / `ContentPart` / 多模态内容契约 |
| `model/client.py` | `ModelClient` 抽象（OpenAI 兼容 chat 接口） |
| `operator/base.py` | `Operator` / `Action` / `Observation` / `ActionResult` 契约 |
| `action/parser.py` | `parse_action`：模型文本 → Action |
| `core/execution_controller.py` | `ExecutionController` 状态机（abort/防并发/暂停/审批） |
| `core/agent.py` | `Agent`：主循环组装（Observe→Think→Act） |

测试 8 个文件（`tests/`）：契约、事件流、工具管理、工具引擎、消息重建、上下文工程、状态机、主循环。

### 关键接口 / 类

- `EventStreamProcessor`：`create_event` / `get_events_by_type` / `subscribe` / `subscribe_to_streaming_events` / `dispose`
- `ToolManager.execute(tool_call) -> ToolResult`：**永不抛异常**，异常捕获进 `ToolResult.error`
- `ToolCallEngine`（抽象）：`prepare_prompt` / `prepare_request` / `parse_model_response` / `build_historical_*`
- `create_tool_call_engine(engine_type) -> ToolCallEngine`：三策略工厂
- `MessageHistory.to_message_history(engine, system_prompt) -> list[dict]`
- `ExecutionController`：`start/finish/abort/fail/pause/resume/request_approval/approve/reject`
- `ModelClient.chat(request) -> dict`（OpenAI 兼容响应）
- `Agent.run(user_message) -> str`：完整主循环

### 关键设计决策

1. **抽象先行**：Runtime 只依赖抽象（`Operator` / `ModelClient` / `ToolCallEngine`），具体实现注入。测试 100% 用 mock，是"解耦"的直接证据。
2. **事件流单一事实来源**：UI / 上下文 / 记忆 / 持久化 / 成本核算全部从事件流读取，不做旁路状态。
3. **`ToolCall`/`ToolResult` 放 `tool/base.py` 而非 `events.py`**：避免 tool→event 反向依赖，保持依赖方向单向（core → tool/event/memory/model/operator）。
4. **ToolCallEngine 策略模式**：`native`/`prompt_engineering`/`structured_outputs` 三策略，适配不支持 function calling 的模型；工厂统一入口。
5. **ExecutionController 状态机**：`start()` 防并发（重入抛 RuntimeError），abort 后不可逆，为后续暂停/审批流预留状态。
6. **`ModelClient` 只暴露 OpenAI 兼容 `chat`**：不引入任何 SDK，Phase 3 的 `OpenAICompatibleClient` 直接实现它，覆盖 DeepSeek/Qwen/OpenAI。
7. **runner 子组件延后**：LLMProcessor/ToolProcessor/StreamAdapter 在 Phase 3 接入真实模型 + SSE 流式时再拆分（已在 `agent.py` 注释标注）。

## 验证结果

- pytest：`51 passed` ✅（8 个测试文件；新增 4 条主循环用例）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 29 source files` ✅（顺手修了 P2.6 遗留的 Pillow 类型标注）
- git：P2.1–P2.8 共 8 个增量 commit（`1d22efe` → `009e29d`）✅

### 遇到并解决的问题

- ruff UP042/UP007/B027/UP035（StrEnum、`X | Y`、空函数、`collections.abc`）→ 逐个修正。
- P2.4 大量 E501 超长 → 签名/多行 dict 换行。
- `ToolCall.id=None` 显式传参触发 pydantic 校验错 → 条件赋值规避。
- mypy Pillow `ImageFile`/`Image` 类型冲突 → 显式标注 `img: Image.Image`。

## 数据流（本阶段视角）

```mermaid
flowchart TD
  Run["Agent.run(user_message)"] --> Start["controller.start<br/>AGENT_RUN_START / USER_MESSAGE"]
  Start --> Loop{"迭代 &lt; max_iterations"}
  Loop -->|"is_aborted"| End1["跳出"]
  Loop --> Obs["operator.observe()<br/>→ ENVIRONMENT_INPUT"]
  Obs --> Think["MessageHistory 重建 +<br/>ToolCallEngine.prepare →<br/>ModelClient.chat → parse"]
  Think --> HasTool{"有 tool_calls?"}
  HasTool -->|是| ExecTool["ToolManager.execute<br/>→ TOOL_CALL / TOOL_RESULT"] --> Loop
  HasTool -->|否| Parse["parse_action(content)"]
  Parse --> IsFin{"action_type == finished?"}
  IsFin -->|是| Final["FINAL_ANSWER + finish"]
  IsFin -->|否| ExecAct["operator.execute(action)"] --> Loop
  Final --> End2["AGENT_RUN_END"]
  End1 --> End2
```

## 下一步

- Phase 3：FastAPI Backend（Task/Session + `run` + SSE 流 + AgentService 桥接）。
- 前置依赖：✅ Phase 2 已就绪（`ModelClient` 抽象待 `OpenAICompatibleClient` 落地；`Agent.run` 待接入 REST/SSE）。
