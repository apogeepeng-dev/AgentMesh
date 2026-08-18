# Phase 09 模块详解（dev-mentor 讲解）

> 带徒弟模式：前面八个阶段让 Agent"能思考、协作、动手、看图、画图、查文档"，但都是"黑盒"——跑完了不知道中间发生了什么。
> Phase 9 给它装"行车记录仪"：**从事件流里，把一次任务的完整 Trace 挖出来**（跑了多久、调了几次模型、花多少钱）。

---

## 0. 与前一阶段的承接（承上）

Phase 2 立了一条铁律：**事件流是单一事实源**——Agent 运行期间发生的每一件事都记成事件。Phase 3 把它持久化到 `EventStore`。但"有数据"不等于"看得懂"。

Phase 9 做"看得懂"这一步：**从同一份事件流，派生出结构化 Trace 和成本统计**，不另建旁路状态。这是 §14.1 的核心思想，也是本阶段最重要的架构课。

---

## 1. 可观测性为什么是"简历卖点"（§14）

### 是什么 / 用来干什么
一个 Agent 系统跑起来，你要能回答三个问题：
1. **发生了什么**（Trace）——一次任务跑了哪些步骤。
2. **跑得怎么样**（性能）——耗时多少、调了几次模型。
3. **花了多少钱**（成本）——token 消耗 × 单价。

**为什么它是卖点？** 大多数 Demo 项目只把 Agent 跑通就完事。能**自研 Trace 系统**（不是装个现成工具），说明你理解"生产级系统要可观测"。§14.2 甚至专门标注：MVP 自研 TraceStore，是简历硬卖点。

### 技术栈在这里发挥的作用
- **事件流（Phase 2）**：可观测性的数据源。没有"单一事实源"，Trace 就是各模块各记各的，对不上账。

---

## 2. 事件驱动 Trace：不建旁路状态（§14.1）

### 核心设计：从事件流"派生"，而非"另存"
```
latency  ← 首尾事件时间戳差
llm 调用 ← assistant_message 事件（含 usage）
tool 调用 ← tool_call / tool_result 事件
token/cost ← usage + 单价表
```

**为什么这是对的？** 如果你单独维护一份"Trace 数据"，就得保证它和事件流**时刻同步**——事件流加一个事件，Trace 也得记一笔，忘了就不同步（bug）。而从事件流**现场聚合**（`build_trace`），永远一致，因为只有一份数据。

**类比**：银行流水（事件流）是唯一账本。报表（Trace）不是另记账本，而是**每次从流水现算**。流水是唯一的，报表永远不会和流水对不上。

---

## 3. usage 提取：钱从哪来（§14.1）

### 关键设计：usage 从模型响应里"顺手"带出来
OpenAI 兼容接口的响应里有个 `usage` 字段（`prompt_tokens`/`completion_tokens`）。Phase 9 在 `Agent._think` 里把它取出来，塞进 `assistant_message` 事件：

```python
response = await self.client.chat(request)
usage = response.get("usage")          # ① 从响应取 usage
self.event_stream.create_event(ASSISTANT_MESSAGE, self._assistant_data(parsed, usage))  # ② 写进事件
```

**为什么放在 Agent 而不是引擎？** 引擎（ToolCallEngine）有三个实现，改它要改三处。放在 `_think`（Agent 层），改一处就够。**改动的"落点"选在"只改一处的地方"**。

---

## 4. CostCalculator：单价表（§14.2）

### 是什么 / 用来干什么
token 数有了，要换算成钱，需要**单价表**（每 1M tokens 多少钱，input/output 分开计价）：

```python
DEFAULT_PRICES = {"deepseek-chat": (0.14, 0.28), "gpt-4o": (2.5, 10.0), ...}

class CostCalculator:
    def cost(self, model_id, prompt_tokens, completion_tokens):
        in_price, out_price = self._prices.get(model_id, (0.0, 0.0))
        return prompt_tokens/1e6*in_price + completion_tokens/1e6*out_price
```

**两个细节**：
1. **input/output 分开计价**：模型读入（prompt）和输出（completion）价格不同，通常输出更贵。
2. **未知模型返回 0**：不认识的模型不瞎报一个数，报 0（诚实，比乱猜好）。

**类比**：单价表 = 餐厅菜单。消费（token）数有了，乘菜单价（单价表）就是账单。没上菜单的菜（未知模型），不收费（0）。

---

## 5. build_trace：流水 → 报表（§14.1）

### 关键代码
```python
def build_trace(task_id, events, model_id, cost_calculator):
    llm_calls = []  # 从 assistant_message 事件聚合
    tool_calls = []  # 从 tool_call/tool_result 事件聚合
    for event in events:
        if event.type == "assistant_message":
            usage = event.data.get("usage") or {}
            ...  # 累加 tokens，算 cost
        elif event.type == "tool_call":
            ...  # 记工具名
        elif event.type == "tool_result" and event.data.get("error"):
            tool_calls[-1].error = ...  # 错误关联到最近一次工具调用
    latency = (events[-1].timestamp - events[0].timestamp) * 1000
    return Trace(...)
```

### 一个体现"细心"的点：工具错误关联
`tool_result` 事件带 `error` 时，要把它**关联回对应的 `tool_call`**。因为工具调用是顺序的，MVP 用"最近一次 tool_call"关联。这个细节说明你考虑了"错误要落到具体哪次调用上"——生产级的 Trace 就是这样一点点抠出来的。

---

## 6. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant A as Agent 循环
    participant E as 事件流
    participant S as EventStore
    participant B as build_trace
    participant API as Trace API

    A->>E: assistant_message(含 usage) / tool_call / tool_result ...
    E->>S: durable 事件落库（seq）
    API->>S: get_events(task_id)
    S-->>API: 事件列表
    API->>B: build_trace(events, model_id)
    B-->>API: 结构化 Trace（latency/llm/tool/tokens/cost）
```

---

## 7. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| 事件驱动 Trace | Event Sourcing / 单一事实源 | Phase 10 审计日志 |
| 现场聚合（不另存） | 派生数据 vs 存储数据 | Phase 13 评估指标 |
| usage 提取落点选择 | 最小改动原则 | 全程 |
| 单价表可注入 | 依赖倒置 | Phase 12 配置化 |
| trace_id 预留 | 分布式 Tracing（OTel） | 后续接 Langfuse |

---

## 8. 当前不足（启下）

1. **API 裸奔**：没有任何认证，谁都能创建/运行/查询任务。→ **Phase 10 Auth/RBAC**。
2. **高危工具审批没接**：Phase 5 埋了 `requires_approval` 标记，但"暂停→人工审批→恢复/拒绝"的流程还没做。→ Phase 10 HITL。
3. **无限流**：没有 rate limit，会被刷爆。→ Phase 10。
4. **无分布式 Trace**（trace_id/span_id、Langfuse/OTel）。→ 后续。
5. **单价表硬编码**。→ 配置化。

## 下一步建议

1. **亲手加一个指标**：在 `build_trace` 里加"tool_calls 总数"或"错误工具数"，看 Trace 输出——体会"从事件派生指标"的套路。
2. **读 `test_trace_api.py`**：它走"建任务→运行→查 Trace"完整链路，是可执行规格。
3. **进入 Phase 10**：加锁（Auth/RBAC/HITL 审批/限流）。

有什么不明白的地方吗？
