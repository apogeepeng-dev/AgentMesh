"""一键评测矩阵：跑完关键配置 → 落盘报告 → 打印对照表。

用法（在 ``backend/`` 目录下）::

    python -m scripts.run_eval_suite --list              # 看有哪些配置
    python -m scripts.run_eval_suite --only baseline     # 只跑基线（秒级，不需要模型）
    python -m scripts.run_eval_suite                     # 跑全部（首次含模型加载，约 10 分钟）

为什么要做成"矩阵"而不是让人手动跑三次：
    1. **语料只解析一次**。6 篇 PDF 含一份 40MB / 175 页的报告，抽取一次约 90 秒；
       分三次跑就要重复三次。
    2. **配置差异被显式记录**。每个配置的报告里都写明 embedding / 切块 / 向量库，
       对照表把它们并排列出，避免"拿不同配置的数字互相比较"。
    3. **前置条件在开跑前一次性检查**，缺什么直接告诉你补什么，而不是中途抛栈。

产物：
    - 每个配置一份 `docs/evals/retrieval-real-<时间戳>.md`（完整报告）
    - 一份 `docs/evals/COMPARISON-<时间戳>.md`（对照表，便于沉淀与提交）
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.evaluator.chart import save_comparison_chart
from app.evaluator.console_report import render_bars, render_table
from app.evaluator.corpus_loader import build_corpus
from app.evaluator.evalset import load_jsonl, provenance_summary, to_retrieval_cases
from app.evaluator.retrieval_runner import format_retrieval_report, run_retrieval_eval
from app.rag.retriever import Retriever
from scripts.run_eval import (
    DEFAULT_DOCS_DIR,
    DEFAULT_EVALSET,
    REPO_ROOT,
    build_embedder,
    build_vector_store,
)

OUT_DIR = REPO_ROOT.parent / "docs" / "evals"
QDRANT_DIR = REPO_ROOT / "data" / "qdrant_eval"


@dataclass(frozen=True)
class Config:
    """一个评测配置。"""

    key: str
    title: str
    embedder: str
    chunking: str
    vector_store: str
    options: dict[str, Any] = field(default_factory=dict)
    slow: bool = False  # 是否需要加载模型（用于 --fast 跳过）


CONFIGS: tuple[Config, ...] = (
    Config(
        key="baseline",
        title="占位基线：字符哈希 + 定长切块 + 内存向量库",
        embedder="hashing",
        chunking="fixed",
        vector_store="memory",
        options={"chunk_size": 500, "overlap": 50},
    ),
    Config(
        key="bge-fixed",
        title="当前最优：bge-m3 + 定长切块",
        embedder="bge-m3",
        chunking="fixed",
        vector_store="memory",
        options={"chunk_size": 500, "overlap": 50},
        slow=True,
    ),
    Config(
        key="bge-structure",
        title="结构感知：bge-m3 + 章节切块",
        embedder="bge-m3",
        chunking="structure",
        vector_store="memory",
        options={"max_tokens": 500, "overlap": 50},
        slow=True,
    ),
)
# 为什么权威数字用内存向量库而不是 Qdrant：
#   实测同一配置（bge-m3 + 定长）跑出过 Recall@5 0.7917 与 0.7083 两种结果，
#   而内存实现 3 次重复完全一致；同进程内给定相同向量时两个实现的逐条命中 0/6 不一致，
#   说明差异不在存储层而在向量层，成因尚未定位（见 docs/ITERATIONS.md 待办）。
#   在此之前，评测用内存实现保证可复现；Qdrant 仍用于持久化/过滤/服务端场景。


def check_prerequisites(*, need_model: bool) -> list[str]:
    """检查前置条件，返回问题列表（含补救命令）。空列表 = 可以开跑。"""
    problems: list[str] = []

    if not Path(DEFAULT_DOCS_DIR).is_dir():
        problems.append(
            f"缺少语料目录 {DEFAULT_DOCS_DIR}\n"
            f"    → 把源文档（PDF/txt/md）放进去。该目录在 .gitignore 内，需自备。"
        )
    elif not any(Path(DEFAULT_DOCS_DIR).iterdir()):
        problems.append(f"语料目录为空：{DEFAULT_DOCS_DIR} → 放入至少一份文档")

    if not Path(DEFAULT_EVALSET).is_file():
        problems.append(
            f"缺少标注集 {DEFAULT_EVALSET}\n"
            f"    → 先生成：python -m scripts.build_evalset"
        )

    if need_model:
        try:
            import sentence_transformers  # noqa: F401
        except ImportError:
            problems.append(
                "缺少 sentence-transformers（bge-m3 需要）\n"
                "    → pip install sentence-transformers\n"
                "    → 或先跑不需要模型的配置：--only baseline"
            )
        else:
            model_dir = REPO_ROOT / "data" / "models"
            cached = model_dir.is_dir() and any(model_dir.rglob("pytorch_model.bin"))
            if not cached:
                print(
                    "[提示] 本地未发现 bge-m3 权重，首次运行会自动下载约 2.2GB。\n"
                    "       国内网络若失败，先设置：$env:HF_ENDPOINT='https://hf-mirror.com'"
                )

    return problems


def _fmt(value: float) -> str:
    return f"{value:.4f}"


async def run_configs(
    configs: list[Config],
    *,
    k: int,
    docs_dir: str,
    evalset: str,
    write_reports: bool = False,
) -> list[dict[str, Any]]:
    """跑完配置矩阵，返回每行的指标。语料只解析一次。"""
    print(f"[1/3] 解析语料：{docs_dir}")
    built = build_corpus(docs_dir)
    for report in built.reports:
        flag = "纳入" if report.included else "排除"
        detail = report.reason if not report.included else f"{report.chars} 字"
        print(f"      [{flag}] {report.source}  {detail}")
    if not built.docs:
        raise SystemExit("没有可用文档（全部被文字覆盖率门槛排除），请检查源文件")
    print(f"      纳入 {len(built.docs)} 篇 / 共 {sum(len(d.text) for d in built.docs)} 字")

    items = load_jsonl(evalset)
    cases = to_retrieval_cases(items)
    unreviewed = provenance_summary(items)["unreviewed"]
    print(f"[2/3] 加载标注：{len(cases)} 条（其中 {unreviewed} 条未人工审核）")

    print(f"[3/3] 跑 {len(configs)} 个配置")
    rows: list[dict[str, Any]] = []
    stamp = datetime.now(UTC)

    for index, config in enumerate(configs, start=1):
        print(f"      ({index}/{len(configs)}) {config.key} …", end="", flush=True)
        started = time.time()
        embedder, embedder_label = build_embedder(config.embedder)
        store = build_vector_store(
            config.vector_store,
            url=None,
            path=str(QDRANT_DIR) if config.vector_store == "qdrant" else None,
            reuse=False,
        )
        retriever = Retriever(store, embedder)  # type: ignore[arg-type]

        # 必须显式关闭：Qdrant 本地模式会**锁定存储目录**，上一个 client 不关，
        # 下一个配置就打不开同一路径（实测报 "Storage folder ... already accessed"）。
        try:
            result = await run_retrieval_eval(
                retriever,
                cases=cases,
                docs=built.docs,
                k=k,
                chunking=config.chunking,
                embedder_name=embedder_label,
                extra_config={
                    "corpus_name": f"real:{Path(docs_dir).name}",
                    "vector_store": config.vector_store,
                    "config_key": config.key,
                    "corpus_reports": [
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
                        for r in built.reports
                    ],
                    "evalset_provenance": {
                        **provenance_summary(items),
                        "note": f"来源文件 {Path(evalset).name}",
                    },
                },
                **config.options,
            )
        finally:
            close = getattr(store, "close", None)
            if callable(close):
                close()

        out = OUT_DIR / f"retrieval-real-{stamp:%Y%m%d-%H%M%S}-{config.key}.md"
        if write_reports:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(
                format_retrieval_report(
                    result,
                    generated_at=stamp.strftime("%Y-%m-%d %H:%M UTC"),
                    title=f"检索评测报告（{config.title}）",
                ),
                encoding="utf-8",
            )

        metrics = result.metrics
        elapsed = time.time() - started
        rows.append(
            {
                "key": config.key,
                "title": config.title,
                "embedder": config.embedder,
                "chunking": config.chunking,
                "vector_store": config.vector_store,
                "chunks": result.config["corpus_chunks"],
                "recall1": result.metrics_by_k[1].recall_at_k,
                "recall3": result.metrics_by_k[3].recall_at_k,
                "recall5": metrics.recall_at_k,
                "mrr": metrics.mrr,
                "ndcg": metrics.ndcg_at_k,
                "hit": metrics.hit_rate,
                "chance5": result.config["chance_recall"][5],
                "failed": len(result.failed_cases()),
                "seconds": elapsed,
                "report": out.name,
            }
        )
        print(f" R@5={metrics.recall_at_k:.4f} MRR={metrics.mrr:.4f}（{elapsed:.0f}s）")
        if write_reports:
            print(f"        → {out.name}")

    return rows


def render_comparison(rows: list[dict[str, Any]], *, k: int, generated_at: str) -> str:
    """渲染对照表（Markdown），便于沉淀与提交。"""
    lines = [
        "# 评测对照表",
        "",
        f"> 生成时间：{generated_at}　主口径 k={k}　语料：真实企业文档（PDF）",
        "> 口径：Recall 以**标注片段**计（与分块策略无关）；MRR/nDCG/HitRate 以 **chunk** 计；",
        "> 随机基线为 k/N 估算——**指标只有显著高于随机基线才有意义**。",
        "",
        "| 配置 | Embedding | 切块 | 向量库 | chunk | R@1 | R@3 | R@5 | MRR | "
        "nDCG@k | HitRate | 随机基线 | 未命中 | 耗时 | 报告 |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['key']} | {row['embedder']} | {row['chunking']} | {row['vector_store']} | "
            f"{row['chunks']} | {_fmt(row['recall1'])} | {_fmt(row['recall3'])} | "
            f"**{_fmt(row['recall5'])}** | {_fmt(row['mrr'])} | {_fmt(row['ndcg'])} | "
            f"{_fmt(row['hit'])} | {_fmt(row['chance5'])} | {row['failed']} | "
            f"{row['seconds']:.0f}s | [{row['report']}]({row['report']}) |"
        )

    if len(rows) >= 2:
        base, best = rows[0], max(rows, key=lambda r: r["recall5"])
        lines += [
            "",
            "## 读法",
            "",
            f"- 基线（{base['key']}）Recall@5 = {_fmt(base['recall5'])}，随机基线 "
            f"{_fmt(base['chance5'])}：说明指标有区分度。",
            f"- 最高 Recall@5 出现在 `{best['key']}` = **{_fmt(best['recall5'])}**"
            f"（相对基线 {(best['recall5'] - base['recall5']) * 100:+.1f}pp）。",
        ]
        ranked = sorted(rows, key=lambda r: r["mrr"], reverse=True)
        if ranked[0]["key"] != best["key"]:
            lines.append(
                f"- 但 MRR 最高的是 `{ranked[0]['key']}` = {_fmt(ranked[0]['mrr'])}："
                "**Recall 高不代表排序好**，两者要分开看。"
            )

    lines += [
        "",
        "## 复现",
        "",
        "```powershell",
        "cd backend",
        "$env:PYTHONIOENCODING=\"utf-8\"",
        "python -m scripts.run_eval_suite            # 全部配置",
        "python -m scripts.run_eval_suite --only baseline   # 只跑基线（不需要模型）",
        "```",
        "",
        "> 标注由模型自动生成、**未经人工审核**，分数偏乐观；适合做版本间对比，",
        "> 不宜当作对外宣称的绝对效果。详见每份报告里的「标注来源」段。",
        "",
    ]
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="一键跑评测矩阵")
    parser.add_argument("--only", action="append", default=None, help="只跑指定配置（可重复）")
    parser.add_argument("--fast", action="store_true", help="只跑不需要加载模型的配置")
    parser.add_argument("--list", action="store_true", help="列出配置后退出")
    parser.add_argument("--k", type=int, default=5, help="主口径 k")
    parser.add_argument("--docs-dir", default=str(DEFAULT_DOCS_DIR))
    parser.add_argument("--evalset", default=str(DEFAULT_EVALSET))
    parser.add_argument(
        "--chart",
        nargs="?",
        const="",
        default=None,
        help="输出对照图 PNG（可给路径；不给路径则写到 docs/evals/charts/）。缺省即输出。",
    )
    parser.add_argument("--no-chart", action="store_true", help="不输出图片")
    parser.add_argument("--table", action="store_true", help="额外在终端打印对照表与条形图")
    parser.add_argument(
        "--report",
        action="store_true",
        help="额外写出逐配置的完整 Markdown 报告与对照表",
    )
    return parser.parse_args(argv)


def select_configs(args: argparse.Namespace) -> list[Config]:
    configs = list(CONFIGS)
    if args.only:
        wanted = set(args.only)
        unknown = wanted - {c.key for c in configs}
        if unknown:
            raise SystemExit(f"未知配置：{sorted(unknown)}；可选：{[c.key for c in configs]}")
        configs = [c for c in configs if c.key in wanted]
    if args.fast:
        configs = [c for c in configs if not c.slow]
    return configs


async def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    if args.list:
        print("可用配置：")
        for config in CONFIGS:
            flag = "（需加载模型）" if config.slow else "（秒级）"
            print(f"  {config.key:<16}{flag}  {config.title}")
        return

    configs = select_configs(args)
    if not configs:
        raise SystemExit("没有选中任何配置")

    print("=" * 72)
    print(f"评测矩阵：{', '.join(c.key for c in configs)}")
    print("=" * 72)

    problems = check_prerequisites(need_model=any(c.slow for c in configs))
    if problems:
        print("\n前置条件不满足：\n")
        for index, problem in enumerate(problems, start=1):
            print(f"  {index}. {problem}\n")
        sys.exit(2)

    rows = await run_configs(
        configs,
        k=args.k,
        docs_dir=args.docs_dir,
        evalset=args.evalset,
        write_reports=args.report,
    )

    now = datetime.now(UTC)
    if args.report:
        comparison = render_comparison(
            rows, k=args.k, generated_at=now.strftime("%Y-%m-%d %H:%M UTC")
        )
        comparison_path = OUT_DIR / f"COMPARISON-{now:%Y%m%d-%H%M%S}.md"
        comparison_path.parent.mkdir(parents=True, exist_ok=True)
        comparison_path.write_text(comparison, encoding="utf-8")

    # 主产物是**对照图**；表格与 Markdown 都是可选补充
    for row in rows:
        print(
            f"  {row['key']:<16} R@1={row['recall1']:.4f} R@5={row['recall5']:.4f} "
            f"MRR={row['mrr']:.4f} nDCG={row['ndcg']:.4f} "
            f"随机基线={row['chance5']:.4f} 未命中={row['failed']}"
        )

    if not args.no_chart:
        if args.chart:
            chart_path = Path(args.chart)
        else:
            chart_path = OUT_DIR / "charts" / f"comparison-{now:%Y%m%d-%H%M%S}.png"
        if not chart_path.is_absolute():
            chart_path = REPO_ROOT / chart_path
        save_comparison_chart(rows, chart_path, k=args.k)
        print(f"\n对照图：{chart_path}")

    if args.table:
        print()
        print(render_table(
            ["配置", "chunk", "R@1", "R@3", "R@5", "MRR", "nDCG", "HitRate", "随机基线", "未命中"],
            [
                [
                    row["key"],
                    row["chunks"],
                    f"{row['recall1']:.4f}",
                    f"{row['recall3']:.4f}",
                    f"{row['recall5']:.4f}",
                    f"{row['mrr']:.4f}",
                    f"{row['ndcg']:.4f}",
                    f"{row['hit']:.4f}",
                    f"{row['chance5']:.4f}",
                    row["failed"],
                ]
                for row in rows
            ],
        ))
        print()
        print("Recall@5 对照（相对 1.0 满格）")
        print(render_bars([(row["key"], row["recall5"]) for row in rows], label_width=18))

    if args.report:
        print(f"\n对照表已写入：{comparison_path}")
        print(f"逐配置报告在：{OUT_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
