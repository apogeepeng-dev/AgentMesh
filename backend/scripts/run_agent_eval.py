"""一键跑 Agent 评测（对应 PROJECT_PLAN §26）。

两种模式：
    python -m scripts.run_agent_eval --offline     # 秒级，验框架；应接近 100% 通过
    python -m scripts.run_agent_eval --live        # 真实 DeepSeek，产出可写进简历的数字

流程纪律（来自 RAG 评测的教训）：
1. 先跑、再判分、**先落盘**、最后才渲染屏幕；任何一步崩了，结果都还在磁盘上。
2. 跳过的用例单独记账，不算失败。
3. 报告里带 run_id / 模型 / 配置，避免跨配置比较。
"""

from __future__ import annotations

import argparse
import asyncio
import time
import uuid
from pathlib import Path

import app.core.config  # noqa: F401  副作用：加载 backend/.env
from app.core.config import get_settings
from app.dao.factory import InMemoryDAOFactory
from app.evaluator.agent_metrics import aggregate
from app.evaluator.agent_report import build_payload, render_markdown, write_report
from app.evaluator.agent_runner import run_cases, split_by_capability
from app.evaluator.cases import EvalCase, builtin_cases
from app.evaluator.judge import judge
from app.evaluator.offline import ScriptedClient, scripted_responses
from app.operators.image_provider import ImageProvider
from app.services.agent_service import AgentService

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "docs" / "evals"


class FakeImageProvider(ImageProvider):
    """离线模式的假生图：返回一张可解码的小 PNG（不联网）。"""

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


def _selected_cases(args: argparse.Namespace) -> list[EvalCase]:
    cases = builtin_cases()
    if args.only:
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        cases = [case for case in cases if case.id in wanted]
    if args.limit:
        cases = cases[: args.limit]
    return cases


def _offline_service(cases: list[EvalCase]) -> AgentService:
    """离线：脚本化模型 + 真实运行时/工具/事件/落库。

    每个用例需要自己的脚本，所以用 `client_factory` 读取"当前用例"。
    做法：把用例挂在一个可变槽位里，工厂每次按槽位生成脚本。
    """
    slot: dict[str, EvalCase] = {"case": cases[0]}

    def factory(model):  # type: ignore[no-untyped-def]
        return ScriptedClient(scripted_responses(slot["case"]))

    service = AgentService(
        InMemoryDAOFactory(),
        client_factory=factory,
        image_provider_factory=lambda: FakeImageProvider(),
        enable_builtin_tools=True,
        workflow="off",  # 离线只验单链路，避免 planner/critic 的额外脚本
    )
    service._offline_slot = slot  # type: ignore[attr-defined]
    return service


async def _run_offline(cases: list[EvalCase]) -> tuple[list, list[EvalCase]]:
    service = _offline_service(cases)
    slot = service._offline_slot  # type: ignore[attr-defined]
    runnable, skipped = split_by_capability(cases, service.capabilities())

    runs = []
    for case in runnable:
        slot["case"] = case  # 让工厂为这条用例现生成脚本
        from app.evaluator.agent_runner import run_case

        runs.append(await run_case(case, service))
    return runs, skipped


async def _run_live(args: argparse.Namespace, cases: list[EvalCase]) -> tuple[list, list[EvalCase]]:
    knowledge = None
    capabilities_extra: set[str] = set()
    if args.with_knowledge:
        from app.rag.embedder_bge import BgeM3Embedder
        from app.rag.knowledge_base import KnowledgeBase
        from app.rag.vector_store import InMemoryVectorStore

        print("[知识库] 建索引（首次会加载 bge-m3，约 20-60s）…")
        knowledge = KnowledgeBase(
            vector_store=InMemoryVectorStore(),
            embedder=BgeM3Embedder(),
            reranker=None,
        )
        await knowledge.add_document(
            "doc-travel",
            "差旅报销制度",
            text=(
                "第一章 住宿标准\n"
                "一线城市差旅住宿费用上限为每晚 600 元，二线城市为每晚 400 元。\n\n"
                "第二章 报销时限\n发票须在出差结束后 15 个自然日内提交。"
            ),
        )
        await knowledge.add_document(
            "doc-platform",
            "内部平台说明",
            text="一、系统代号\n公司内部知识检索平台的代号是「墨衡」。",
        )
        capabilities_extra.add("knowledge")
        print(f"[知识库] {knowledge.stats().chunks} 块")

    service = AgentService(
        InMemoryDAOFactory(),
        knowledge_base=knowledge,
        enable_builtin_tools=args.builtin_tools,
        workflow=args.workflow,
    )
    capabilities = service.capabilities() | capabilities_extra
    runnable, skipped = split_by_capability(cases, capabilities)
    runs = await run_cases(runnable, service)
    return runs, skipped


def _print_summary(payload: dict, md_path: Path, json_path: Path) -> None:
    metrics = payload["metrics"]
    print("\n===== Agent 评测结果 =====")
    print(f"报告: {json_path.name} / {md_path.name}")
    print(
        f"模式: {payload.get('mode')}  模型: {payload.get('model')}"
        f"  workflow: {payload.get('workflow')}"
    )
    print(
        f"通过率: {metrics['passed']}/{metrics['total']}"
        f"（{metrics['pass_rate'] * 100:.1f}%）  跳过: {metrics['skipped']}"
    )
    if metrics["tool_precision"] is not None:
        print(
            f"工具 precision/recall: {metrics['tool_precision']:.3f} / "
            f"{metrics['tool_recall']:.3f}"
        )
    print(f"平均步数: {metrics['avg_steps']:.2f}  平均 token: {metrics['avg_tokens']:.0f}")
    print(f"平均成本: ${metrics['avg_cost']:.6f}")
    if metrics["failure_counts"]:
        print("失败归因:", ", ".join(f"{k}={v}" for k, v in metrics["failure_counts"].items()))
    print("\n逐用例:")
    for case in payload["cases"]:
        mark = "✅" if case["passed"] else "❌"
        reason = "" if case["passed"] else f"  ← {case['failure_kind']}"
        print(f"  {mark} {case['id']:<8} {case['category']:<10} steps={case['steps']}{reason}")
    if payload["skipped"]:
        print("跳过:", ", ".join(item["id"] for item in payload["skipped"]))


async def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="脚本化模型，秒级，验框架")
    mode.add_argument("--live", action="store_true", help="真实模型（消耗额度）")
    parser.add_argument("--model", default="deepseek-chat")
    parser.add_argument("--workflow", default="auto", choices=["off", "auto", "force"])
    parser.add_argument(
        "--builtin-tools", action="store_true", help="启用内置工具（current_time 等）"
    )
    parser.add_argument(
        "--with-knowledge", action="store_true", help="构建小知识库以覆盖检索类用例"
    )
    parser.add_argument("--only", default="", help="只跑指定 id（逗号分隔）")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    if not args.offline and not args.live:
        args.offline = True  # 默认离线，避免误触真实调用

    cases = _selected_cases(args)
    started = time.time()
    run_id = uuid.uuid4().hex[:12]

    if args.live:
        runs, skipped = await _run_live(args, cases)
        mode_label = "live"
    else:
        runs, skipped = await _run_offline(cases)
        mode_label = "offline"

    verdicts = [judge(run) for run in runs]
    metrics = aggregate(verdicts)
    metrics.skipped = len(skipped)

    config = {
        "run_id": run_id,
        "mode": mode_label,
        "model": args.model,
        "workflow": args.workflow if args.live else "off",
        "started_at": started,
        "builtin_tools": bool(args.builtin_tools),
        "with_knowledge": bool(getattr(args, "with_knowledge", False)),
        "settings": {
            "knowledge": get_settings().knowledge,
            "dao": get_settings().dao,
        },
    }
    payload = build_payload(
        metrics=metrics, verdicts=verdicts, skipped=skipped, config=config
    )

    # ---- 先落盘（任何渲染异常都不该让测量结果丢失）----
    json_path, md_path = write_report(payload, args.out)
    print(f"[已落盘] {json_path}")
    print(f"[已落盘] {md_path}")

    _print_summary(payload, md_path, json_path)
    # 渲染 Markdown 的字符串在落盘时已用过一次；这里只做"能否渲染"的最后确认
    _ = render_markdown(payload)


if __name__ == "__main__":
    asyncio.run(main())
