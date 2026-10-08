"""评测入口（对应 ITERATIONS 主题 5）。

用法（在 ``backend/`` 目录下）::

    python -m scripts.run_eval                      # 检索套件，默认 k=5，写入 docs/evals/
    python -m scripts.run_eval --k 10 --out docs/EVAL.md
    python -m scripts.run_eval --chunk-size 300 --overlap 60

当前只实现 ``retrieval`` 套件：它不依赖真实模型，可反复跑、成本为零，
适合作为"改前 / 改后"的对照基准。端到端 Agent 套件需要真实模型与预算控制，
尚未实现（见 docs/ITERATIONS.md 的"待办 / 残留风险"）。

关于默认 Embedding：
    默认使用 ``HashingEmbedder``——**字符哈希占位实现，不具备语义能力**，
    它的作用是给出一个可复现的"现状基线"，用于和后续真实 embedding + 重排序
    做对照。报告中会显式标注 embedder 名称，避免把基线数字误当成最终效果。
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

from app.evaluator.retrieval_runner import format_retrieval_report, run_retrieval_eval
from app.rag.embedder import Embedder
from app.rag.retriever import Retriever
from app.rag.vector_store import InMemoryVectorStore

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "evals"


class HashingEmbedder(Embedder):
    """字符频率哈希向量（确定性、无语义）——仅作为基线占位。"""

    dim = 128

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for ch in text.lower():
            vec[ord(ch) % self.dim] += 1.0
        return vec


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AgentMesh 评测入口")
    parser.add_argument(
        "--suite",
        default="retrieval",
        choices=["retrieval"],
        help="评测套件（当前仅检索）",
    )
    parser.add_argument("--k", type=int, default=5, help="召回深度 k")
    parser.add_argument("--chunk-size", type=int, default=500, help="分块大小")
    parser.add_argument("--overlap", type=int, default=50, help="分块重叠")
    parser.add_argument(
        "--out",
        default=None,
        help="报告输出路径；缺省写入 docs/evals/retrieval-<时间戳>.md",
    )
    return parser.parse_args(argv)


async def _run_retrieval(args: argparse.Namespace) -> tuple[str, Path]:
    embedder = HashingEmbedder()
    retriever = Retriever(InMemoryVectorStore(), embedder)

    result = await run_retrieval_eval(
        retriever,
        k=args.k,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
        embedder_name=f"hashing-{embedder.dim}d（占位基线，无语义）",
    )

    now = datetime.now(UTC)
    report = format_retrieval_report(result, generated_at=now.strftime("%Y-%m-%d %H:%M UTC"))

    out = Path(args.out) if args.out else DEFAULT_OUT_DIR / f"retrieval-{now:%Y%m%d-%H%M%S}.md"
    if not out.is_absolute():
        out = REPO_ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")

    m = result.metrics
    print(f"[评测] 套件=retrieval  k={m.k}  用例={m.total_queries}")
    print(
        f"[评测] Recall@{m.k}={m.recall_at_k:.4f}  MRR={m.mrr:.4f}  "
        f"nDCG@{m.k}={m.ndcg_at_k:.4f}  HitRate@{m.k}={m.hit_rate:.4f}"
    )
    failed = result.failed_cases()
    print(f"[评测] 未完全命中 {len(failed)}/{m.total_queries} 条（详见报告 badcase 段）")
    return report, out


async def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)
    _report, out = await _run_retrieval(args)
    print(f"[评测] 报告已写入：{out}")


if __name__ == "__main__":
    asyncio.run(main())
