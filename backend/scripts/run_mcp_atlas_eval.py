"""MCP-Atlas 评测入口。

用法（在 backend/ 目录下）：

    # 0) 先清洗数据（只需一次）
    uv run --no-project --with pyarrow python -I -X utf8 \
      scripts/prepare_mcp_atlas.py --dataset ../MCP-Atlas.parquet

    # 1) 预检：沙箱在线 server + 工具名对齐 + 可运行任务数
    python -m scripts.check_mcp_atlas_sandbox

    # 2) 5 条 smoke
    python -m scripts.run_mcp_atlas_eval --limit 5 --mode sandbox

    # 3) 免 key 子集
    python -m scripts.run_mcp_atlas_eval --mode sandbox --trials 1 \
      --out ../docs/evals/mcp-atlas-keyless

参数说明见 --help 与 docs/superpowers/specs/2026-11-16-mcp-atlas-eval-design.md。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sys
import time
import uuid
from pathlib import Path
from typing import Any

import app.core.config  # noqa: F401  副作用：加载 backend/.env
from app.evaluator.mcp_atlas.claims import ClaimsJudge
from app.evaluator.mcp_atlas.report import render
from app.evaluator.mcp_atlas.runner import (
    PreparedTask,
    RunConfig,
    prepare_task,
    run_all,
    skipped_result,
)
from app.evaluator.mcp_atlas.sandbox import (
    MCPAtlasSandboxClient,
    tool_name_to_server,
)
from app.runtime.model.base import AgentModel
from app.runtime.model.openai import OpenAICompatibleClient
from app.runtime.model.resolver import (
    CONTEXT_WINDOWS,
    resolve_model,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = REPO_ROOT / "MCP-Atlas.parquet"
DEFAULT_TASKSET = REPO_ROOT / "backend" / "data" / "mcp_atlas" / "taskset.jsonl"
DEFAULT_OUT = REPO_ROOT / "docs" / "evals"


def load_taskset(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def build_model(
    model_id: str,
    *,
    base_url: str | None,
    api_key_env: str,
    context_window: int | None,
    patch_service: bool = False,
) -> AgentModel:
    """解析模型；自定义端点时可选地替换 AgentService 的 resolve_model。

    被测模型需要 patch（AgentService 内部会调 resolve_model）；
    judge 不需要——它只用一个独立 client，不能把被测模型覆盖掉。
    """
    if base_url:
        api_key = os.environ.get(api_key_env)
        if not api_key:
            raise SystemExit(
                f"环境变量 {api_key_env} 未设置；自定义 base_url 需要 API key"
            )
        model = AgentModel(
            id=model_id,
            provider="custom",
            base_url=base_url,
            api_key=api_key,
            context_window=context_window
            or CONTEXT_WINDOWS.get(model_id)
            or 64 * 1024,
        )
        if patch_service:
            import app.services.agent_service as service_module

            service_module.resolve_model = lambda _model_id: model
        return model

    try:
        model = resolve_model(model_id)
    except ValueError as exc:
        raise SystemExit(
            f"{exc}；自定义端点请同时给 --base-url 与 --api-key-env"
        ) from exc
    if context_window:
        model = model.model_copy(update={"context_window": context_window})
    return model


def build_judge_model(
    model_id: str,
    *,
    base_url: str | None,
    api_key_env: str,
    context_window: int | None,
) -> AgentModel:
    model = build_model(
        model_id,
        base_url=base_url,
        api_key_env=api_key_env,
        context_window=context_window,
        patch_service=False,
    )
    # 没有自定义 base_url 但显式给了 key env：覆盖已知供应商的 key。
    if not base_url and api_key_env:
        key = os.environ.get(api_key_env)
        if key:
            model = model.model_copy(update={"api_key": key})
    return model


def cap_agent_iterations(max_steps: int) -> None:
    """把 Agent 的 max_iterations 限制在评测预算内。

    不限制时默认 1000 轮；实测一条任务跑了 48 轮 / 51 次工具调用 /
    436k prompt tokens。Oracle 平均只有 5 次调用，30 轮足够覆盖合理路径，
    超过就按 ``max_steps_hit`` 记账，不让单条任务烧穿预算。
    """
    if max_steps <= 0:
        return
    import app.runtime.core.agent as agent_module

    original_init = agent_module.Agent.__init__

    def patched_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.setdefault("max_iterations", max_steps)
        original_init(self, *args, **kwargs)

    agent_module.Agent.__init__ = patched_init


def disable_image_routing() -> None:
    """评测只测 MCP 工具调用，关掉 AgentService 的图像意图分支。

    38/500 条 prompt 命中 ``is_image_goal``；不关的话这些任务会走
    IMAGE_AGENT_INSTRUCTIONS + 空 ToolManager，甚至触发真实生图，
    测到的不是工具调用能力。模块级替换只影响当前评测进程。
    """
    import app.services.agent_service as service_module

    service_module.is_image_goal = lambda _goal: False


def make_client_factory(timeout: float):
    def factory(model: AgentModel) -> OpenAICompatibleClient:
        if not model.base_url:
            raise ValueError(f"模型 {model.id} 缺少 base_url")
        return OpenAICompatibleClient(
            base_url=model.base_url, api_key=model.api_key, timeout=timeout
        )

    return factory


def oracle_servers_of(row: dict[str, Any]) -> set[str]:
    calls = (row.get("oracle") or {}).get("tool_calls") or []
    return {tool_name_to_server(str(call.get("tool"))) for call in calls}


def select_tasks(
    rows: list[dict[str, Any]],
    *,
    task_ids: set[str],
    servers: set[str],
    shuffle: bool,
    seed: int,
    limit: int,
) -> list[dict[str, Any]]:
    selected = rows
    if task_ids:
        selected = [row for row in selected if str(row.get("id")) in task_ids]
    if servers:
        # 用 Oracle 实际用到的 server 过滤；题目允许但没用到的 server 不算。
        selected = [
            row for row in selected if oracle_servers_of(row) <= servers
        ]
    if shuffle:
        selected = list(selected)
        random.Random(seed).shuffle(selected)
    if limit > 0:
        selected = selected[:limit]
    return selected


def write_skipped(results_path: Path, items: list[dict[str, Any]], resume: bool) -> None:
    if not items:
        return
    existing: set[str] = set()
    if resume and results_path.exists():
        with results_path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if payload.get("skipped"):
                    existing.add(str(payload.get("task_id")))
    results_path.parent.mkdir(parents=True, exist_ok=True)
    with results_path.open("a", encoding="utf-8") as handle:
        for item in items:
            if str(item.get("task_id")) in existing:
                continue
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def read_results(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return rows


def _num(value: Any, spec: str) -> str:
    return "-" if value is None else format(float(value), spec)


def print_summary(payload: dict[str, Any]) -> None:
    metrics = payload.get("metrics") or {}
    print("\n===== MCP-Atlas 评测结果 =====")
    print(
        f"tasks={metrics.get('n_tasks')} runs={metrics.get('n_runs')}"
        f" scored={metrics.get('n_scored')} skipped={metrics.get('n_skipped')}"
        f" trials={metrics.get('trials')}"
    )
    print(
        f"coverage={metrics.get('coverage_score')}"
        f" pass_rate={metrics.get('pass_rate')}"
        f" (threshold={metrics.get('pass_threshold')})"
    )
    print(
        f"FirstToolAcc={metrics.get('first_tool_acc')}"
        f" SequenceF1={metrics.get('sequence_f1')}"
        f" ToolF1={metrics.get('tool_f1')}"
    )
    print(
        f"ParamHallucinationRate={metrics.get('param_hallucination_rate')}"
        f" EnabledViolationRate={metrics.get('enabled_violation_rate')}"
    )
    print(
        f"avg_tokens={_num(metrics.get('avg_prompt_tokens'), '.1f')}"
        f"/{_num(metrics.get('avg_completion_tokens'), '.1f')}"
        f" p50={_num(metrics.get('latency_p50_ms'), '.0f')}ms"
        f" p95={_num(metrics.get('latency_p95_ms'), '.0f')}ms"
    )
    if metrics.get("failure_counts"):
        print("failure_counts:")
        for kind, count in sorted(
            metrics["failure_counts"].items(), key=lambda kv: -kv[1]
        ):
            print(f"  {kind}: {count}")


async def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="MCP-Atlas × AgentMesh 评测")
    parser.add_argument(
        "--dataset", default=str(DEFAULT_DATASET), help="原始 MCP-Atlas.parquet 路径"
    )
    parser.add_argument(
        "--taskset", default=str(DEFAULT_TASKSET), help="清洗后的 taskset.jsonl 路径"
    )
    parser.add_argument(
        "--mode",
        choices=["sandbox", "replay"],
        default="sandbox",
        help="sandbox=真实执行；replay 暂未实现",
    )
    parser.add_argument(
        "--sandbox-url", default="http://localhost:1984", help="agent-environment 地址"
    )
    parser.add_argument("--model", default="deepseek-chat", help="被测模型 id")
    parser.add_argument("--base-url", default=None, help="被测模型自定义 base URL")
    parser.add_argument(
        "--api-key-env",
        default="DEEPSEEK_API_KEY",
        help="被测模型 API key 所在环境变量名",
    )
    parser.add_argument(
        "--context-window", type=int, default=None, help="覆盖模型上下文窗口（token）"
    )
    parser.add_argument(
        "--judge-model", default=None, help="判分模型 id；缺省与被测模型相同"
    )
    parser.add_argument("--judge-base-url", default=None, help="判分模型自定义 base URL")
    parser.add_argument(
        "--judge-api-key-env", default=None, help="判分模型 key 的环境变量名"
    )
    parser.add_argument(
        "--limit", type=int, default=0, help="最多跑多少条可运行任务；0 = 全量"
    )
    parser.add_argument("--task-ids", default="", help="逗号分隔的任务 id")
    parser.add_argument(
        "--servers",
        default="",
        help="逗号分隔；只跑 Oracle 轨迹所需 server 全在其中的任务",
    )
    parser.add_argument(
        "--only-runnable",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="不可运行任务是否写入 skipped 记录",
    )
    parser.add_argument("--shuffle", action="store_true", help="打乱任务顺序")
    parser.add_argument("--seed", type=int, default=42, help="shuffle 随机种子")
    parser.add_argument(
        "--trials", type=int, default=1, help="每条任务重复次数；>=3 才报 pass@k"
    )
    parser.add_argument("--temperature", type=float, default=0.0, help="被测模型温度")
    parser.add_argument(
        "--max-tool-calls", type=int, default=100, help="单任务工具调用上限（官方口径）"
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=40,
        help="单任务 assistant 轮数上限；0 = 用 Agent 默认（1000，不建议）",
    )
    parser.add_argument(
        "--task-timeout", type=float, default=600.0, help="单任务墙钟超时（秒）"
    )
    parser.add_argument(
        "--tool-timeout", type=float, default=60.0, help="单次 /call-tool 超时（秒）"
    )
    parser.add_argument(
        "--model-timeout", type=float, default=120.0, help="单次模型调用超时（秒）"
    )
    parser.add_argument(
        "--judge-timeout", type=float, default=120.0, help="单次 judge 调用超时（秒）"
    )
    parser.add_argument("--concurrency", type=int, default=2, help="并发任务数")
    parser.add_argument(
        "--pass-threshold", type=float, default=0.75, help="官方 pass 阈值"
    )
    parser.add_argument("--judge-temperature", type=float, default=0.0, help="judge 温度")
    parser.add_argument(
        "--context-compaction",
        action="store_true",
        help="超预算时先做 LLM 摘要压缩（会增加 token）",
    )
    parser.add_argument(
        "--allow-image-routing",
        action="store_true",
        help="允许 AgentService 的图像意图分支（默认关闭，只测 MCP 工具调用）",
    )
    parser.add_argument("--out", default=None, help="输出目录")
    parser.add_argument("--resume", action="store_true", help="跳过 results.jsonl 已完成的 trial")
    parser.add_argument("--no-charts", action="store_true", help="只出表格，不出图")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="任何 enabled 工具缺失都直接失败（默认只要求 Oracle 工具齐全）",
    )
    parser.add_argument("--dry-run", action="store_true", help="只预检/选任务，不跑 Agent")
    args = parser.parse_args()

    if args.mode == "replay":
        raise SystemExit(
            "replay 模式尚未实现（设计上只用于基线自检）；"
            "当前请用 --mode sandbox。"
        )
    if not args.allow_image_routing:
        disable_image_routing()
    cap_agent_iterations(args.max_steps)

    taskset_path = Path(args.taskset)
    if not taskset_path.exists():
        raise SystemExit(
            f"taskset 不存在: {taskset_path}\n"
            "先跑：uv run --no-project --with pyarrow python -I -X utf8 "
            "backend/scripts/prepare_mcp_atlas.py --dataset MCP-Atlas.parquet"
        )

    out_dir = (
        Path(args.out)
        if args.out
        else DEFAULT_OUT / f"mcp-atlas-{time.strftime('%Y%m%d-%H%M%S')}"
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / "results.jsonl"
    run_id = uuid.uuid4().hex[:12]
    started_at = time.time()

    model = build_model(
        args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        context_window=args.context_window,
        patch_service=True,
    )
    judge_model_id = args.judge_model or args.model
    judge_api_key_env = args.judge_api_key_env or args.api_key_env
    judge_model = build_judge_model(
        judge_model_id,
        base_url=args.judge_base_url,
        api_key_env=judge_api_key_env,
        context_window=args.context_window,
    )

    sandbox = MCPAtlasSandboxClient(
        args.sandbox_url, request_timeout=args.tool_timeout
    )
    try:
        enabled_servers = await sandbox.enabled_servers()
        sandbox_tools_raw = await sandbox.list_tools()
    except Exception as exc:  # noqa: BLE001
        await sandbox.close()
        raise SystemExit(
            f"沙箱不可用（{args.sandbox_url}）：{exc}\n"
            "先启动 mcp-atlas-env 容器（见 docs/evals 或设计文档）。"
        ) from exc
    sandbox_tools = {str(item["name"]): item for item in sandbox_tools_raw}
    print(
        f"[预检] server={len(enabled_servers)} tools={len(sandbox_tools)}"
        f" · taskset={taskset_path}"
    )

    rows = load_taskset(taskset_path)
    selected = select_tasks(
        rows,
        task_ids={item.strip() for item in args.task_ids.split(",") if item.strip()},
        servers={item.strip() for item in args.servers.split(",") if item.strip()},
        shuffle=args.shuffle,
        seed=args.seed,
        limit=0,
    )

    prepared: list[PreparedTask] = []
    skipped: list[dict[str, Any]] = []
    run_config = RunConfig(
        model=args.model,
        judge_model=judge_model_id,
        trials=max(1, args.trials),
        pass_threshold=args.pass_threshold,
        max_tool_calls=args.max_tool_calls,
        max_steps=args.max_steps,
        task_timeout=args.task_timeout,
        concurrency=max(1, args.concurrency),
        temperature=args.temperature,
        context_compaction=args.context_compaction,
        strict=args.strict,
    )

    for row in selected:
        # --limit 限制的是“可运行任务数”：跳过的不占名额，否则前几条
        # 恰好缺 server 时 smoke 会变成 1 条甚至 0 条。
        if args.limit > 0 and len(prepared) >= args.limit:
            break
        item = prepare_task(row, sandbox_tools, sandbox)

        # 官方口径：只看 Oracle 轨迹需要的 server 是否在线。
        # 题目 ENABLED_TOOLS 里缺的非 Oracle 工具不阻塞任务，但会记录。
        missing_servers = [
            name for name in item.oracle_servers if name not in enabled_servers
        ]
        reason = ""
        if missing_servers:
            reason = f"missing_oracle_servers: {', '.join(missing_servers)}"
        elif item.critical_missing_tools:
            reason = (
                "missing_oracle_tools: "
                + ", ".join(item.critical_missing_tools[:8])
            )
        elif args.strict and item.missing_tools:
            reason = f"[strict] missing_enabled_tools: {', '.join(item.missing_tools[:8])}"

        if reason:
            if args.strict:
                await sandbox.close()
                raise SystemExit(f"[strict] 任务 {item.task_id} 不可运行：{reason}")
            if args.only_runnable:
                skipped.append(skipped_result(item, reason=reason, config=run_config))
            continue
        prepared.append(item)

    print(
        f"[选择] 选中 {len(selected)} · 可运行 {len(prepared)}"
        f" · 跳过 {len(skipped)}"
    )
    if args.dry_run:
        for prepared_item in prepared[:20]:
            print(
                f"  [可运行] {prepared_item.task_id}"
                f" servers={prepared_item.oracle_servers}"
                f" tools={len(prepared_item.tools)}"
                f" missing_enabled={len(prepared_item.missing_tools)}"
            )
        for item in skipped[:20]:
            print(f"  [跳过] {item['task_id']} {item['skip_reason']}")
        await sandbox.close()
        return

    # 跳过记录也要落盘，但不要重复写。
    write_skipped(results_path, skipped, args.resume)

    judge_client = make_client_factory(args.judge_timeout)(judge_model)
    judge = ClaimsJudge(
        judge_client,
        judge_model_id,
        temperature=args.judge_temperature,
        cache_path=out_dir / "judge_cache.json",
    )
    try:
        await run_all(
            prepared,
            config=run_config,
            judge=judge,
            results_path=results_path,
            resume=args.resume,
            trial_client_factory=make_client_factory(args.model_timeout),
        )
    finally:
        judge.flush()
        if hasattr(judge_client, "close"):
            await judge_client.close()
        await sandbox.close()

    results = read_results(results_path)
    meta = {
        "run_id": run_id,
        "started_at": started_at,
        "model": args.model,
        "judge_model": judge_model_id,
        "mode": args.mode,
        "sandbox_url": args.sandbox_url,
        "taskset": str(taskset_path),
        "limit": args.limit,
        "task_ids": args.task_ids,
        "servers": args.servers,
        "trials": run_config.trials,
        "pass_threshold": args.pass_threshold,
        "temperature": args.temperature,
        "max_tool_calls": args.max_tool_calls,
        "max_steps": args.max_steps,
        "task_timeout": args.task_timeout,
        "tool_timeout": args.tool_timeout,
        "model_timeout": args.model_timeout,
        "judge_timeout": args.judge_timeout,
        "concurrency": args.concurrency,
        "image_routing": args.allow_image_routing,
        "enabled_servers": enabled_servers,
        "resolved_model": model.model_dump(exclude={"api_key"}),
    }
    metrics_path, report_path, chart_paths = render(
        results,
        out_dir=out_dir,
        meta=meta,
        trials=run_config.trials,
        pass_threshold=args.pass_threshold,
        charts=not args.no_charts,
    )
    payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    print(f"[落盘] {results_path}")
    print(f"[落盘] {metrics_path}")
    print(f"[落盘] {report_path}")
    for chart in chart_paths:
        print(f"[图表] {chart}")
    print_summary(payload)


if __name__ == "__main__":
    asyncio.run(main())
