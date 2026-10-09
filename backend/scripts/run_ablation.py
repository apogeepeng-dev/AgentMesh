"""消融实验：基线 / +重排 / +混合检索 / +两者都加。

用法（在 ``backend/`` 下）::

    python -m scripts.run_ablation --evalset data/evalset/nio-esg.jsonl \
        --embedder bge-m3 --chunk-size 500 --overlap 50 --k 5 --candidate-k 20

产物（默认写到 ``docs/evals/``）：
    - **性能图**（PNG）：四条臂的指标分组条形图
    - **消融表**（Markdown + 终端）：绝对指标 + 相对基线的增量 + 交互效应

实验设计要点（决定结论是否可信）：
    1. **同一份 chunk、同一份向量**：语料只切一次、只编码一次，四条臂共用。
       否则"效果差异"里会混入切块/编码差异。为此测量走
       :func:`app.evaluator.retrieval_runner.evaluate_indexed`（只测量、不索引）。
    2. **只改一个变量**：`+重排` 只加 reranker；`+混合` 只加 BM25。
    3. **重排既改排序也可能改召回**：召回池（``--candidate-k``，默认 20）大于 k 时，
       重排是"从 20 条里重新挑 5 条"，因此 Recall@k 也会上升。
       （最初我写成"重排只改顺序、Recall@k 不该变"——那是**召回池 == k** 才成立的特殊情况，
       被本轮数据推翻后已改正。）
    4. **同时报交互效应**：`两者都加` 与"两个单项增益之和"的差，
       用于判断两个模块是否互补（正交互）还是互相抵消。
"""

from __future__ import annotations

import argparse
import asyncio
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.evaluator.corpus_loader import build_corpus
from app.evaluator.evalset import load_jsonl, provenance_summary, to_retrieval_cases
from app.evaluator.retrieval_cases import validate_dataset
from app.evaluator.retrieval_runner import evaluate_indexed
from app.rag.hybrid import HybridRetriever
from app.rag.reranker import BgeReranker
from app.rag.retriever import Retriever
from app.rag.sparse import BM25Index
from app.rag.splitter import split_text
from app.rag.vector_store import Chunk, InMemoryVectorStore
from scripts.run_eval import (
    DEFAULT_DOCS_DIR,
    DEFAULT_EVALSET,
    REPO_ROOT,
    build_embedder,
)

OUT_DIR = REPO_ROOT.parent / "docs" / "evals"


@dataclass(frozen=True)
class Arm:
    """一条实验臂。"""

    key: str
    title: str
    sparse: bool
    rerank: bool


ARMS: tuple[Arm, ...] = (
    Arm("baseline", "基线（仅稠密）", sparse=False, rerank=False),
    Arm("rerank", "+ cross-encoder 重排", sparse=False, rerank=True),
    Arm("hybrid", "+ 混合检索（BM25+稠密）", sparse=True, rerank=False),
    Arm("hybrid_rerank", "+ 混合 + 重排", sparse=True, rerank=True),
)

METRICS: tuple[tuple[str, str], ...] = (
    ("Recall@1", "recall1"),
    ("Recall@3", "recall3"),
    ("Recall@5", "recall5"),
    ("MRR", "mrr"),
    ("nDCG", "ndcg"),
    ("HitRate", "hit"),
)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RAG 消融实验")
    parser.add_argument("--docs-dir", default=str(DEFAULT_DOCS_DIR))
    parser.add_argument("--evalset", default=str(DEFAULT_EVALSET))
    parser.add_argument("--embedder", default="bge-m3", choices=["hashing", "bge-m3"])
    parser.add_argument("--chunk-size", type=int, default=500)
    parser.add_argument("--overlap", type=int, default=50)
    parser.add_argument("--k", type=int, default=5, help="最终返回条数")
    parser.add_argument(
        "--candidate-k",
        type=int,
        default=20,
        help="召回池大小（重排/融合在此池内工作）。调大更准但 cross-encoder 成本线性上升",
    )
    parser.add_argument("--reranker", default="BAAI/bge-reranker-v2-m3")
    parser.add_argument("--only", action="append", default=None, help="只跑指定臂（可重复）")
    parser.add_argument("--out-prefix", default=None, help="产物前缀，默认带时间戳")
    parser.add_argument(
        "--merge",
        action="append",
        default=None,
        help="合并先前结果的 JSON（可重复）——断网/中断后不必重跑已完成的臂",
    )
    parser.add_argument(
        "--rerender",
        action="append",
        default=None,
        help="只根据已有结果 JSON 重新出图出表，不做任何测量",
    )
    return parser.parse_args(argv)


def _write_rows(rows: list[dict[str, Any]], path: Path) -> None:
    """把测量结果落盘。

    **必须在出图之前写**：出图代码出过一次 KeyError，结果 3 分钟的测量数据全丢，
    只能重跑。测量产物先落盘，渲染再怎么错也不会丢数据。
    """
    import json

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _load_rows(paths: list[str] | None) -> list[dict[str, Any]]:
    import json

    loaded: list[dict[str, Any]] = []
    for raw in paths or []:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = REPO_ROOT.parent / candidate
        if not candidate.is_file():
            candidate = OUT_DIR / raw
        if not candidate.is_file():
            raise SystemExit(f"结果文件不存在：{raw}")
        loaded.extend(json.loads(candidate.read_text(encoding="utf-8")))
    return loaded


def _merge_rows(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按实验臂 key 合并，后面的组覆盖前面的；顺序按 ARMS 定义。"""
    merged: dict[str, dict[str, Any]] = {}
    for group in groups:
        for row in group:
            merged[str(row["key"])] = row
    order = {arm.key: index for index, arm in enumerate(ARMS)}
    return sorted(merged.values(), key=lambda row: order.get(str(row["key"]), 99))


def _select_arms(only: list[str] | None) -> list[Arm]:
    if not only:
        return list(ARMS)
    wanted = set(only)
    unknown = wanted - {arm.key for arm in ARMS}
    if unknown:
        raise SystemExit(f"未知实验臂 {sorted(unknown)}；可选 {[a.key for a in ARMS]}")
    return [arm for arm in ARMS if arm.key in wanted]


def _row_from_result(arm: Arm, result: Any, elapsed: float) -> dict[str, Any]:
    metrics = result.metrics
    by_k = result.metrics_by_k

    def recall_at(depth: int) -> float:
        item = by_k.get(depth)
        return float(item.recall_at_k) if item is not None else 0.0

    return {
        "key": arm.key,
        "title": arm.title,
        "recall1": recall_at(1),
        "recall3": recall_at(3),
        "recall5": float(metrics.recall_at_k),
        "mrr": float(metrics.mrr),
        "ndcg": float(metrics.ndcg_at_k),
        "hit": float(metrics.hit_rate),
        "chance5": float(result.config["chance_recall"][metrics.k]),
        "failed": len(result.failed_cases()),
        "seconds": elapsed,
        "chunks": result.config["corpus_chunks"],
    }


def render_ablation_table(rows: list[dict[str, Any]], *, k: int, candidate_k: int) -> str:
    """渲染消融对比表：绝对值 + 相对基线增量 + 交互效应。"""
    if not rows:
        return "（没有结果）"

    base = next((r for r in rows if r["key"] == "baseline"), rows[0])

    lines = [
        f"# 消融实验对比表（k={k}，召回池 {candidate_k}）",
        "",
        "| 实验臂 | " + " | ".join(name for name, _ in METRICS) + " | 未完全命中 | 耗时 |",
        "|---" * (len(METRICS) + 3) + "|",
    ]
    for row in rows:
        cells = [f"{row[key]:.4f}" for _, key in METRICS]
        tail = f" | {row['failed']} | {row['seconds']:.0f}s |"
        lines.append(f"| {row['title']} | " + " | ".join(cells) + tail)

    lines += [
        "",
        f"## 相对基线的增量（百分点，基数 Recall@1={base['recall1']:.4f}）",
        "",
        "| 实验臂 | " + " | ".join(name for name, _ in METRICS) + " |",
        "|---" * (len(METRICS) + 1) + "|",
    ]
    for row in rows:
        if row["key"] == base["key"]:
            continue
        deltas = [
            f"{(row[key] - base[key]) * 100:+.2f}" for _, key in METRICS
        ]
        lines.append(f"| {row['title']} | " + " | ".join(deltas) + " |")

    single = {r["key"]: r for r in rows}
    if {"rerank", "hybrid", "hybrid_rerank"} <= set(single):
        lines += [
            "",
            "## 交互效应（判断两个模块是互补还是抵消）",
            "",
            "| 指标 | 重排单独增益 | 混合单独增益 | 两者之和（可加性预期） "
            "| 实际两者都加 | 交互差 |",
            "|---|---|---|---|---|---|",
        ]
        for name, key in METRICS:
            rerank_gain = (single["rerank"][key] - base[key]) * 100
            hybrid_gain = (single["hybrid"][key] - base[key]) * 100
            both_actual = (single["hybrid_rerank"][key] - base[key]) * 100
            interaction = both_actual - (rerank_gain + hybrid_gain)
            lines.append(
                f"| {name} | {rerank_gain:+.2f} | {hybrid_gain:+.2f} | "
                f"{rerank_gain + hybrid_gain:+.2f} | {both_actual:+.2f} | "
                f"{interaction:+.2f} |"
            )
        lines += [
            "",
            "> 交互差为正 = 两个模块**互补**（合起来比各自增益之和还好）；",
            "> 为负 = 存在**重叠**（二者救的是同一批失败用例，收益互相蚕食）。",
            "> 这正是消融实验要回答的问题：单看各自增益会高估组合收益。",
        ]

    lines += [
        "",
        "## 怎么读这张表",
        "",
        f"- **重排改的是「从候选池里挑哪 {k} 条」**：本实验召回池 "
        f"{candidate_k} > k={k}，所以 `+重排` 行的 Recall@{k} **也会上升**——"
        f"它能把原本排在第 {k + 1}~{candidate_k} 位的正确 chunk 提进前 {k}。",
        f"- 只有当**召回池 == k**时，重排才是「只改顺序、不动 Recall@{k}」。"
        "所以看到 Recall@k 上升不代表实验有问题，而说明重排在同时改善召回与排序。",
        "- **混合改候选集**：`+混合` 行才会动 Recall@k，因为它把 BM25 能找到、"
        "稠密向量找不到的 chunk 拉进了候选。",
        "- **未完全命中**列下降多少，比均值更能说明问题（均值会被已命中的多数用例稀释）。",
        "",
    ]
    return "\n".join(lines)


async def _run_arms(args: argparse.Namespace) -> None:
    arms = _select_arms(args.only)

    print("=" * 76)
    print(f"消融实验：{', '.join(a.key for a in arms)}")
    print(f"配置：k={args.k} 召回池={args.candidate_k} 切块={args.chunk_size}/{args.overlap} "
          f"embedder={args.embedder}")
    print("=" * 76)

    # ---- 语料 / 标注 / 切块 / 编码：全部只做一次，四条臂共用 ----
    built = build_corpus(args.docs_dir)
    if not built.docs:
        raise SystemExit(f"没有可用文档：{args.docs_dir}")
    items = load_jsonl(args.evalset)
    cases = to_retrieval_cases(items)
    problems = validate_dataset(built.docs, cases)
    if problems:
        raise SystemExit("数据集不自洽：" + "；".join(problems))

    chunks: list[Chunk] = []
    for doc in built.docs:
        for index, text in enumerate(split_text(doc.text, args.chunk_size, args.overlap)):
            chunks.append(Chunk(id=f"{doc.id}-{index}", text=text, document_id=doc.id))
    print(f"[共用] 语料 {len(built.docs)} 篇 → chunk {len(chunks)} 个；"
          f"标注 {len(cases)} 条（{provenance_summary(items)['unreviewed']} 条未人工审核）")

    embedder, embedder_label = build_embedder(args.embedder)
    started = time.time()
    print(f"[共用] 开始编码 {len(chunks)} 个 chunk（只做一次）…", flush=True)
    vectors = await embedder.embed_batch([chunk.text for chunk in chunks])
    print(f"[共用] 编码完成，耗时 {(time.time() - started) / 60:.1f} 分钟")

    rows: list[dict[str, Any]] = []
    for arm in arms:
        print(f"\n[{arm.key}] {arm.title}")
        store = InMemoryVectorStore()
        await store.add_many(list(zip(chunks, vectors, strict=True)))

        dense = Retriever(store, embedder)
        sparse = BM25Index() if arm.sparse else None
        reranker = BgeReranker(args.reranker) if arm.rerank else None
        retriever = (
            HybridRetriever(
                dense,
                sparse=sparse,
                reranker=reranker,
                candidate_k=args.candidate_k,
            )
            if (arm.sparse or arm.rerank)
            else dense
        )
        if sparse is not None:
            sparse.add_chunks(chunks)

        arm_started = time.time()
        result = await evaluate_indexed(
            retriever,
            cases,
            corpus_docs=len(built.docs),
            chunk_count=len(chunks),
            k=args.k,
            chunking="fixed",
            chunk_size=args.chunk_size,
            overlap=args.overlap,
            embedder_name=embedder_label,
            extra_config={
                "ablation_arm": arm.key,
                "sparse": "bm25(char-bigram)" if arm.sparse else "none",
                "rerank": args.reranker if arm.rerank else "none",
                "candidate_k": args.candidate_k,
                "vector_store": "memory",
            },
        )
        elapsed = time.time() - arm_started
        row = _row_from_result(arm, result, elapsed)
        rows.append(row)
        print(
            f"        R@1={row['recall1']:.4f} R@3={row['recall3']:.4f} "
            f"R@5={row['recall5']:.4f} MRR={row['mrr']:.4f} "
            f"nDCG={row['ndcg']:.4f} 未命中={row['failed']} ({elapsed:.0f}s)"
        )

    # 合并先前结果（断网/中断后补齐剩余臂时用），本次测量结果优先级更高
    if args.merge:
        rows = _merge_rows(_load_rows(args.merge), rows)

    # ---- 产物：图 + 表 ----
    from app.evaluator.chart import save_ablation_chart

    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    prefix = args.out_prefix or f"ablation-{stamp}"
    chart_path = OUT_DIR / "charts" / f"{prefix}.png"
    table_path = OUT_DIR / f"{prefix}.md"
    rows_path = OUT_DIR / f"{prefix}.json"

    # 先落盘测量结果，再渲染；渲染出错也不至于丢数据
    _write_rows(rows, rows_path)
    save_ablation_chart(rows, chart_path, k=args.k, candidate_k=args.candidate_k)
    table = render_ablation_table(rows, k=args.k, candidate_k=args.candidate_k)
    table_path.parent.mkdir(parents=True, exist_ok=True)
    table_path.write_text(table, encoding="utf-8")

    print("\n" + "=" * 76)
    print(table)
    print("=" * 76)
    print(f"\n性能图：{chart_path}")
    print(f"消融表：{table_path}")
    print(f"结果数据：{rows_path}")


async def main(argv: list[str] | None = None) -> None:
    """入口：支持"只重新渲染"模式（不测量）。"""
    args = _parse_args(argv)

    if args.rerender:
        from app.evaluator.chart import save_ablation_chart

        rows = _merge_rows(_load_rows(args.rerender))
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        prefix = args.out_prefix or f"ablation-{stamp}"
        chart_path = OUT_DIR / "charts" / f"{prefix}.png"
        table_path = OUT_DIR / f"{prefix}.md"

        save_ablation_chart(rows, chart_path, k=args.k, candidate_k=args.candidate_k)
        table = render_ablation_table(rows, k=args.k, candidate_k=args.candidate_k)
        table_path.write_text(table, encoding="utf-8")
        print(table)
        print(f"\n性能图：{chart_path}")
        print(f"消融表：{table_path}")
        return

    await _run_arms(args)


if __name__ == "__main__":
    asyncio.run(main())
