"""评测集数据模型与 JSONL 读写。

真实语料的标注放在**代码之外的 JSONL 文件**里，而不是像合成集那样写在 .py 中：
    - 标注有几十上百条，混在代码里不可评审；
    - 标注的**来源**（人工 / LLM 自动）必须随数据一起保存，否则数字无法辩护。

因此每条标注都带溯源字段：``generated_by`` / ``leak_chars`` / ``reviewed``。
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from app.evaluator.retrieval_cases import RetrievalCase


@dataclass(frozen=True)
class EvalItem:
    """一条检索评测标注。

    ``reviewed=False`` 表示**未经人工审核**——自动生成的标注必须如实带着这个标记，
    评测报告会据此给出提示。
    """

    id: str
    category: str
    query: str
    relevant_quotes: list[str] = field(default_factory=list)
    source_doc: str = ""
    generated_by: str = ""
    leak_chars: int = 0
    reviewed: bool = False
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvalItem:
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"评测条目含未知字段：{sorted(unknown)}")
        return cls(**data)


def dump_jsonl(items: list[EvalItem], path: str | Path) -> int:
    """写出 JSONL，返回条目数。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")
    return len(items)


def load_jsonl(path: str | Path) -> list[EvalItem]:
    """读取 JSONL（跳过空行）。"""
    source = Path(path)
    items: list[EvalItem] = []
    with source.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                items.append(EvalItem.from_dict(json.loads(line)))
            except (json.JSONDecodeError, ValueError, TypeError) as exc:
                raise ValueError(f"{source.name} 第 {line_no} 行无法解析：{exc}") from exc
    return items


def to_retrieval_cases(items: list[EvalItem]) -> list[RetrievalCase]:
    """转成评测运行器使用的用例类型（评测口径只关心 query / quotes / category）。"""
    return [
        RetrievalCase(
            id=item.id,
            category=item.category,
            query=item.query,
            relevant_quotes=list(item.relevant_quotes),
            note=item.note,
        )
        for item in items
    ]


def filter_page_queries(items: list[EvalItem]) -> tuple[list[EvalItem], int]:
    """剔除"页数类"标注（问某内容在第几页 / 目录页码）。

    这类问题答案就是一个页码，不体现语义检索能力，按要求从评测集中移除。
    返回 (保留的条目, 剔除数量)。生成时已过滤，本函数用于清理既有标注集。
    """
    from app.evaluator.evalset_gen import is_page_query

    kept = [item for item in items if not is_page_query(item.query)]
    return kept, len(items) - len(kept)


def provenance_summary(items: list[EvalItem]) -> dict[str, Any]:
    """汇总标注来源，供评测报告声明——数字的可信度取决于标注的来源与审核状态。"""
    by_generator: dict[str, int] = {}
    for item in items:
        key = item.generated_by or "unknown"
        by_generator[key] = by_generator.get(key, 0) + 1
    reviewed = sum(1 for item in items if item.reviewed)
    return {
        "total": len(items),
        "by_generator": by_generator,
        "reviewed": reviewed,
        "unreviewed": len(items) - reviewed,
        "max_leak_chars": max((item.leak_chars for item in items), default=0),
    }
