# Phase 04 模块详解（dev-mentor 讲解）

> 带徒弟模式：Phase 2 造了"发动机"（单个 Agent），Phase 3 给它接了"方向盘"（HTTP），
> Phase 4 教它"团队协作"——用 LangGraph 把多个 Agent 编排成一张图。
> 核心一句话：**单个 Agent 是"怎么循环"，LangGraph 是"多个 Agent 怎么协作、分支、循环"。**

---

## 0. 与前一阶段的承接（承上）

Phase 2 交付的 `Agent.run()` 是**一个** Agent 的 Observe→Think→Act 循环；Phase 3 让它能通过 HTTP 跑。但它们都是"一次只跑一个 Agent"。真实任务需要分工：一个拆解、一个查资料、一个生成、一个检查。

Phase 4 解决的就是"**分工协作**"。它不重写 Agent，而是**在 Agent 之上加一层编排**——这正是 §3.3 最重要的边界：

| 关注点 | 归属 |
|---|---|
| 单个 Agent 怎么循环 | Agent Runtime（Phase 2） |
| 多个 Agent 怎么协作/分支/循环 | LangGraph（Phase 4） |

**这是你面试时最该讲清的一句话：编排层和执行层解耦。**

---

## 1. LangGraph 定位：只做"图"，不碰"循环"（§6.1）

### 是什么 / 用来干什么
LangGraph 是一个**图编排库**：把节点（Agent）和边（数据流/路由）画成一张图，它负责"按图的规则调度节点、在节点间传递状态、支持循环和分支"。

### 类比
LangGraph 像**公司流水线的调度系统**：
- 每个节点 = 一个工人（Agent），工人怎么干活（循环思考）是工人自己的事；
- 调度系统只负责"这个工件下一步交给谁、是否返工、什么时候结束"；
- **调度系统绝不下场替工人干活**（LangGraph 不碰单 Agent 循环）。

这纠正了一个常见误解：LangGraph 不是"更高级的 Agent"，它和 Agent 是**两个正交的维度**——Agent 管"执行"，LangGraph 管"编排"。

### 技术栈在这里发挥的作用
- **LangGraph（基于 LangChain）**：提供 `StateGraph`、`add_node`、`add_conditional_edges`、`compile(checkpointer=...)`。选它是因为 §1.2 需求硬约束 + 它的 checkpoint/interrupt 原生支持 HITL 与断点恢复（Phase 10 会用）。

---

## 2. `WorkflowState`：节点间共享的"传递单"（§6.2）

### 是什么 / 用来干什么
多个 Agent 协作，需要共享状态（任务目标、子任务、refine 次数、最终结果）。`WorkflowState` 就是这张"跨节点传递的状态单"。

### 关键代码 + `total=False` 的含义

```python
class WorkflowState(TypedDict, total=False):
    goal: str                # 任务目标
    plan: list[str]          # planner 拆解的子任务
    retry_count: int         # critic 判失败次数
    image_result: str        # image 的输出
    final_result: str        # 最终结果
    ...
```

`total=False` 表示**所有字段可选**：初始状态只给 `goal`，其余字段由各节点**逐步填充**。LangGraph 会把每个节点 `return` 的 dict **合并**进 state（partial update），下一个节点就能读到。

**类比**：一张共享的快递单，每个经手的工人只填自己那几栏，单子全程流转，最后收货人看到所有栏都填好了。

### 技术栈在这里发挥的作用
- **`TypedDict`（`typing`）**：给"状态单"加字段类型约束，但运行时它就是普通 dict，轻量、无框架依赖。

---

## 3. 节点薄壳 `wrap_agent`：编排与执行的接口（§6.4）

### 是什么 / 用来干什么
LangGraph 的节点是普通函数，而我们的 Agent 是 Runtime 对象。`wrap_agent` 是**胶水**：把一个 Runtime Agent 包成一个 LangGraph 节点函数。

### 关键代码

```python
def wrap_agent(runtime, agent_type):
    async def node(state):
        agent = runtime.create_agent(agent_type)          # ① 建 Agent
        unsubscribe = agent.event_stream.subscribe(
            runtime.global_bus.send_event                   # ② 桥接：Agent 事件 → 全局流
        )
        try:
            result = await agent.run(state.get("goal", ""))  # ③ 跑 Agent
        finally:
            unsubscribe()
        return {f"{agent_type}_result": result}             # ④ 结果写回 state
    return node
```

四个步骤对应四个关注点：**建 → 桥 → 跑 → 写**。节点只关心"Agent 完成后往 state 写什么"，Agent 内部的每一步事件通过 `global_bus` 统一对外流式输出（这就是 §6.4 的"事件桥接"，也是 §22 点名的 Phase 4 难点）。

### 为什么"事件桥接"是难点？
每个 Agent 有自己的 `event_stream`（Phase 2 的设计），但一张图里有 5 个 Agent，前端/可观测层想要**一条统一的事件流**。解法不是改 Agent，而是**订阅转发**：把每个 Agent 的事件流订阅到全局 bus 上。**执行层的"多流"在编排层收敛成"一河"**，且 Agent 代码零改动。

---

## 4. `StateGraph` + 路由：图怎么画（§6.3 / §19.6）

### 关键代码

```python
def build_orchestrator(runtime):
    g = StateGraph(WorkflowState)
    g.add_node("planner", wrap_agent(runtime, "planner"))
    for name in ("research", "vision", "image"):
        g.add_node(name, wrap_agent(runtime, name))
    g.add_node("critic", _make_critic_node(runtime))
    g.add_node("finalize", _make_finalize_node())

    g.add_edge(START, "planner")
    g.add_conditional_edges("planner", supervisor_route, {...})  # 条件分支
    for name in ("research", "vision", "image"):
        g.add_edge(name, "critic")
    g.add_conditional_edges("critic", critic_route, {...})       # 回边
    g.add_edge("finalize", END)
    return g.compile(checkpointer=MemorySaver())
```

### 两种"边"（这是理解图的核心）

1. **`add_edge(A, B)`**：固定边，A 跑完一定去 B。
2. **`add_conditional_edges(A, route_fn, mapping)`**：条件边，A 跑完后调用 `route_fn(state)`，它返回一个字符串 key，`mapping` 把 key 映射到下一个节点。

**类比**：固定边是"下一站固定"；条件边是"到了一个岔路口，根据当前状态（快递单上填的内容）决定左转还是右转"。

### 路由函数

```python
def supervisor_route(state):
    text = state["goal"] + " " + " ".join(state.get("plan", []))
    if "图" in text or "image" in text.lower():
        return "image"
    if "搜" in text or "查" in text:
        return "research"
    return "finalize"
```

MVP 用**关键词规则**（"图"→image、"搜"→research）。真实的 Supervisor 是 LLM 决策（Phase 6+），但**路由函数的签名不变**——换的只是内部实现。这就是"依赖倒置"在路由上的体现。

---

## 5. refine 回边 + 上限：图的"循环"（§6.3 的核心）

### 是什么 / 用来干什么
Critic 检查生成结果，不合格就**回边**让 Image 重新生成，合格才结束。这是"图"和"链"的本质区别：**链只能前进，图可以绕圈**。

### 关键设计：为什么必须设上限？
```python
MAX_REFINE_ROUNDS = 2

def critic_route(state):
    if state.get("critic_result") == "pass":
        return "finalize"
    if state.get("image_result") is not None and state.get("retry_count", 0) < MAX_REFINE_ROUNDS:
        return "image"          # 回边 refine
    return "finalize"           # 超限，强制结束
```

如果没有上限，一个"永远不合格"的 Critic 会让图**死循环**。`retry_count` 由 critic 节点在判失败时累加，`critic_route` 用它当刹车。

**类比**：返工不能无限返——工厂规定"最多返工 2 次，还不行就按当前版本交付或人工介入"。这是 §22 点名的 Phase 4 难点之二。

### 技术栈在这里发挥的作用
- **LangGraph 的循环能力**：`add_conditional_edges("critic", ..., {"image": "image", ...})` 中，映射回 `image` 就构成了 `image → critic → image` 的环。这是 LangGraph 相比"纯函数链"（如 LangChain 的 LCEL）的核心优势——**原生支持循环**。

---

## 6. checkpointer：图的"存档点"

### 是什么 / 用来干什么
`compile(checkpointer=MemorySaver())` 让图**每跑一步都存一份快照**。作用是：① 崩溃后能从断点恢复；② 支持 `interrupt`（人工审批暂停）——后者是 Phase 10 HITL 的基础。

### 类比
就像单机游戏的**存档点**：走几步存一下，死了不用从头玩。MVP 用内存存档（`MemorySaver`，重启即丢），Phase 9 换成 PostgreSQL 存档（持久化）。

### 为什么现在就要接 checkpointer？
即使现在只用内存、不做断点恢复，**接口先接上**，Phase 9 换 `PostgresSaver` 时业务代码零改动——又是"依赖倒置"。

---

## 7. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant U as 调用方
    participant G as LangGraph 图
    participant N as 节点(wrap_agent)
    participant A as Runtime Agent
    participant B as 全局事件总线

    U->>G: ainvoke({goal})
    G->>N: planner 节点(state)
    N->>A: create_agent + run(goal)
    A-->>N: 事件流 → 订阅转发
    N-->>B: 事件（全局流）
    N-->>G: {planner_result}
    G->>G: supervisor_route(state) 决定下一个
    G->>N: image 节点
    Note over G,N: image → critic →（reject 且未超限）→ image 回边
    G->>N: finalize 节点 → {final_result}
    G-->>U: 最终 state（含 final_result）
```

---

## 8. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| LangGraph 图编排 | 状态机 / 工作流引擎 | Phase 7 图像生成 refine 闭环 |
| `wrap_agent` 节点薄壳 | 适配器模式（Agent↔节点） | Phase 5 每个节点注入 MCP 工具 |
| 条件边 + 路由函数 | 策略模式（路由可替换） | Phase 6 LLM 路由替换规则路由 |
| `retry_count` 上限 | 熔断/防死循环 | Phase 7 Critic 真实评分 |
| `MemorySaver` checkpointer | 持久化 / 断点恢复 | Phase 9/10 PostgreSQL + HITL |

---

## 9. 当前不足（启下）

1. **Agent 全是 mock**：Planner 拆解、Critic 评分都是假数据，`NoopOperator` 无真实环境。→ Phase 6（VLM）/7（图像）/10（真实 Operator）。
2. **工具是空的**：每个 Agent 的 `ToolManager` 没有工具，Agent 只能"空谈"不能"动手"。→ **Phase 5 接入 MCP 工具**。
3. **路由靠关键词**：不是智能决策。→ Phase 6 换 LLM Supervisor。
4. **checkpoint 不持久**：重启丢存档。→ Phase 9 换 PostgreSQL。
5. **还没接到 HTTP**：这张图暂时只能代码里 `ainvoke`，不能 API 触发。→ 后续接回 Phase 3 的 REST/SSE。

## 下一步建议

1. **亲手改图**：在 `graph.py` 的 `supervisor_route` 里加一个"搜"关键词的分支，看 `test_workflow_graph.py` 里 research 路由测试是否还能过——体会"改路由不改 Agent"。
2. **读一遍 `test_workflow_graph.py` 的 4 个用例**：它们分别覆盖"图跑通 / refine 上限 / 事件桥接 / 路由分支"，是图行为的可执行规格。
3. **进入 Phase 5**：接 MCP 工具，让 Agent 从"空谈"变"能动手"。

有什么不明白的地方吗？
