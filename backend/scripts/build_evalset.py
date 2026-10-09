"""生成检索评测标注集（对应 ITERATIONS 主题 1 / 主题 5）。

在 ``backend/`` 目录下运行::

    # 默认：整个语料目录，每篇 8 题
    python -m scripts.build_evalset

    # 只针对某一篇文档出题（文件名子串匹配，可重复传）
    python -m scripts.build_evalset --include NIO --per-doc 20 \
        --out data/evalset/nio-esg.jsonl

    # 强制统一分类（不给就让模型按内容标主题）
    python -m scripts.build_evalset --include NIO --category 可持续发展

**为什么支持 --include**：语料目录里往往混着多份文档，而评测目标有时只针对其中一份
（例如单篇 175 页的 ESG 报告）。不筛选的话，题目会被小文档摊薄——实测 17.8 万字的报告
与 2.7 千字的手册各拿 8 题。

**主题分类**：默认由模型按片段内容标注（2~6 字，如"环境管理""员工权益"）。
按**文件名关键词**归类对单篇大文档必然失效（横跨多个主题 → 全落到"其他"），
所以只在模型分类不可用时才退回文件名规则。

**合规说明**：标注含文档原文片段，输出默认写在被 git 忽略的 ``data/`` 下，不要提交。

**标注可信度**：条目由模型自动生成，只经过三道自动校验（原文可定位 / 泄漏过滤 / 去重），
**未经人工审核**——``reviewed`` 为 false，评测报告会据此声明。
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
from pathlib import Path

from app.core.config import get_settings  # noqa: F401 - 导入即加载 backend/.env 到环境变量
from app.evaluator.corpus_loader import build_corpus
from app.evaluator.evalset import dump_jsonl, provenance_summary
from app.evaluator.evalset_gen import generate_with_llm, select_documents
from app.evaluator.retrieval_cases import CorpusDoc
from app.runtime.model.resolver import create_client, resolve_model

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_DIR = REPO_ROOT / "data" / "raw" / "docs"
DEFAULT_OUT = REPO_ROOT / "data" / "evalset" / "lims.jsonl"

# 按文档名关键字归类（仅在模型未给出可用主题分类时兜底）
_CATEGORY_RULES: tuple[tuple[str, str], ...] = (
    ("供应商行为准则", "供应商管理"),
    ("实验室资质", "实验室资质"),
    ("实验室简介", "实验室资质"),
    ("年度试验", "试验管理"),
    ("ECV", "试验管理"),
    ("系统使用", "系统操作"),
)


def infer_category(doc: CorpusDoc) -> str:
    """按文件名关键字推断业务域（规则化、可解释）。"""
    for keyword, category in _CATEGORY_RULES:
        if keyword in doc.id:
            return category
    return "其他"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成检索评测标注集")
    parser.add_argument("--docs-dir", default=str(DEFAULT_DOCS_DIR), help="源文档目录")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="输出 JSONL 路径")
    parser.add_argument(
        "--include",
        action="append",
        default=None,
        help="只对文件名含该子串的文档出题（可重复；缺省=全部文档）",
    )
    parser.add_argument("--per-doc", type=int, default=8, help="每篇文档出题数量")
    parser.add_argument(
        "--category", default=None, help="强制所有条目标注统一分类（缺省=由模型按内容标注）"
    )
    parser.add_argument("--model", default="deepseek-chat", help="出题模型")
    parser.add_argument("--concurrency", type=int, default=4, help="并发请求数")
    parser.add_argument("--max-leak", type=int, default=8, help="问题与原文的最大允许公共子串长度")
    parser.add_argument(
        "--min-text-page-ratio", type=float, default=0.6, help="语料准入门槛：文字页占比"
    )
    parser.add_argument("--min-avg-chars", type=int, default=200, help="语料准入门槛：页均字数")
    parser.add_argument(
        "--force", action="store_true", help="覆盖已有输出文件（默认自动备份为 .bak）"
    )
    return parser.parse_args(argv)


def _backup_if_exists(out: Path, *, force: bool) -> None:
    if not out.is_file():
        return
    if force:
        print(f"[输出] 已存在，按 --force 直接覆盖：{out}")
        return
    backup = out.with_suffix(out.suffix + ".bak")
    shutil.copy2(out, backup)
    print(f"[输出] 已存在，先备份为 {backup.name}（要跳过备份用 --force）")


async def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    corpus = build_corpus(
        args.docs_dir,
        min_text_page_ratio=args.min_text_page_ratio,
        min_avg_chars=args.min_avg_chars,
    )
    print(f"[语料] 目录 {args.docs_dir}")
    for report in corpus.reports:
        verdict = "纳入" if report.included else "排除"
        detail = report.reason if not report.included else f"{report.chars} 字"
        print(f"  [{verdict}] {report.source}  {detail}")
    if not corpus.docs:
        raise SystemExit("没有可用文档，无法生成标注集")

    selected = select_documents(corpus.docs, args.include)
    if not selected:
        available = "、".join(d.source for d in corpus.docs)
        raise SystemExit(f"--include {args.include} 没有匹配到任何文档。可用：{available}")

    total_chars = sum(len(d.text) for d in selected)
    print(f"[选文] 出题范围 {len(selected)} 篇 / {total_chars} 字：")
    for doc in selected:
        print(f"  · {doc.source}（{len(doc.text)} 字）")
    print(f"[选文] 预计出题 {len(selected) * args.per_doc} 个片段（实际采纳会更少，见下）")

    model = resolve_model(args.model)
    client = create_client(model)
    try:
        items, stats = await generate_with_llm(
            selected,
            client,
            model_id=args.model,
            per_doc=args.per_doc,
            max_leak_chars=args.max_leak,
            concurrency=args.concurrency,
            category_of=infer_category,
            force_category=args.category,
        )
    finally:
        await client.close()

    print(f"[出题] 片段 {stats.passages_considered} 个，模型调用 {stats.llm_calls} 次")
    print(
        f"[出题] 采纳 {stats.accepted}；丢弃：JSON 不合规 {stats.rejected_bad_json}、"
        f"引用无法定位 {stats.rejected_quote_not_found}、"
        f"照抄原文 {stats.rejected_leak}、重复 {stats.rejected_duplicate}、"
        f"页数类问题 {stats.rejected_page_query}"
    )
    if stats.errors:
        print(f"[出题] 调用失败 {len(stats.errors)} 次，示例：{stats.errors[0][:120]}")

    out = Path(args.out)
    _backup_if_exists(out, force=args.force)
    count = dump_jsonl(items, out)
    summary = provenance_summary(items)

    categories: dict[str, int] = {}
    for item in items:
        categories[item.category] = categories.get(item.category, 0) + 1

    print(f"[输出] {count} 条 → {out}")
    print(f"[输出] 分类分布：{categories}")
    print(f"[输出] 标注来源 {summary['by_generator']}，未审核 {summary['unreviewed']} 条")
    print()
    print("下一步：用该标注集跑评测（语料池可与出题范围不同）")
    print(
        f"  python -m scripts.run_eval --corpus real --evalset {out} "
        "--embedder bge-m3 --chunking fixed"
    )


if __name__ == "__main__":
    asyncio.run(main())
