"""Agent 评测报告：**先落盘，再渲染**。

这条纪律来自 RAG 评测踩过的坑：先画图、后落盘，结果图表渲染抛异常，
三分钟的测量结果全丢。所以这里把"写文件"和"打屏幕"分成两步，且写文件在前。

产物：
- ``agent-<ts>.json``：机器可读（含逐用例归因），供后续对比/回归；
- ``agent-<ts>.md``：人可读（配置、总览、分类、逐用例、失败归因）。

同时记录 ``run_id`` / 时间戳 / 模型 / 模式：LLM 有随机性，**跨运行比较必须知道
两次跑的是不是同一套配置**，否则数字没法解释。
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.evaluator.agent_metrics import AgentEvalMetrics
from app.evaluator.cases import EvalCase
from app.evaluator.judge import CaseVerdict

COMPARISON_RULE = (
    "同一批用例、同一模型、同一 workflow 配置下的结果才可横向比较；"
    "单次运行有随机性，报告数字均标注为「单次运行」。"
)


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def build_payload(
    *,
    metrics: AgentEvalMetrics,
    verdicts: list[CaseVerdict],
    skipped: list[EvalCase],
    config: dict[str, Any],
) -> dict[str, Any]:
    return {
        "run_id": config.get("run_id"),
        "mode": config.get("mode"),
        "model": config.get("model"),
        "workflow": config.get("workflow"),
        "started_at": config.get("started_at"),
        "config": config,
        "metrics": {
            **asdict(metrics),
            "pass_rate": round(metrics.pass_rate, 4),
            "tool_precision": (
                round(metrics.tool_precision, 4) if metrics.tool_precision is not None else None
            ),
            "tool_recall": (
                round(metrics.tool_recall, 4) if metrics.tool_recall is not None else None
            ),
        },
        "cases": [
            {
                "id": v.case_id,
                "category": v.category,
                "passed": v.passed,
                "status": v.status,
                "steps": v.steps,
                "failure_kind": v.failure_kind,
                "failures": v.failures,
                "tool_precision": v.tool_precision,
                "tool_recall": v.tool_recall,
                "answer": v.answer,
            }
            for v in verdicts
        ],
        "skipped": [
            {"id": c.id, "requires": list(c.requires), "reason": "能力不可用"}
            for c in skipped
        ],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    metrics = payload["metrics"]
    started = time.strftime(
        "%Y-%m-%d %H:%M:%S",
        time.localtime(payload.get("started_at") or time.time()),
    )
    precision = metrics["tool_precision"]
    recall = metrics["tool_recall"]
    lines: list[str] = [
        f"# Agent 评测报告（{payload.get('mode')}）",
        "",
        f"> run_id `{payload.get('run_id')}` · 开始于 {started}",
        f"> {COMPARISON_RULE}",
        "",
        "## 配置",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 模式 | {payload.get('mode')} |",
        f"| 模型 | {payload.get('model')} |",
        f"| workflow | {payload.get('workflow')} |",
        f"| 用例数（实际跑） | {metrics['total']} |",
        f"| 跳过（能力不可用） | {metrics['skipped']} |",
        "",
        "## 总览",
        "",
        "| 指标 | 值 | 说明 |",
        "|---|---|---|",
        f"| 通过率 | **{_pct(metrics['pass_rate'])}** | {metrics['passed']}/{metrics['total']} |",
        f"| 工具 precision | {precision if precision is not None else '-'} "
        "| 调用的工具里有多少是期望的 |",
        f"| 工具 recall | {recall if recall is not None else '-'} "
        "| 期望的工具里调到了多少 |",
        f"| 平均步数 | {metrics['avg_steps']:.2f} | assistant 轮数 |",
        f"| 平均 token | {metrics['avg_tokens']:.0f} | |",
        f"| 平均成本 | ${metrics['avg_cost']:.6f} | |",
        "",
    ]

    by_category = metrics.get("by_category") or {}
    if by_category:
        lines += ["## 分类通过率", "", "| 类别 | 通过 | 总数 | 通过率 |", "|---|---|---|---|"]
        for category, (passed, total) in sorted(by_category.items()):
            rate = passed / total if total else 0.0
            lines.append(f"| {category} | {passed} | {total} | {_pct(rate)} |")
        lines.append("")

    failure_counts = metrics.get("failure_counts") or {}
    if failure_counts:
        lines += ["## 失败归因", "", "| 归因 | 用例数 |", "|---|---|"]
        for kind, count in sorted(failure_counts.items(), key=lambda item: -item[1]):
            lines.append(f"| {kind} | {count} |")
        lines.append("")

    lines += ["## 逐用例", "", "| 用例 | 类别 | 结果 | 步数 | 归因 |", "|---|---|---|---|---|"]
    for case in payload["cases"]:
        mark = "✅" if case["passed"] else "❌"
        reason = case["failure_kind"] if not case["passed"] else ""
        lines.append(
            f"| {case['id']} | {case['category']} | {mark} | {case['steps']} | {reason} |"
        )
    lines.append("")

    failed = [c for c in payload["cases"] if not c["passed"]]
    if failed:
        lines += ["## 失败明细", ""]
        for case in failed:
            lines.append(f"### {case['id']}（{case['failure_kind']}）")
            for failure in case["failures"]:
                lines.append(f"- {failure}")
            if case["answer"]:
                lines.append(f"- 实际答案：{case['answer'][:300]}")
            lines.append("")

    if payload["skipped"]:
        lines += ["## 跳过的用例", "", "| 用例 | 依赖能力 | 原因 |", "|---|---|---|"]
        for item in payload["skipped"]:
            lines.append(
                f"| {item['id']} | {', '.join(item['requires'])} | {item['reason']} |"
            )
        lines.append("")

    lines += [
        "## 口径提醒",
        "",
        "- 通过 = 状态正确 + 事实命中 + 工具行为正确 + 步数未超限（见 `evaluator/judge.py`）。",
        "- 跳过不等于失败：能力不可用的用例单独记账。",
        f"- {COMPARISON_RULE}",
    ]
    return "\n".join(lines) + "\n"


def write_report(payload: dict[str, Any], out_dir: str | Path) -> tuple[Path, Path]:
    """**先落盘**：写 JSON 与 Markdown，返回两个路径。"""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(payload.get("started_at") or time.time()))
    json_path = directory / f"agent-{stamp}.json"
    md_path = directory / f"agent-{stamp}.md"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    md_path.write_text(render_markdown(payload), encoding="utf-8")
    return json_path, md_path
