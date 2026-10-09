"""评测入口（对应 ITERATIONS 主题 5）。

用法（在 ``backend/`` 目录下）::

    # 真实语料评测（需要 data/raw/docs 与 data/evalset）
    python -m scripts.run_eval

    # 真实语料套件：需要 data/raw/docs 下的源文档与自动生成的标注集
    python -m scripts.run_eval \
        --docs-dir data/raw/docs --evalset data/evalset/lims.jsonl --k 5

两个套件分工：
    语料与标注一律来自磁盘：不存在内置数据集，也就不存在"不小心跑在合成数据上"的可能。

关于 Embedding：默认 ``HashingEmbedder`` 是**字符哈希占位实现，不具备语义能力**，
它的作用是给出可复现的"现状基线"。报告中会显式标注 embedder 名称，
避免把基线数字误当成最终效果。
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime
from pathlib import Path

from app.evaluator.chart import save_overall_chart
from app.evaluator.console_report import render_overall
from app.evaluator.corpus_loader import build_corpus
from app.evaluator.evalset import load_jsonl, provenance_summary, to_retrieval_cases
from app.evaluator.retrieval_runner import format_retrieval_report, run_retrieval_eval
from app.rag.embedder import Embedder
from app.rag.retriever import Retriever
from app.rag.vector_store import InMemoryVectorStore

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT_DIR = REPO_ROOT.parent / "docs" / "evals"
DEFAULT_DOCS_DIR = REPO_ROOT / "data" / "raw" / "docs"
DEFAULT_EVALSET = REPO_ROOT / "data" / "evalset" / "lims.jsonl"


def resolve_input(path_str: str, *, kind: str) -> Path:
    """把相对路径按仓库根解析，并在缺失时给出可执行的补救提示。

    不给提示的话，用户看到的是一串 ``FileNotFoundError`` 栈——看不出该补什么。
    """
    path = Path(path_str)
    if not path.is_absolute():
        path = REPO_ROOT / path
    if kind == "docs" and not path.is_dir():
        raise SystemExit(
            f"语料目录不存在：{path}\n"
            "  → 把 PDF / txt / md 放进去（该目录在 .gitignore 内，需自备）"
        )
    if kind == "evalset" and not path.is_file():
        raise SystemExit(
            f"标注集不存在：{path}\n"
            "  → 先生成：python -m scripts.build_evalset --include <文档名子串> "
            "--per-doc 20 --out data/evalset/<名字>.jsonl"
        )
    return path


class HashingEmbedder(Embedder):
    """字符频率哈希向量（确定性、无语义）——仅作为基线占位。"""

    dim = 128

    async def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for ch in text.lower():
            vec[ord(ch) % self.dim] += 1.0
        return vec


def build_embedder(name: str) -> tuple[Embedder, str]:
    """按名称构造 embedding，返回 (实例, 报告里显示的名称)。"""
    if name == "bge-m3":
        from app.rag.embedder_bge import BgeM3Embedder

        embedder = BgeM3Embedder()
        return embedder, f"bge-m3（本地，1024 维，max_length={embedder.max_length}）"
    hashing = HashingEmbedder()
    return hashing, f"hashing-{hashing.dim}d（占位基线，无语义）"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="AgentMesh 评测入口")
    parser.add_argument("--suite", default="retrieval", choices=["retrieval"], help="评测套件")
    parser.add_argument("--docs-dir", default=str(DEFAULT_DOCS_DIR), help="语料源文档目录")
    parser.add_argument("--evalset", default=str(DEFAULT_EVALSET), help="标注集 JSONL")
    parser.add_argument(
        "--vector-store",
        default="memory",
        choices=["memory", "qdrant"],
        help="向量库：memory=内存全量余弦（基线），qdrant=真实向量库（本地或服务端）",
    )
    parser.add_argument("--qdrant-url", default=None, help="Qdrant 服务端地址（留空则用本地模式）")
    parser.add_argument("--qdrant-path", default=None, help="Qdrant 本地持久化目录")
    parser.add_argument(
        "--qdrant-reuse",
        action="store_true",
        help="复用已有集合（默认每次评测先删集合，避免旧数据污染指标）",
    )
    parser.add_argument(
        "--embedder",
        default="hashing",
        choices=["hashing", "bge-m3"],
        help="embedding：hashing=字符哈希占位基线，bge-m3=本地语义模型",
    )
    parser.add_argument(
        "--chunking",
        default="fixed",
        choices=["fixed", "structure"],
        help="切块策略：fixed=定长字符窗口（基线），structure=结构感知",
    )
    parser.add_argument("--max-tokens", type=int, default=400, help="结构切块的 token 上限")
    parser.add_argument("--k", type=int, default=5, help="主口径召回深度 k")
    parser.add_argument("--chunk-size", type=int, default=500, help="分块大小")
    parser.add_argument("--overlap", type=int, default=50, help="分块重叠")
    parser.add_argument("--min-text-page-ratio", type=float, default=0.6, help="语料准入门槛")
    parser.add_argument("--min-avg-chars", type=int, default=200, help="语料准入门槛")
    parser.add_argument(
        "--chart",
        nargs="?",
        const="",
        default=None,
        help="输出结果图 PNG（可给路径；不给路径则写到 docs/evals/charts/）。缺省即输出。",
    )
    parser.add_argument("--no-chart", action="store_true", help="不输出图片")
    parser.add_argument("--table", action="store_true", help="额外在终端打印总览表与条形图")
    parser.add_argument(
        "--report",
        nargs="?",
        const="",
        default=None,
        help="额外写出完整 Markdown 报告（分类指标 / k 扫描 / 逐查询明细）",
    )
    parser.add_argument(
        "--out", default=None, help="（兼容旧用法）等同于 --report <路径>"
    )
    return parser.parse_args(argv)


def _corpus_reports_to_dicts(reports: list) -> list[dict]:
    return [
        {
            "source": r.source,
            "page_count": r.page_count,
            "text_pages": r.text_pages,
            "text_page_ratio": r.text_page_ratio,
            "chars": r.chars,
            "avg_chars_per_text_page": r.avg_chars_per_text_page,
            "removed_char_ratio": r.removed_char_ratio,
            "degraded": r.degraded,
            "degraded_reason": r.degraded_reason,
            "included": r.included,
            "reason": r.reason,
        }
        for r in reports
    ]


def build_vector_store(name: str, *, url: str | None, path: str | None, reuse: bool) -> object:
    """按名称构造向量库；Qdrant 默认先清空集合并使用**精确检索**。

    评测必须用精确检索：Qdrant 默认是 ANN 近似，实测同一配置两次跑出
    Recall@5 0.7917 与 0.7083，指标不可复现。生产环境再用近似换速度。
    """
    if name == "qdrant":
        from app.rag.vector_store_qdrant import QdrantVectorStore

        store = QdrantVectorStore(url=url, path=path, exact=True)
        if not reuse:
            store.recreate()
        return store
    return InMemoryVectorStore()


async def _run(args: argparse.Namespace) -> Path | None:
    embedder, embedder_label = build_embedder(args.embedder)
    store = build_vector_store(
        args.vector_store, url=args.qdrant_url, path=args.qdrant_path, reuse=args.qdrant_reuse
    )
    retriever = Retriever(store, embedder)  # type: ignore[arg-type]
    try:
        return await _run_with(args, retriever, embedder_label)
    finally:
        # Qdrant 本地模式会锁定存储目录：不关掉，下一次评测就打不开同一路径
        close = getattr(store, "close", None)
        if callable(close):
            close()


async def _run_with(
    args: argparse.Namespace, retriever: Retriever, embedder_label: str
) -> Path | None:

    built = build_corpus(
        resolve_input(args.docs_dir, kind="docs"),
        min_text_page_ratio=args.min_text_page_ratio,
        min_avg_chars=args.min_avg_chars,
    )
    if not built.docs:
        raise SystemExit(f"没有可用文档：{args.docs_dir}")
    evalset_path = resolve_input(args.evalset, kind="evalset")
    items = load_jsonl(evalset_path)
    print(f"语料：{len(built.docs)} 篇 / {sum(len(d.text) for d in built.docs)} 字"
          f"（来源 {Path(args.docs_dir).name}）")
    print(f"标注：{len(items)} 条（来源 {evalset_path.name}）")
    result = await run_retrieval_eval(
        retriever,
        cases=to_retrieval_cases(items),
        docs=built.docs,
        k=args.k,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
        chunking=args.chunking,
        max_tokens=args.max_tokens,
        embedder_name=embedder_label,
        extra_config={
            "corpus_name": f"real:{Path(args.docs_dir).name}",
            "vector_store": args.vector_store,
            "corpus_reports": _corpus_reports_to_dicts(built.reports),
            "evalset_provenance": {
                **provenance_summary(items),
                "note": f"来源文件 {Path(args.evalset).name}",
            },
        },
    )

    # 主产物是**图**；表格与 Markdown 都是可选的补充
    if args.table:
        print(render_overall(result, title="检索评测结果（真实语料）"))

    m = result.metrics
    print(
        f"[real] 用例 {m.total_queries}  chunk {result.config['corpus_chunks']}  "
        f"Recall@1={result.metrics_by_k[1].recall_at_k:.4f}  "
        f"Recall@{m.k}={m.recall_at_k:.4f}  MRR={m.mrr:.4f}  "
        f"nDCG@{m.k}={m.ndcg_at_k:.4f}  HitRate@{m.k}={m.hit_rate:.4f}  "
        f"随机基线@{m.k}={result.config['chance_recall'][m.k]:.4f}  "
        f"未完全命中 {len(result.failed_cases())}/{m.total_queries}"
    )

    now = datetime.now(UTC)
    chart_target: str | None = None
    if not args.no_chart:
        chart_target = args.chart if args.chart else ""

    if chart_target is not None:
        if chart_target:
            chart_path = Path(chart_target)
        else:
            stamp = f"{now:%Y%m%d-%H%M%S}"
            chart_path = DEFAULT_OUT_DIR / "charts" / f"retrieval-real-{stamp}.png"
        if not chart_path.is_absolute():
            chart_path = REPO_ROOT / chart_path
        save_overall_chart(
            result, chart_path, title="真实语料检索评测"
        )
        print(f"结果图：{chart_path}")

    report_target = args.report if args.report is not None else args.out
    if report_target is None:
        return None

    if report_target:
        out = Path(report_target)
    else:
        stamp = f"{now:%Y%m%d-%H%M%S}"
        out = DEFAULT_OUT_DIR / f"retrieval-real-{stamp}.md"
    if not out.is_absolute():
        out = REPO_ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        format_retrieval_report(
            result,
            generated_at=now.strftime("%Y-%m-%d %H:%M UTC"),
            title="检索评测报告（真实语料）",
        ),
        encoding="utf-8",
    )
    print(f"完整报告：{out}")
    return out


async def main(argv: list[str] | None = None) -> None:
    await _run(_parse_args(argv))


if __name__ == "__main__":
    asyncio.run(main())
