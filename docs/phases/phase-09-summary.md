# Phase 09 总结

> Observability：给系统装上"行车记录仪"——从事件流派生一次任务的完整 Trace + token/cost 统计 + 查询 API。

## 与前一阶段的承接（承上）

- Phase 2 确立了**事件流是单一事实源**（17 种事件）；Phase 3 把它持久化到 dao `EventStore`（带 seq）。
- 但事件落库后只能"按序回放"，没有"事后查账"：看不出一次任务跑了多久、调了几次模型、花多少钱。
- **本阶段**补齐可观测：① 从模型响应提取 `usage` 进 `assistant_message` 事件；② `CostCalculator`（单价表）；③ `build_trace` 把事件聚合成结构化 `Trace`（latency/llm_calls/tool_calls/tokens/cost）；④ `GET /api/traces/{task_id}` 查询（DoD：一次任务完整 Trace 可查询）。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `observability/cost.py` | `CostCalculator` + `DEFAULT_PRICES`（每 1M tokens 单价表） |
| `observability/trace.py` | `LlmCall`/`ToolCallTrace`/`Trace` 模型 + `build_trace` |
| `api/routes/traces.py` | `GET /api/traces/{task_id}` 路由 |

### 修改文件

- `runtime/core/agent.py`：`_think` 从模型响应提取 `usage`，写入 `assistant_message` 事件
- `services/agent_service.py`：新增 `get_trace`（任务 → 事件 → Trace）
- `api/routes/__init__.py` / `main.py`：注册 traces 路由

### 关键接口 / 类

- `CostCalculator.cost(model_id, prompt_tokens, completion_tokens) -> float`
- `Trace(task_id, started_at, ended_at, latency_ms, event_count, llm_calls, tool_calls, total_*_tokens, total_cost)`
- `build_trace(task_id, events, model_id, cost_calculator) -> Trace`
- `AgentService.get_trace(task_id) -> Trace | None`
- `GET /api/traces/{task_id}`

### 关键设计决策

1. **事件驱动 Trace（§14.1）**：所有指标从事件流派生，**不另建旁路状态**——latency 来自事件时间戳差，llm/tool 调用来自 `assistant_message`/`tool_call`/`tool_result` 事件，token/cost 来自事件里的 `usage`。
2. **usage 提取放在 Agent 而非引擎**：`Agent._think` 直接从原始 `response.get("usage")` 提取，避免改动 ToolCallEngine 的三个策略实现。
3. **Trace 是"派生"而非"另存"**：不重复存储 Trace，查询时从 EventStore 读事件 + 现场聚合（`build_trace`），单一事实源不变。
4. **单价表可配置**：`CostCalculator` 注入 price map，默认是示例值；未知模型成本记 0（不误报）。
5. **复用 Phase 3 的持久化 + Phase 8 的 DAO 抽象**：`get_trace` 直接读 `EventStore.get_events` + `Task.model_id`。

### 说明（诚实记录的范围取舍）

- **单价表是硬编码示例值**：真实价格需配置（放 .env/配置中心）。
- **无 trace_id/span_id**：分布式 Tracing 预留（§14.2 的 Langfuse/OTel 是 Phase 2 扩展），MVP 只做单任务内聚合。
- **无指标/告警**（Prometheus/Grafana 后置）。
- `latency` 是"首尾事件时间戳差"的粗粒度，未做 ttft/ttlt（需流式响应，Phase 4+ 真模型才有）。

## 验证结果

- pytest：`116 passed` ✅（新增 7：cost 3 + trace 3 + trace_api 1）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 70 source files` ✅
- git：P9.1–P9.3 共 3 个 commit（`0085f56`→`79bde6e`）✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  A[Agent 循环] -->|assistant_message + usage| E[事件流]
  E --> P[EventStore 持久化]
  P --> B[build_trace 聚合]
  B --> T["Trace: latency / llm_calls / tool_calls / tokens / cost"]
  T --> API["GET /api/traces/{task_id}"]
```

## 当前不足（启下）

1. **API 裸奔**：无认证，任何人可创建/运行/查询任务。→ **Phase 10 Auth/RBAC**。
2. **高危工具审批未接**：Phase 5 埋了 `requires_approval` 标记，但没接 HITL（暂停→审批→恢复/拒绝）。→ Phase 10。
3. **无限流**：无 rate limit。→ Phase 10。
4. **无分布式 Trace**（trace_id/span_id、Langfuse/OTel）。→ 后续扩展。
5. **单价表硬编码**。→ 配置化。

## 下一步

- Phase 10：Auth / RBAC / Security（JWT + 权限 + 限流 + 审批 HITL）。
- 前置依赖：✅ Phase 9 已就绪（Trace 可查；`requires_approval` 标记 Phase 5 已备，供审批流接入）。
