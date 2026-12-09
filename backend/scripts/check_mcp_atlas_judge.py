"""ClaimsJudge 自检：先确认判分器能工作，再花 token 跑 Agent。

为什么不能直接拿 Oracle 的 final_answer 做自检：MCP-Atlas 的 500 条里只有
7 条轨迹带非空 final_answer（免 key 子集里只有 2 条），样本太小，而且
TRAJECTORY 本身是工具调用轨迹，不是标准答案。这里用可构造的对照：

1. **gold**：把 claims 原文拼成答案，judge 应该给 coverage ≈ 1.0；
2. **empty**：空答案，应该给 0；
3. **partial**：只给第一条 claim，coverage 应接近 1/n；
4. **oracle**：有 final_answer 的任务，顺便看看分数（不作通过标准）。

用法：

    python -m scripts.check_mcp_atlas_judge --limit 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import app.core.config  # noqa: F401  副作用：加载 backend/.env
from app.evaluator.mcp_atlas.claims import ClaimsJudge
from scripts.run_mcp_atlas_eval import (
    build_judge_model,
    make_client_factory,
)


def load_taskset(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


async def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--taskset", default="data/mcp_atlas/taskset.jsonl")
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key-env", default="DEEPSEEK_API_KEY")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--out", default="../docs/evals/mcp-atlas-judge-selfcheck.json")
    args = parser.parse_args()

    taskset = Path(args.taskset)
    if not taskset.exists():
        raise SystemExit(f"taskset 不存在: {taskset}")
    rows = load_taskset(taskset)[: max(1, args.limit)]

    judge_model = build_judge_model(
        args.model,
        base_url=args.base_url,
        api_key_env=args.api_key_env,
        context_window=None,
    )
    client = make_client_factory(120.0)(judge_model)
    judge = ClaimsJudge(client, args.model, temperature=0.0)

    cases: list[dict[str, Any]] = []
    try:
        for row in rows:
            claims = [str(item) for item in row.get("claims") or []]
            if not claims:
                continue
            gold = "\n".join(claims)
            partial = claims[0]
            oracle_answer = str((row.get("oracle") or {}).get("final_answer") or "")
            for kind, answer in (
                ("gold", gold),
                ("empty", ""),
                ("partial", partial),
            ):
                coverage = await judge.judge_answer(
                    claims, answer, pass_threshold=0.75
                )
                cases.append(
                    {
                        "task_id": row.get("id"),
                        "case": kind,
                        "coverage": coverage.coverage_score,
                        "passed": coverage.passed,
                        "verdicts": [
                            {
                                "claim": item.claim,
                                "outcome": item.outcome,
                                "score": item.score,
                                "parse_error": item.parse_error,
                            }
                            for item in coverage.verdicts
                        ],
                    }
                )
            if oracle_answer.strip():
                coverage = await judge.judge_answer(
                    claims, oracle_answer, pass_threshold=0.75
                )
                cases.append(
                    {
                        "task_id": row.get("id"),
                        "case": "oracle_final_answer",
                        "coverage": coverage.coverage_score,
                        "passed": coverage.passed,
                        "answer": oracle_answer,
                        "verdicts": [
                            {
                                "claim": item.claim,
                                "outcome": item.outcome,
                                "score": item.score,
                                "parse_error": item.parse_error,
                            }
                            for item in coverage.verdicts
                        ],
                    }
                )
    finally:
        judge.flush()
        await client.close()

    gold = [item for item in cases if item["case"] == "gold"]
    empty = [item for item in cases if item["case"] == "empty"]
    partial = [item for item in cases if item["case"] == "partial"]
    print("\n===== ClaimsJudge 自检 =====")
    for item in cases:
        print(
            f"  {item['task_id'][:8]} {item['case']:<20}"
            f" coverage={item['coverage']:.3f} pass={item['passed']}"
        )
    if gold:
        print(f"gold mean={sum(i['coverage'] for i in gold) / len(gold):.3f}（期望≈1.0）")
    if empty:
        print(
            f"empty mean={sum(i['coverage'] for i in empty) / len(empty):.3f}（期望=0）"
        )
    if partial:
        print(
            "partial mean="
            f"{sum(i['coverage'] for i in partial) / len(partial):.3f}"
            "（期望≈1/claims 数）"
        )
    parse_errors = sum(
        1
        for item in cases
        for verdict in item.get("verdicts") or []
        if verdict.get("parse_error")
    )
    print(f"parse_errors={parse_errors}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps({"model": args.model, "cases": cases}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[落盘] {out}")


if __name__ == "__main__":
    asyncio.run(main())
