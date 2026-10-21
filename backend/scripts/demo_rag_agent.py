"""Demo：RAG 接入产品主链路的真实端到端验证。

验证的是**产品路径**（不是手搓一个 Agent）：

    AgentService → _build_agent（注册 knowledge_search）
      → 真实 DeepSeek 决定调用工具
      → knowledge_search → bge-m3 编码 → 混合检索（BM25 + 稠密 RRF）→ 可选重排
      → 工具结果带「文档 › 章节（页）」回灌模型
      → 最终答案引用来源

关键设计：问的是**模型不可能凭空知道**的内部事实（平台代号、住宿上限）。
只有真的检索到了才会答对——否则模型只能编。

运行：
    cd backend && python -m scripts.demo_rag_agent            # 混合检索（默认，快）
    cd backend && python -m scripts.demo_rag_agent --rerank   # 加 cross-encoder 重排（CPU 慢）
要求：backend/.env 已配置 DEEPSEEK_API_KEY（真实调用会消耗少量额度）。
"""

from __future__ import annotations

import argparse
import asyncio
import time
from typing import Any

import app.core.config  # noqa: F401  副作用：加载 backend/.env 到 os.environ
from app.dao.factory import InMemoryDAOFactory
from app.rag.embedder_bge import BgeM3Embedder
from app.rag.knowledge_base import KnowledgeBase
from app.rag.vector_store import InMemoryVectorStore
from app.services.agent_service import AgentService

# 内部事实：模型不可能知道，只有检索到才能答对
_DOCS: list[tuple[str, str, str]] = [
    (
        "doc-travel",
        "差旅报销制度",
        "第一章 住宿标准\n"
        "一线城市差旅住宿费用上限为每晚 600 元，二线城市为每晚 400 元。"
        "超标部分需事先获得部门负责人书面批准，否则不予报销。\n\n"
        "第二章 报销时限\n"
        "发票须在出差结束后 15 个自然日内提交，逾期需补充说明并走特批流程。",
    ),
    (
        "doc-platform",
        "内部平台说明",
        "一、系统代号\n"
        "公司内部知识检索平台的代号是「墨衡」。墨衡于 2025 年上线，"
        "面向研发与业务团队提供统一检索入口。\n\n"
        "二、使用方式\n"
        "在 AgentMesh 中提问时，助手会自动检索墨衡中的制度文档。",
    ),
    (
        "doc-leave",
        "休假管理规定",
        "年假规定：入职满一年享受 5 天年假，满三年 10 天。"
        "休假需提前 3 个工作日在系统中提交审批。",
    ),
]

_QUESTION = "我们是「墨衡」吗？另外一线城市差旅住宿的报销上限是多少？"


async def _build_kb(use_rerank: bool) -> tuple[KnowledgeBase, str]:
    """建知识库（真实 bge-m3，可选真实 reranker）。返回 (kb, rerank 说明)。"""
    reranker: object | None = None
    rerank_note = "关闭"
    if use_rerank:
        try:
            from app.rag.reranker import BgeReranker

            reranker = BgeReranker()
            rerank_note = f"启用（{type(reranker).describe()}）"
        except Exception as exc:  # 权重缺失/内存不足时如实降级，不假装跑通
            rerank_note = f"加载失败已降级为仅混合检索：{exc}"

    kb = KnowledgeBase(
        vector_store=InMemoryVectorStore(),
        embedder=BgeM3Embedder(),
        reranker=reranker,
    )
    return kb, rerank_note


def _fmt(event: dict[str, Any]) -> str | None:
    etype = event["type"]
    data = event.get("data") or {}
    if etype == "tool_call":
        return f"[工具→] {data.get('name')}({data.get('arguments')})"
    if etype == "tool_result":
        result = str(data.get("result") or "")
        head = result[:400].replace("\n", " ⏎ ")
        return f"[工具←] {head}{'…' if len(result) > 400 else ''}"
    if etype == "final_answer":
        return f"[最终回答] {data.get('content')}"
    if etype == "system" and data.get("event"):
        return f"[系统] {data}"
    return None


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--rerank",
        action="store_true",
        help="额外启用 cross-encoder 重排（CPU 上单次查询约 +15s，默认关闭）",
    )
    args = parser.parse_args()

    print("=== Demo：RAG 接入产品主链路（真实 bge-m3 + DeepSeek）===\n")

    started = time.monotonic()
    kb, rerank_note = await _build_kb(use_rerank=args.rerank)
    print(f"[知识库] 重排：{rerank_note}")

    print("[知识库] 开始入库（首次会加载 bge-m3，约 20-60s）…")
    for doc_id, title, text in _DOCS:
        index_started = time.monotonic()
        chunks = await kb.add_document(doc_id, title, text=text)
        cost = time.monotonic() - index_started
        print(f"  - 《{title}》 {chunks} 块（{cost:.1f}s）")

    stats = kb.stats()
    print(
        f"[知识库] 文档 {stats.documents} 篇 / chunk {stats.chunks} 块 / "
        f"embedder={stats.embedder} / 稀疏={stats.sparse} / 重排={stats.rerank}"
    )

    # 直接检索一遍（不经过模型），先确认检索链路本身是对的
    print("\n[直检] 查询：「墨衡是什么」")
    search_started = time.monotonic()
    hits = await kb.search("墨衡是什么", top_k=2)
    search_cost = time.monotonic() - search_started
    for index, hit in enumerate(hits, start=1):
        title = (hit.chunk.metadata or {}).get("doc_title", "?")
        print(f"  {index}. 《{title}》 score={hit.score:.4f} :: {hit.chunk.text[:40]}…")
    # 口径：这段延迟**包含查询编码**（bge-m3 CPU 约 60ms）+ 召回 + 可选重排
    print(f"  检索延迟（含查询编码与重排）：{search_cost * 1000:.0f} ms")

    # ---- 产品链路：AgentService ----
    print(f"\n[Agent] 提问：{_QUESTION}")
    service = AgentService(InMemoryDAOFactory(), knowledge_base=kb)
    task = await service.create_task(_QUESTION)
    await service.run_task(task.id)
    events = await _drain(service.get_queue(task.id))

    print("\n--- 事件流关键节点 ---")
    for event in events:
        line = _fmt(event)
        if line:
            print(line)

    final = next((e for e in events if e["type"] == "final_answer"), None)
    answer = str((final or {}).get("data", {}).get("content") or "")
    tool_calls = [e for e in events if e["type"] == "tool_call"]
    tool_results = [e for e in events if e["type"] == "tool_result"]

    total = time.monotonic() - started
    stored = await service.get_task(task.id)

    print("\n--- 核对 ---")
    print(f"任务状态            : {stored.status if stored else '?'}")
    print(f"工具调用次数        : {len(tool_calls)}")
    print(f"答案含「墨衡」      : {'墨衡' in answer}")
    print(f"答案含「600」       : {'600' in answer}")
    has_source = bool(tool_results) and "《" in str(tool_results[0]["data"].get("result"))
    print(f"工具结果含来源标注  : {has_source}")
    print(f"总耗时              : {total:.1f}s")

    if tool_calls and "600" in answer:
        print("\n[OK] RAG 已接进产品主链路：Agent 自行调用 knowledge_search，答案引用了知识库事实")
    else:
        print("\n[FAIL] 未能证明链路接通（见上面的工具调用次数与答案核对）")


if __name__ == "__main__":
    asyncio.run(main())
