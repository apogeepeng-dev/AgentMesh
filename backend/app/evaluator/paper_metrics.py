"""Agent 能力评测指标（论文口径）。

## 为什么用这些名字

这些指标在 agent / tool-use 论文里有公认含义，报出来别人能立刻对上号：

| 指标 | 出处 | 定义（本项目实现） |
|---|---|---|
| **SR** (Success Rate) | AgentBench / WebArena / OSWorld | 通过的运行数 / 总运行数（micro） |
| **pass@1** | HumanEval 系列 | 每条任务**第一次**运行通过的比例（macro，按任务平均） |
| **pass^k** | **τ-bench** | 每条任务的 **k 次运行全部通过** 的比例（macro）——衡量可靠性 |
| **Reliability Gap** | 本文 | `pass@1 − pass^k`：重复运行时的不稳定程度 |
| **Tool F1** | **BFCL** / ToolBench | 工具调用的 precision/recall 调和平均（按去重集合算） |
| **Irrelevance Detection** | **BFCL** 有独立项 | 不需要工具时**确实没调**任何工具的比例 |
| **Step Efficiency** | WebArena 类（steps） | `optimal_steps / actual_steps`，封顶 1.0 |
| **Cost / Task** | τ-bench | 单任务平均成本（$），另给 cost-per-success |
| **Latency p50 / p95** | 工程通用 | 端到端耗时（墙钟，不依赖 trace） |

## 口径纪律

- **micro 与 macro 要分开**：SR 是 micro（每次运行一个样本），pass@1/pass^k 是 macro
  （每条任务一个样本）。二者在 trial 数不等时**不可互换**。
- **跳过 ≠ 失败**：能力不可用的任务不计入分母，单独报 `skipped`。
- **延迟用墙钟**：从 `run_task` 到事件流结束，包含调度与落库；不依赖 trace 聚合
  （之前报告里 `avg_latency_ms=0` 就是这个坑）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean

from app.evaluator.judge import CaseVerdict


def percentile(values: list[float], pct: float) -> float:
    """线性插值分位数（pct 取 0–100）。空列表返回 0。"""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    weight = rank - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def tool_f1(precision: float | None, recall: float | None) -> float | None:
    """precision/recall 的调和平均。任一为空或都为 0 时返回 None/0。"""
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


@dataclass
class TaskTrials:
    """一条任务的 k 次运行（k = trials）。"""

    case_id: str
    category: str
    difficulty: str
    verdicts: list[CaseVerdict]
    expected_tools: tuple[str, ...] = ()
    optimal_steps: int | None = None
    fault: str | None = None

    @property
    def passed_all(self) -> bool:
        return bool(self.verdicts) and all(v.passed for v in self.verdicts)

    @property
    def passed_first(self) -> bool:
        return bool(self.verdicts) and self.verdicts[0].passed

    @property
    def pass_count(self) -> int:
        return sum(1 for v in self.verdicts if v.passed)

    def step_efficiency(self) -> float | None:
        """`optimal / actual`，封顶 1.0。actual 为 0 且 optimal>0 时记 0。"""
        if self.optimal_steps is None or not self.verdicts:
            return None
        scores: list[float] = []
        for verdict in self.verdicts:
            if verdict.steps <= 0:
                scores.append(1.0 if self.optimal_steps == 0 else 0.0)
            else:
                scores.append(min(1.0, self.optimal_steps / verdict.steps))
        return mean(scores)


@dataclass
class SliceMetrics:
    """一个切片（按类别 / 难度）的汇总。"""

    name: str
    n_tasks: int = 0
    n_runs: int = 0
    passed_runs: int = 0
    success_rate: float = 0.0
    pass_at_1: float = 0.0
    pass_hat_k: float = 0.0
    step_efficiency: float | None = None


@dataclass
class BenchMetrics:
    """一次基准运行的完整指标。"""

    model: str = ""
    config: str = ""
    trials: int = 1
    n_tasks: int = 0
    n_runs: int = 0
    skipped: int = 0
    # --- 正确性 ---
    success_rate: float = 0.0
    pass_at_1: float = 0.0
    pass_hat_k: float = 0.0
    reliability_gap: float = 0.0
    # --- 工具 ---
    tool_precision: float | None = None
    tool_recall: float | None = None
    tool_f1: float | None = None
    irrelevance_detection: float | None = None
    # --- 效率 ---
    avg_steps: float = 0.0
    step_efficiency: float | None = None
    excess_steps: float | None = None
    # --- 资源 ---
    avg_prompt_tokens: float = 0.0
    avg_completion_tokens: float = 0.0
    avg_tokens_per_task: float = 0.0
    cost_per_task: float = 0.0
    cost_per_success: float | None = None
    latency_p50: float = 0.0
    latency_p95: float = 0.0
    # --- 归因 ---
    failure_counts: dict[str, int] = field(default_factory=dict)
    by_category: dict[str, SliceMetrics] = field(default_factory=dict)
    by_difficulty: dict[str, SliceMetrics] = field(default_factory=dict)


def _slice(name: str, tasks: list[TaskTrials]) -> SliceMetrics:
    verdicts = [verdict for task in tasks for verdict in task.verdicts]
    if not verdicts:
        return SliceMetrics(name=name)
    efficiencies = [e for task in tasks if (e := task.step_efficiency()) is not None]
    return SliceMetrics(
        name=name,
        n_tasks=len(tasks),
        n_runs=len(verdicts),
        passed_runs=sum(1 for v in verdicts if v.passed),
        success_rate=sum(1 for v in verdicts if v.passed) / len(verdicts),
        pass_at_1=(sum(1 for t in tasks if t.passed_first) / len(tasks)) if tasks else 0.0,
        pass_hat_k=(sum(1 for t in tasks if t.passed_all) / len(tasks)) if tasks else 0.0,
        step_efficiency=(mean(efficiencies) if efficiencies else None),
    )


def compute_bench(
    tasks: list[TaskTrials],
    *,
    model: str = "",
    config: str = "",
    trials: int = 1,
    skipped: int = 0,
) -> BenchMetrics:
    """把逐任务多次运行聚合成论文口径的指标。"""
    if not tasks:
        return BenchMetrics(model=model, config=config, trials=trials, skipped=skipped)

    verdicts = [verdict for task in tasks for verdict in task.verdicts]
    n_runs = len(verdicts)
    passed = sum(1 for v in verdicts if v.passed)

    precisions = [v.tool_precision for v in verdicts if v.tool_precision is not None]
    recalls = [v.tool_recall for v in verdicts if v.tool_recall is not None]
    f1s = [
        value
        for v in verdicts
        if (value := tool_f1(v.tool_precision, v.tool_recall)) is not None
    ]

    # Irrelevance：只统计"期望不调工具"的任务（expected_tools 为空且没要求必调）
    irrelevance_tasks = [t for t in tasks if not t.expected_tools]
    irrelevance_total = sum(len(t.verdicts) for t in irrelevance_tasks)
    irrelevance_ok = sum(
        1
        for t in irrelevance_tasks
        for v in t.verdicts
        if not any("多调工具" in failure for failure in v.failures)
    )
    irrelevance = (irrelevance_ok / irrelevance_total) if irrelevance_total else None

    efficiencies = [e for task in tasks if (e := task.step_efficiency()) is not None]
    excess = [
        verdict.steps - task.optimal_steps
        for task in tasks
        for verdict in task.verdicts
        if task.optimal_steps is not None
    ]

    latencies = [float(v.latency_ms) for v in verdicts if v.latency_ms]
    total_cost = sum(v.cost for v in verdicts)
    tokens = [v.tokens for v in verdicts]
    prompt_tokens = [v.prompt_tokens for v in verdicts]
    completion_tokens = [v.completion_tokens for v in verdicts]

    failure_counts: dict[str, int] = {}
    for verdict in verdicts:
        if not verdict.passed:
            failure_counts[verdict.failure_kind] = (
                failure_counts.get(verdict.failure_kind, 0) + 1
            )

    by_category: dict[str, SliceMetrics] = {}
    for task in tasks:
        by_category.setdefault(task.category, SliceMetrics(name=task.category))
    for category in by_category:
        by_category[category] = _slice(
            category, [t for t in tasks if t.category == category]
        )

    by_difficulty: dict[str, SliceMetrics] = {}
    for task in tasks:
        by_difficulty.setdefault(task.difficulty, SliceMetrics(name=task.difficulty))
    for difficulty in by_difficulty:
        by_difficulty[difficulty] = _slice(
            difficulty, [t for t in tasks if t.difficulty == difficulty]
        )

    pass_at_1 = sum(1 for t in tasks if t.passed_first) / len(tasks)
    pass_hat_k = sum(1 for t in tasks if t.passed_all) / len(tasks)

    return BenchMetrics(
        model=model,
        config=config,
        trials=trials,
        n_tasks=len(tasks),
        n_runs=n_runs,
        skipped=skipped,
        success_rate=(passed / n_runs) if n_runs else 0.0,
        pass_at_1=pass_at_1,
        pass_hat_k=pass_hat_k,
        reliability_gap=pass_at_1 - pass_hat_k,
        tool_precision=(mean(precisions) if precisions else None),
        tool_recall=(mean(recalls) if recalls else None),
        tool_f1=(mean(f1s) if f1s else None),
        irrelevance_detection=irrelevance,
        avg_steps=(mean([v.steps for v in verdicts]) if verdicts else 0.0),
        step_efficiency=(mean(efficiencies) if efficiencies else None),
        excess_steps=(mean(excess) if excess else None),
        avg_prompt_tokens=(mean(prompt_tokens) if prompt_tokens else 0.0),
        avg_completion_tokens=(mean(completion_tokens) if completion_tokens else 0.0),
        avg_tokens_per_task=(mean(tokens) if tokens else 0.0),
        cost_per_task=(total_cost / n_runs) if n_runs else 0.0,
        cost_per_success=(total_cost / passed) if passed else None,
        latency_p50=percentile(latencies, 50),
        latency_p95=percentile(latencies, 95),
        failure_counts=failure_counts,
        by_category=by_category,
        by_difficulty=by_difficulty,
    )


def task_details(tasks: list[TaskTrials]) -> list[dict]:
    """逐任务明细（报告要能让人顺着看到"哪条、为什么"）。"""
    rows: list[dict] = []
    for task in tasks:
        rows.append(
            {
                "id": task.case_id,
                "category": task.category,
                "difficulty": task.difficulty,
                "fault": task.fault,
                "expected_tools": list(task.expected_tools),
                "optimal_steps": task.optimal_steps,
                "passed": [v.passed for v in task.verdicts],
                "tools": [list(v.tools) for v in task.verdicts],
                "steps": [v.steps for v in task.verdicts],
                "failure_kind": [v.failure_kind for v in task.verdicts],
                "failures": [v.failures for v in task.verdicts],
                "answers": [v.answer[:200] for v in task.verdicts],
            }
        )
    return rows


def to_dict(metrics: BenchMetrics) -> dict:
    """JSON 友好（切片也展开）。"""

    def _slice_dict(item: SliceMetrics) -> dict:
        return {
            "tasks": item.n_tasks,
            "runs": item.n_runs,
            "success_rate": round(item.success_rate, 4),
            "pass@1": round(item.pass_at_1, 4),
            "pass^k": round(item.pass_hat_k, 4),
            "step_efficiency": (
                round(item.step_efficiency, 4) if item.step_efficiency is not None else None
            ),
        }

    return {
        "model": metrics.model,
        "config": metrics.config,
        "trials": metrics.trials,
        "tasks": metrics.n_tasks,
        "runs": metrics.n_runs,
        "skipped": metrics.skipped,
        "success_rate": round(metrics.success_rate, 4),
        "pass@1": round(metrics.pass_at_1, 4),
        "pass^k": round(metrics.pass_hat_k, 4),
        "reliability_gap": round(metrics.reliability_gap, 4),
        "tool_precision": (
            round(metrics.tool_precision, 4) if metrics.tool_precision is not None else None
        ),
        "tool_recall": (
            round(metrics.tool_recall, 4) if metrics.tool_recall is not None else None
        ),
        "tool_f1": round(metrics.tool_f1, 4) if metrics.tool_f1 is not None else None,
        "irrelevance_detection": (
            round(metrics.irrelevance_detection, 4)
            if metrics.irrelevance_detection is not None
            else None
        ),
        "avg_steps": round(metrics.avg_steps, 2),
        "step_efficiency": (
            round(metrics.step_efficiency, 4)
            if metrics.step_efficiency is not None
            else None
        ),
        "excess_steps": (
            round(metrics.excess_steps, 2) if metrics.excess_steps is not None else None
        ),
        "avg_prompt_tokens": round(metrics.avg_prompt_tokens, 1),
        "avg_completion_tokens": round(metrics.avg_completion_tokens, 1),
        "avg_tokens_per_task": round(metrics.avg_tokens_per_task, 1),
        "cost_per_task": round(metrics.cost_per_task, 6),
        "cost_per_success": (
            round(metrics.cost_per_success, 6)
            if metrics.cost_per_success is not None
            else None
        ),
        "latency_p50_ms": round(metrics.latency_p50, 1),
        "latency_p95_ms": round(metrics.latency_p95, 1),
        "failure_counts": metrics.failure_counts,
        "by_category": {k: _slice_dict(v) for k, v in metrics.by_category.items()},
        "by_difficulty": {k: _slice_dict(v) for k, v in metrics.by_difficulty.items()},
    }
