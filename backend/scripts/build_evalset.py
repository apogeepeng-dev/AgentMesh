"""生成真实语料的检索评测标注集（对应 ITERATIONS 主题 5 的真实语料扩展）。

在 ``backend/`` 目录下运行::

    python -m scripts.build_evalset              # → data/evalset/lims.jsonl
    python -m scripts.build_evalset --per-doc 12
    python -m scripts.build_evalset --docs-dir data/raw/docs --out data/evalset/lims.jsonl

**合规说明**：标注里包含文档原文片段，因此输出默认写在被 git 忽略的 ``data/`` 目录下，
不要提交到仓库（源文档本身通常是受控文件）。

**标注可信度**：条目由模型自动生成，只经过三道自动校验（原文可定位 / 泄漏过滤 / 去重），
**未经人工审核**——``reviewed`` 字段为 false，评测报告会据此声明。
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.core.config import get_settings  # noqa: F401 - 导入即加载 backend/.env 到环境变量
from app.evaluator.corpus_loader import build_corpus
from app.evaluator.evalset import dump_jsonl, provenance_summary
from app.evaluator.evalset_gen import generate_with_llm
from app.evaluator.retrieval_cases import CorpusDoc
from app.runtime.model.resolver import create_client, resolve_model

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_DIR = REPO_ROOT / "data" / "raw" / "docs"
DEFAULT_OUT = REPO_ROOT / "data" / "evalset" / "lims.jsonl"

# 按文档名关键字归类（用于报告里的分类指标）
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
    parser.add_argument("--per-doc", type=int, default=8, help="每篇文档出题数量")
    parser.add_argument("--model", default="deepseek-chat", help="出题模型")
    parser.add_argument("--concurrency", type=int, default=4, help="并发请求数")
    parser.add_argument("--max-leak", type=int, default=8, help="问题与原文的最大允许公共子串长度")
    parser.add_argument(
        "--min-text-page-ratio", type=float, default=0.6, help="语料准入门槛：文字页占比"
    )
    parser.add_argument("--min-avg-chars", type=int, default=200, help="语料准入门槛：页均字数")
    return parser.parse_args(argv)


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
        print(
            f"  [{verdict}] {report.source}  页数={report.page_count} "
            f"文字页={report.text_pages} 移除={report.removed_char_ratio:.1%}  {detail}"
        )
    print(f"[语料] 纳入 {len(corpus.docs)} 篇，共 {sum(len(d.text) for d in corpus.docs)} 字")

    if not corpus.docs:
        raise SystemExit("没有可用文档，无法生成标注集")

    model = resolve_model(args.model)
    client = create_client(model)
    try:
        items, stats = await generate_with_llm(
            corpus.docs,
            client,
            model_id=args.model,
            per_doc=args.per_doc,
            max_leak_chars=args.max_leak,
            concurrency=args.concurrency,
            category_of=infer_category,
        )
    finally:
        await client.close()

    print(f"[出题] 片段 {stats.passages_considered} 个，模型调用 {stats.llm_calls} 次")
    print(
        f"[出题] 采纳 {stats.accepted}；丢弃：JSON 不合规 {stats.rejected_bad_json}、"
        f"引用无法定位 {stats.rejected_quote_not_found}、"
        f"照抄原文 {stats.rejected_leak}、重复 {stats.rejected_duplicate}"
    )
    if stats.errors:
        print(f"[出题] 调用失败 {len(stats.errors)} 次，示例：{stats.errors[0][:120]}")

    count = dump_jsonl(items, args.out)
    summary = provenance_summary(items)
    print(f"[输出] {count} 条 → {args.out}")
    print(f"[输出] 标注来源 {summary['by_generator']}，未审核 {summary['unreviewed']} 条")


if __name__ == "__main__":
    asyncio.run(main())
