"""MCP-Atlas 报告：JSON + Markdown 表格 + PNG 图。

先落盘 JSON，再渲染 Markdown/图：渲染失败不应该让测量结果丢失。
图表复用项目 ``app/evaluator/chart.py`` 的 CJK 字体解析与 Agg 后端，
避免在 Linux/CI（没有中文字体）上出现方框乱码。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from app.evaluator.chart import _import_pyplot, configure_fonts
from app.evaluator.mcp_atlas.metrics import aggregate_results


def _fmt(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_metrics(
    results: list[dict[str, Any]],
    *,
    out_dir: Path,
    meta: dict[str, Any],
    trials: int = 1,
    pass_threshold: float = 0.75,
) -> tuple[dict[str, Any], Path]:
    metrics = aggregate_results(results, trials=trials, pass_threshold=pass_threshold)
    payload = {
        "run_id": meta.get("run_id"),
        "started_at": meta.get("started_at"),
        "finished_at": time.time(),
        "config": meta,
        "metrics": metrics,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "metrics.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload, path


def write_markdown(payload: dict[str, Any], out_dir: Path) -> Path:
    meta = payload.get("config") or {}
    metrics = payload.get("metrics") or {}
    lines = [
        "# MCP-Atlas 评测报告",
        "",
        f"- run_id: `{payload.get('run_id')}`",
        f"- model: `{meta.get('model')}` · judge: `{meta.get('judge_model')}`",
        f"- trials: {metrics.get('trials')} · tasks: {metrics.get('n_tasks')}"
        f" · runs: {metrics.get('n_runs')} · completed: {metrics.get('n_completed')}"
        f" · scored: {metrics.get('n_scored')} · skipped: {metrics.get('n_skipped')}",
        f"- judge_error: {metrics.get('n_judge_error')}"
        f" · infra_error: {metrics.get('n_infra_error')}",
        f"- pass 阈值: coverage ≥ {metrics.get('pass_threshold')}",
        "",
        "## 总览",
        "",
        "| 指标 | 值 | 说明 |",
        "|---|---|---|",
        f"| coverage_score | {_fmt(metrics.get('coverage_score'))} | 官方口径，claim 平均覆盖 |",
        f"| pass_rate | {_fmt(metrics.get('pass_rate'))} | coverage ≥ 阈值的任务比例 |",
        f"| coverage_score (clean) | {_fmt(metrics.get('coverage_score_clean'))}"
        f" | 排除 infra_error 的对照口径（n={metrics.get('n_scored_clean')}） |",
        f"| pass_rate (clean) | {_fmt(metrics.get('pass_rate_clean'))}"
        f" | 排除 infra_error 的对照口径 |",
        f"| pass@1 | {_fmt(metrics.get('pass@1'))} | 多次 trial 时首次通过率 |",
        f"| pass^k | {_fmt(metrics.get('pass^k'))} | k 次全部通过率（可靠性） |",
        f"| FirstToolAcc | {_fmt(metrics.get('first_tool_acc'))} | 第一次工具 == Oracle 第一次 |",
        f"| SequenceF1 | {_fmt(metrics.get('sequence_f1'))} | LCS 工具序列 F1 |",
        f"| Tool P / R / F1 | {_fmt(metrics.get('tool_precision'))} /"
        f" {_fmt(metrics.get('tool_recall'))} / {_fmt(metrics.get('tool_f1'))} | 集合口径 |",
        f"| ParamHallucinationRate |"
        f" {_fmt(metrics.get('param_hallucination_rate'))} | schema 违规调用比例 |",
        f"| EnabledViolationRate |"
        f" {_fmt(metrics.get('enabled_violation_rate'))} | 越界工具调用比例 |",
        f"| Avg Tool Calls | {_fmt(metrics.get('avg_tool_calls'), 2)} | 每任务平均 |",
        f"| Avg Steps | {_fmt(metrics.get('avg_steps'), 2)} | assistant 轮数 |",
        f"| Prompt Tokens / Task |"
        f" {_fmt(metrics.get('avg_prompt_tokens'), 1)} | 被测 Agent |",
        f"| Completion Tokens / Task |"
        f" {_fmt(metrics.get('avg_completion_tokens'), 1)} | 被测 Agent |",
        f"| Judge Tokens / Task | {_fmt(metrics.get('avg_judge_prompt_tokens'), 1)} /"
        f" {_fmt(metrics.get('avg_judge_completion_tokens'), 1)} | prompt / completion |",
        f"| Cost / Task | ${_fmt(metrics.get('cost_per_task'), 6)} | trace 汇总 |",
        f"| Latency p50 / p95 | {_fmt(metrics.get('latency_p50_ms'), 0)} /"
        f" {_fmt(metrics.get('latency_p95_ms'), 0)} ms | 墙钟 |",
        "",
    ]

    lines += [
        "## 按 server",
        "",
        "| server | n | coverage | pass | FirstToolAcc |",
        "|---|---|---|---|---|",
    ]
    for server, item in (metrics.get("by_server") or {}).items():
        lines.append(
            f"| {server} | {item.get('n_runs')} | {_fmt(item.get('coverage_score'))} |"
            f" {_fmt(item.get('pass_rate'))} | {_fmt(item.get('first_tool_acc'))} |"
        )
    if not metrics.get("by_server"):
        lines.append("| - | 0 | - | - | - |")

    lines += [
        "",
        "## 按工具数分档",
        "",
        "| 分档 | n | coverage | pass | ParamHallucination |",
        "|---|---|---|---|---|",
    ]
    for bucket, item in (metrics.get("by_tool_bucket") or {}).items():
        lines.append(
            f"| {bucket} | {item.get('n_runs')} | {_fmt(item.get('coverage_score'))} |"
            f" {_fmt(item.get('pass_rate'))} |"
            f" {_fmt(item.get('param_hallucination_rate'))} |"
        )

    lines += ["", "## 失败归因", "", "| 原因 | 次数 |", "|---|---|"]
    for kind, count in sorted(
        (metrics.get("failure_counts") or {}).items(), key=lambda kv: -kv[1]
    ):
        lines.append(f"| {kind} | {count} |")
    if not metrics.get("failure_counts"):
        lines.append("| - | 0 |")

    lines += ["", "## 参数违规分类", "", "| 类型 | 次数 |", "|---|---|"]
    for kind, count in (metrics.get("param_violation_counts") or {}).items():
        lines.append(f"| {kind} | {count} |")
    if not metrics.get("param_violation_counts"):
        lines.append("| - | 0 |")

    lines += [
        "",
        "## 跳过 / 裁剪 / 上限",
        "",
        f"- skipped: {metrics.get('n_skipped')} 条"
        f"（{', '.join(map(str, (metrics.get('skipped_tasks') or [])[:20])) or '-'}）",
        f"- partial_tools（缺非 Oracle 工具）:"
        f" {len(metrics.get('partial_tool_tasks') or [])} 条",
        f"- context_truncated: {len(metrics.get('context_truncated_tasks') or [])} 条",
        f"- max_tool_calls_hit: {len(metrics.get('max_tool_calls_hit_tasks') or [])} 条",
        f"- max_steps_hit: {len(metrics.get('max_steps_hit_tasks') or [])} 条",
        "",
        "## 判分 / 基础设施错误",
        "",
        f"- judge_error: {metrics.get('n_judge_error')} 条"
        f"（{', '.join(map(str, (metrics.get('judge_error_tasks') or [])[:20])) or '-'}）",
        f"- infra_error: {metrics.get('n_infra_error')} 条"
        f"（{', '.join(map(str, (metrics.get('infra_error_tasks') or [])[:20])) or '-'}）",
        f"- environment_error: {metrics.get('n_environment_error')} 条"
        f"（{', '.join(map(str, (metrics.get('environment_error_tasks') or [])[:20])) or '-'}）",
        "",
        "judge_error 不进入 coverage/pass 分母；infra_error 仍判分，但另给 clean 口径",
        "排除它们。infra_error 是 MCP server 传输层错误，environment_error 是外部",
        "服务限流/反爬/临时不可用，都不是模型失败，单独记账。",
        "",
        "## 口径说明",
        "",
        "- `coverage_score` 是官方 claim 口径：每条 claim 0/0.5/1，取平均。",
        "- `pass_rate` 是 coverage ≥ 阈值的任务比例，不是“所有 claim 全命中”。",
        "- `ParamHallucinationRate` 只统计 schema 能确定的违规；",
        "  参数值与 Oracle 不同不算幻觉，另有 `arg_value_divergence` 诊断。",
        "- `skipped` 不计入失败，也不进入 pass 分母。",
        "",
    ]
    path = out_dir / "report.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_charts(payload: dict[str, Any], out_dir: Path) -> list[Path]:
    """生成 4 张图；渲染失败返回空列表，不影响 JSON/Markdown。"""
    try:
        plt = _import_pyplot()
        labels = configure_fonts()
    except Exception:  # noqa: BLE001 - 图是增强项
        return []

    metrics = payload.get("metrics") or {}
    chart_dir = out_dir / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    def save(fig: Any, name: str) -> None:
        path = chart_dir / name
        fig.savefig(path, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        paths.append(path)

    # 1) 总览：成功指标 vs 诊断指标
    try:
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
        success_labels = [
            labels.get("覆盖率", "Coverage"),
            labels.get("通过率", "Pass"),
            labels.get("首次工具命中", "FirstTool"),
        ]
        success_values = [
            metrics.get("coverage_score") or 0.0,
            metrics.get("pass_rate") or 0.0,
            metrics.get("first_tool_acc") or 0.0,
        ]
        axes[0].bar(success_labels, success_values, color=["#4f7cff", "#34b27b", "#f2a541"])
        axes[0].set_ylim(0, 1)
        axes[0].set_title(labels.get("端到端指标", "End-to-end"))
        for index, value in enumerate(success_values):
            axes[0].text(index, value + 0.02, f"{value:.3f}", ha="center", fontsize=9)

        diag_labels = [
            labels.get("序列F1", "SeqF1"),
            labels.get("工具F1", "ToolF1"),
            labels.get("参数幻觉", "ParamHalluc"),
        ]
        diag_values = [
            metrics.get("sequence_f1") or 0.0,
            metrics.get("tool_f1") or 0.0,
            metrics.get("param_hallucination_rate") or 0.0,
        ]
        axes[1].bar(diag_labels, diag_values, color=["#7b61ff", "#2f9e9e", "#d95f5f"])
        axes[1].set_ylim(0, 1)
        axes[1].set_title(labels.get("工具诊断", "Tool diagnostics"))
        for index, value in enumerate(diag_values):
            axes[1].text(index, value + 0.02, f"{value:.3f}", ha="center", fontsize=9)
        fig.suptitle(labels.get("MCP-Atlas 总览", "MCP-Atlas overview"))
        save(fig, "overall.png")
    except Exception:  # noqa: BLE001
        pass

    # 2) 按 server 的 pass_rate
    try:
        by_server = metrics.get("by_server") or {}
        items = [(name, item) for name, item in by_server.items() if item.get("n_runs")]
        items.sort(key=lambda kv: (kv[1].get("pass_rate") or 0.0), reverse=True)
        if items:
            names = [name for name, _ in items]
            values = [item.get("pass_rate") or 0.0 for _, item in items]
            fig, ax = plt.subplots(figsize=(8, max(3.5, 0.32 * len(names))))
            ax.barh(names[::-1], values[::-1], color="#4f7cff")
            ax.set_xlim(0, 1)
            ax.set_xlabel(labels.get("通过率", "pass_rate"))
            ax.set_title(labels.get("按 MCP server 的通过率", "Pass rate by MCP server"))
            for index, value in enumerate(values[::-1]):
                ax.text(value + 0.01, index, f"{value:.2f}", va="center", fontsize=8)
            save(fig, "by_server.png")
    except Exception:  # noqa: BLE001
        pass

    # 3) 参数违规分类
    try:
        counts = metrics.get("param_violation_counts") or {}
        if counts:
            names = list(counts)
            values = [counts[name] for name in names]
            fig, ax = plt.subplots(figsize=(7, 3.6))
            ax.bar(names, values, color="#d95f5f")
            ax.set_title(labels.get("参数违规分类", "Parameter violations"))
            ax.set_ylabel(labels.get("次数", "count"))
            for index, value in enumerate(values):
                ax.text(index, value + 0.1, str(value), ha="center", fontsize=9)
            save(fig, "param_violations.png")
    except Exception:  # noqa: BLE001
        pass

    # 4) 失败归因
    try:
        counts = metrics.get("failure_counts") or {}
        if counts:
            items = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:12]
            names = [name for name, _ in items]
            values = [value for _, value in items]
            fig, ax = plt.subplots(figsize=(8, max(3.5, 0.35 * len(names))))
            ax.barh(names[::-1], values[::-1], color="#f2a541")
            ax.set_title(labels.get("失败归因", "Failure attribution"))
            ax.set_xlabel(labels.get("次数", "count"))
            for index, value in enumerate(values[::-1]):
                ax.text(value + 0.1, index, str(value), va="center", fontsize=8)
            save(fig, "failures.png")
    except Exception:  # noqa: BLE001
        pass

    return paths


def render(
    results: list[dict[str, Any]],
    *,
    out_dir: Path,
    meta: dict[str, Any],
    trials: int,
    pass_threshold: float,
    charts: bool = True,
) -> tuple[Path, Path, list[Path]]:
    payload, metrics_path = write_metrics(
        results,
        out_dir=out_dir,
        meta=meta,
        trials=trials,
        pass_threshold=pass_threshold,
    )
    report_path = write_markdown(payload, out_dir)
    chart_paths = write_charts(payload, out_dir) if charts else []
    return metrics_path, report_path, chart_paths
