# Phase 13 模块详解（dev-mentor 讲解）

> 带徒弟模式：前面 12 个阶段造了一个完整的 Agent 系统，但"它到底行不行"还是个主观感觉。
> Phase 13 做评估（Evaluation）：**用一组标准用例 + 一套指标，把"行不行"变成数字**。
> 核心一句话：**能跑 ≠ 跑得好；评估就是把"跑得好"量化成可比较的指标。**

---

## 0. 与前一阶段的承接（承上）

Phase 9 已经能从事件流派生 `Trace`（latency/tokens/cost/tool_calls）——但那是"事后查一笔账"。评估需要"跑一批账，算平均、算成功率"。

Phase 13 就是"批量查账 + 算指标"：评估集（用例）+ 指标脚本（聚合）+ 报告（输出）。它几乎**零新架构**，全是复用 Phase 9 的 `Trace` + Phase 2 的 Agent。

---

## 1. 为什么评估重要：能跑 ≠ 跑得好

### 是什么 / 用来干什么
一个 Agent 系统，你改了 prompt、换了模型、调了 refine 上限，怎么知道"改好了还是改坏了"？靠感觉？不行。**评估用一组固定用例 + 固定指标，让每次改动都能对比数字**。

### 类比
评估 = **体检报告**。你平时感觉"身体还行"（能跑），但只有抽血化验（评估）才知道各项指标（成功率/延迟/成本）是否正常。改了"生活习惯"（代码），下次体检对比数字就知道有没有用。

### 关键指标（§26）
- **成功率**：多少任务跑出了 final_answer。
- **延迟 / token / 成本**：平均跑多快、花多少。
- **工具调用成功率**：工具出错了几次。
- **refine 次数**：图像生成返工了几次。

---

## 2. 评估集：标准"考题"

### 关键代码
```python
@dataclass
class EvalCase:
    id: str
    category: str   # "qa" | "image" | "web"
    goal: str

CASES = [
    EvalCase("qa-1", "qa", "什么是 AgentMesh？"),
    EvalCase("image-1", "image", "生成一张猫的图片"),
    ...
]
```

**为什么分 category？** 因为不同类任务要分开看指标——图像生成和问答的成功率不能混在一起比（苹果和橘子）。§26 就分了三类：图像 10 条、网页 5 条、问答 10 条。

**类比**：考试分科目。数学和语文分开统计成绩，混在一起"平均分"没意义。

---

## 3. compute_metrics：从 Trace 派生指标（复用 Phase 9）

### 关键设计：指标全从 `Trace` 派生，不重造
```python
def compute_metrics(traces: list[Trace]) -> EvalMetrics:
    success = sum(1 for t in traces if t.success)
    latencies = [t.latency_ms for t in traces if t.latency_ms is not None]
    tokens = [t.total_prompt_tokens + t.total_completion_tokens for t in traces]
    ...
```

**为什么能这么"白嫖"？** 因为 Phase 9 已经把事件流聚合成 `Trace` 了（latency/tokens/cost/tool_calls 都算好了）。评估只是对一批 Trace 做**平均和计数**。**这是"单一事实源 + 派生数据"红利的又一次兑现**——前面埋的 `Trace`，现在直接变成评估指标。

### 一个小改动：给 Trace 补 `success`
Phase 9 的 `Trace` 没有"任务成没成"这个字段。Phase 13 补上：
```python
success=any(e.type == "final_answer" for e in events)
```
一行派生：**有 final_answer 就算成功**。这就是"评估"和"观测"的边界——观测记录事实，评估给事实下结论。

---

## 4. runner：把"跑 + 测 + 报"串起来

### 关键设计：失败也收集 Trace
```python
async def run_case(case, client):
    agent = Agent(..., client=client, ...)
    try:
        await agent.run(case.goal)
    except Exception:
        pass   # ★ 失败也收集 trace
    ...
    return build_trace(case.id, stored)
```

**为什么失败也要收 Trace？** 因为"失败样例分析"是评估的重要一环——你要知道**哪些用例失败了、为什么失败**。如果失败就抛异常不记录，评估就只看到"成功率 80%"却不知道为什么 20% 失败。

**类比**：考试不能只报总分，还要看**错题**。错题分析（失败样例）才是提分的关键。

### client 可注入
```python
async def run_eval(cases, client_factory):
    traces = [await run_case(c, client_factory(c)) for c in cases]
    return traces, compute_metrics(traces)
```

`client_factory` 可以返回 mock（当前）或真实模型（Phase 14）——**换评估对象不改评估框架**，又是依赖注入。

---

## 5. 完整数据流（端到端）

```mermaid
flowchart LR
  C[评估集] --> R[run_eval]
  R --> A[Agent 跑每个用例]
  A --> T["Trace（latency/tokens/cost/success）"]
  T --> M[compute_metrics 聚合]
  M --> P[format_report → JSON]
```

---

## 6. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| 评估集 + 指标 | Benchmark / 回归测试 | Phase 14 真实模型对比 |
| 指标从 Trace 派生 | 派生数据复用 | Phase 14 README Benchmark 节 |
| client 可注入 | 依赖注入 | Phase 14 换真实模型评估 |
| 失败也收 Trace | 错误分析 | Phase 14 失败样例 |

---

## 7. 当前不足（启下）

1. **mock 模型评估**：当前数字证明"链路对"，不是"真实性能"。→ Phase 14 接真实模型再评一次。
2. **缺 Demo 展示**：三大 Demo（图像自检 / 网页自动化 / 知识库 HITL）没组装。→ **Phase 14**。
3. **README 待完善**：无架构图、无 Benchmark 节。→ Phase 14。
4. **评估集只有 6 条**、无 CSV、失败分析只算了 tool_error_count。

## 下一步建议

1. **亲手跑一次评估**：写个临时脚本 `run_eval(load_cases(), 工厂)` 打印 `format_report`，看 JSON 报告长什么样——体会"指标从 Trace 来"。
2. **读 `test_evaluator.py`**：`compute_metrics` 的成功率/latency/tokens 计算是纯逻辑，可执行规格。
3. **进入 Phase 14**：收尾——README 架构图 + 3 个 Demo 演示 + 简历/QA 素材。

有什么不明白的地方吗？
