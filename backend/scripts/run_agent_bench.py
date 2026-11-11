"""Agent 能力基准（论文口径）：SR / pass@1 / pass^k / Tool-F1 / 步数效率 / 成本 / 延迟。

用法：
    python -m scripts.run_agent_bench --offline            # 秒级，验框架
    python -m scripts.run_agent_bench --live --trials 3    # 真实模型
    python -m scripts.run_agent_bench --live --ablation    # 单 Agent vs 多 Agent 对照

设计纪律：
- 任务集按难度/类别分档，**分档报通过率**，避免拿 easy 充成绩；
- 跳过（能力不可用）不算失败，单独记账；
- 先落盘再渲染（渲染异常不该让测量结果丢失）。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import app.core.config  # noqa: F401  副作用：加载 backend/.env
from app.dao.factory import InMemoryDAOFactory
from app.evaluator.bench import _wrap_client, run_task_trials
from app.evaluator.offline import ScriptedClient, scripted_responses
from app.evaluator.paper_metrics import (
    BenchMetrics,
    TaskTrials,
    compute_bench,
    task_details,
    to_dict,
)
from app.evaluator.taskset import KB_DOCS, bench_cases
from app.operators.image_provider import ImageProvider
from app.runtime.model.resolver import create_client
from app.services.agent_service import AgentService
from app.tools.builtin import DEFAULT_WORKSPACE

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "docs" / "evals"
FIXTURE_NOTE = "demo_note.txt"


class FakeImageProvider(ImageProvider):
    """离线假生图：返回可解码的 256×256 PNG（像素评审不会判缺陷）。"""

    async def generate(self, prompt: str) -> bytes:
        import io

        from PIL import Image

        image = Image.new("RGB", (256, 256))
        image.putdata(
            [
                (x * 3 % 256, y * 5 % 256, (x + y) % 256)
                for y in range(256)
                for x in range(256)
            ]
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def ensure_fixtures() -> None:
    """准备任务依赖的固定数据（可重复，不随外部变化）。"""
    DEFAULT_WORKSPACE.mkdir(parents=True, exist_ok=True)
    (DEFAULT_WORKSPACE / FIXTURE_NOTE).write_text(
        "工作区说明\n这是一份用于评测的固定文本：项目代号 墨衡，值班组 基础架构组。\n",
        encoding="utf-8",
    )


async def build_knowledge() -> Any:
    from app.rag.embedder_bge import BgeM3Embedder
    from app.rag.knowledge_base import KnowledgeBase
    from app.rag.vector_store import InMemoryVectorStore

    knowledge = KnowledgeBase(
        vector_store=InMemoryVectorStore(), embedder=BgeM3Embedder(), reranker=None
    )
    for doc_id, (title, text) in KB_DOCS.items():
        await knowledge.add_document(doc_id, title, text=text)
    return knowledge


def make_factory(
    *,
    mode: str,
    offline: bool,
    knowledge: Any,
    builtin_tools: bool,
) -> Callable[[Any], AgentService]:
    """构造 service 工厂：每条任务一个全新的 service（含故障注入）。"""

    def factory(case: Any) -> AgentService:
        script = scripted_responses(case) if offline else None

        def client_factory(model: Any) -> Any:
            inner = (
                ScriptedClient(list(script))
                if offline and script is not None
                else create_client(model)
            )
            return _wrap_client(inner, case.fault)

        return AgentService(
            InMemoryDAOFactory(),
            client_factory=client_factory,
            knowledge_base=knowledge,
            enable_builtin_tools=builtin_tools,
            workflow=mode,
            image_provider_factory=(lambda: FakeImageProvider()) if offline else None,
        )

    return factory


async def run_config(
    *,
    mode: str,
    offline: bool,
    trials: int,
    knowledge: Any,
    builtin_tools: bool,
    cases: list[Any],
) -> tuple[list[TaskTrials], int]:
    from app.evaluator.agent_runner import split_by_capability

    factory = make_factory(
        mode=mode, offline=offline, knowledge=knowledge, builtin_tools=builtin_tools
    )
    probe = factory(cases[0]) if cases else None
    capabilities = probe.capabilities() if probe is not None else set()
    runnable, skipped = split_by_capability(cases, capabilities)

    results: list[TaskTrials] = []
    for case in runnable:
        results.append(await run_task_trials(case, factory, trials=trials))
    return results, len(skipped)


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def print_report(metrics: BenchMetrics, *, extra: dict[str, Any] | None = None) -> None:
    print(f"\n===== AgentBench · {metrics.config} · {metrics.model} =====")
    print(f"任务 {metrics.n_tasks} / 运行 {metrics.n_runs} / 跳过 {metrics.skipped}"
          f" / trials={metrics.trials}")
    print()
    rows = [
        ("SR (micro)", _fmt(metrics.success_rate), "通过的运行数 / 总运行数"),
        ("pass@1 (macro)", _fmt(metrics.pass_at_1), "每条任务首次运行通过的比例"),
        ("pass^k (macro)", _fmt(metrics.pass_hat_k), "k 次全部通过的比例（τ-bench 可靠性）"),
        ("Reliability Gap", _fmt(metrics.reliability_gap), "pass@1 − pass^k"),
        ("Tool Precision", _fmt(metrics.tool_precision, 3), "调用的工具里有多少是期望的"),
        ("Tool Recall", _fmt(metrics.tool_recall, 3), "期望的工具里调到了多少"),
        ("Tool F1", _fmt(metrics.tool_f1, 3), "P/R 调和平均（BFCL 口径）"),
        ("Irrelevance Det.", _fmt(metrics.irrelevance_detection, 3), "不需要工具时没乱调"),
        ("Avg Steps", _fmt(metrics.avg_steps, 2), "assistant 轮数"),
        ("Step Efficiency", _fmt(metrics.step_efficiency, 3), "optimal / actual，封顶 1"),
        ("Excess Steps", _fmt(metrics.excess_steps, 2), "超出最优步数的平均量"),
        ("Prompt Tokens", _fmt(metrics.avg_prompt_tokens, 1), "每任务平均"),
        ("Completion Tokens", _fmt(metrics.avg_completion_tokens, 1), "每任务平均"),
        ("Cost / Task", f"${metrics.cost_per_task:.6f}", "每任务平均成本"),
        ("Cost / Success", (
            f"${metrics.cost_per_success:.6f}" if metrics.cost_per_success is not None else "-"
        ), "每个通过任务的平均成本"),
        ("Latency p50", f"{metrics.latency_p50:.0f} ms", "墙钟"),
        ("Latency p95", f"{metrics.latency_p95:.0f} ms", "墙钟"),
    ]
    for name, value, note in rows:
        print(f"  {name:<18} {value:<12} {note}")

    print("\n按难度:")
    for name in ("easy", "medium", "hard"):
        item = metrics.by_difficulty.get(name)
        if item is None:
            continue
        print(
            f"  {name:<8} SR={item.success_rate:.3f}  pass@1={item.pass_at_1:.3f}"
            f"  pass^k={item.pass_hat_k:.3f}  n={item.n_tasks}"
        )

    print("\n按类别:")
    for name, item in sorted(metrics.by_category.items()):
        eff = f"{item.step_efficiency:.3f}" if item.step_efficiency is not None else "-"
        print(
            f"  {name:<12} SR={item.success_rate:.3f}  pass^k={item.pass_hat_k:.3f}"
            f"  eff={eff}  n={item.n_tasks}"
        )

    if metrics.failure_counts:
        print("\n失败归因:")
        for kind, count in sorted(metrics.failure_counts.items(), key=lambda kv: -kv[1]):
            print(f"  {kind:<18} {count}")


def write_bench_report(
    payload: dict[str, Any], out_dir: Path
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    json_path = out_dir / f"bench-{stamp}.json"
    md_path = out_dir / f"bench-{stamp}.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines: list[str] = ["# AgentBench 报告", ""]
    for config, metrics in payload["runs"].items():
        lines += [f"## {config}", ""]
        head = (
            f"- model: `{metrics['model']}` · trials: {metrics['trials']}"
            f" · tasks: {metrics['tasks']} · runs: {metrics['runs']}"
            f" · skipped: {metrics['skipped']}"
        )
        lines.append(head)
        lines += ["", "| 指标 | 值 |", "|---|---|"]
        for key in (
            "success_rate",
            "pass@1",
            "pass^k",
            "reliability_gap",
            "tool_precision",
            "tool_recall",
            "tool_f1",
            "irrelevance_detection",
            "avg_steps",
            "step_efficiency",
            "excess_steps",
            "avg_prompt_tokens",
            "avg_completion_tokens",
            "cost_per_task",
            "cost_per_success",
            "latency_p50_ms",
            "latency_p95_ms",
        ):
            lines.append(f"| {key} | {metrics.get(key)} |")
        lines += ["", "| 类别 | SR | pass@1 | pass^k | 效率 | n |", "|---|---|---|---|---|---|"]
        for name, item in metrics["by_category"].items():
            lines.append(
                f"| {name} | {item['success_rate']} | {item['pass@1']} |"
                f" {item['pass^k']} | {item['step_efficiency']} | {item['tasks']} |"
            )
        lines += ["", "| 难度 | SR | pass@1 | pass^k | n |", "|---|---|---|---|---|"]
        for name, item in metrics["by_difficulty"].items():
            lines.append(
                f"| {name} | {item['success_rate']} | {item['pass@1']} |"
                f" {item['pass^k']} | {item['tasks']} |"
            )
        lines.append("")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


async def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--workflow", default="off", choices=["off", "auto", "force"])
    parser.add_argument(
        "--ablation", action="store_true", help="对照单 Agent(off) 与多 Agent(force)"
    )
    parser.add_argument("--builtin-tools", action="store_true", default=True)
    parser.add_argument("--with-knowledge", action="store_true", default=True)
    parser.add_argument("--only", default="")
    parser.add_argument("--difficulty", default="")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    if not args.live:
        args.offline = True

    ensure_fixtures()
    cases = bench_cases()
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [c for c in cases if c.id in wanted]
    if args.difficulty:
        cases = [c for c in cases if c.difficulty == args.difficulty]

    knowledge = None
    if args.with_knowledge and args.live:
        print("[知识库] 建索引（首次加载 bge-m3，约 20-60s）…")
        knowledge = await build_knowledge()
        print(f"[知识库] {knowledge.stats().chunks} 块 / {len(KB_DOCS)} 篇")

    configs = ["off", "force"] if (args.ablation and args.live) else [args.workflow]
    runs: dict[str, dict[str, Any]] = {}
    metric_objs: dict[str, BenchMetrics] = {}
    details: dict[str, Any] = {}
    started = time.time()
    run_id = uuid.uuid4().hex[:12]

    for config in configs:
        print(f"\n[运行] workflow={config} trials={args.trials} …")
        results, skipped = await run_config(
            mode=config,
            offline=bool(args.offline),
            trials=args.trials,
            knowledge=knowledge,
            builtin_tools=args.builtin_tools,
            cases=cases,
        )
        metrics = compute_bench(
            results,
            model="deepseek-chat" if args.live else "scripted",
            config=f"workflow={config}",
            trials=args.trials,
            skipped=skipped,
        )
        metric_objs[config] = metrics
        runs[config] = to_dict(metrics)
        details[config] = task_details(results)

    payload = {
        "run_id": run_id,
        "mode": "live" if args.live else "offline",
        "started_at": started,
        "taskset": f"{len(cases)} tasks",
        "runs": runs,
        "cases": details,
    }
    json_path, md_path = write_bench_report(payload, Path(args.out))
    print(f"\n[已落盘] {json_path}")
    print(f"[已落盘] {md_path}")

    for metrics in metric_objs.values():
        print_report(metrics)

    if len(metric_objs) == 2:
        a, b = metric_objs["off"], metric_objs["force"]
        print("\n===== 消融对照（单 Agent → 多 Agent） =====")
        print(f"  {'指标':<18} {'off':>10} {'force':>10} {'Δ':>10}")
        for label, va, vb in (
            ("SR", a.success_rate, b.success_rate),
            ("pass@1", a.pass_at_1, b.pass_at_1),
            ("pass^k", a.pass_hat_k, b.pass_hat_k),
            ("Step Efficiency", a.step_efficiency or 0.0, b.step_efficiency or 0.0),
        ):
            print(f"  {label:<18} {va:>10.4f} {vb:>10.4f} {vb - va:>+10.4f}")
        for label, va2, vb2, kind in (
            ("Cost / Task", a.cost_per_task, b.cost_per_task, "usd"),
            ("Latency p50", a.latency_p50, b.latency_p50, "ms"),
            ("Latency p95", a.latency_p95, b.latency_p95, "ms"),
            ("Prompt Tokens", a.avg_prompt_tokens, b.avg_prompt_tokens, "num"),
            ("Completion Tokens", a.avg_completion_tokens, b.avg_completion_tokens, "num"),
            ("Steps", a.avg_steps, b.avg_steps, "num"),
        ):
            delta = (vb2 - va2) / va2 if va2 else 0.0
            if kind == "usd":
                left, right = f"${va2:.6f}", f"${vb2:.6f}"
            elif kind == "ms":
                left, right = f"{va2:.0f} ms", f"{vb2:.0f} ms"
            else:
                left, right = f"{va2:.1f}", f"{vb2:.1f}"
            print(f"  {label:<18} {left:>12} {right:>12} {delta:>+9.1%}")


if __name__ == "__main__":
    asyncio.run(main())
