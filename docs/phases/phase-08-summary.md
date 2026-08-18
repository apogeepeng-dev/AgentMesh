# Phase 08 总结

> Memory + RAG：让 Agent 能"查文档"——文档入库 → 向量检索 → Agent 引用（作为知识库工具）。

## 与前一阶段的承接（承上）

- Phase 5 有了工具接入机制（`Tool`/`ToolManager`/`MCPClient`），Phase 2 有 `MessageHistory`（事件驱动记忆）。
- 但 Agent 每次从零开始：没有知识库、不能检索文档、不能"记住"外部知识。
- **本阶段**补齐 RAG 管道：① loader（读文档）+ splitter（重叠分块）；② `Embedder` 抽象 + 内存向量存储（cosine 检索）；③ `Retriever`（入库+检索）+ `knowledge_search` 工具——复用 Phase 5 的 `Tool` 机制，让 Agent 通过工具调用"引用"知识库（DoD：文档入库 → 检索 → Agent 引用）。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `rag/loader.py` | `load_text`（读文本文件） |
| `rag/splitter.py` | `split_text`（重叠分块，chunk_size/overlap） |
| `rag/embedder.py` | `Embedder` 抽象（文本→向量） |
| `rag/vector_store.py` | `Chunk`/`ScoredChunk`/`VectorStore` 抽象 + `InMemoryVectorStore`（cosine） |
| `rag/retriever.py` | `Retriever`（`add_document` 切分+嵌入+入库；`search` 检索） |
| `rag/knowledge.py` | `build_knowledge_search_tool`（把 Retriever 暴露为 Agent 工具） |

### 关键接口 / 类

- `split_text(text, chunk_size=500, overlap=50) -> list[str]`
- `Embedder(ABC).embed(text) -> list[float]`
- `VectorStore(ABC)`：`add(chunk, vector)` / `search(vector, top_k)`
- `Retriever(vector_store, embedder)`：`add_document(id, text) -> int` / `search(query, top_k)`
- `build_knowledge_search_tool(retriever) -> Tool`（name=`knowledge_search`）

### 关键设计决策

1. **RAG 全链路可测**：loader/splitter/embedder/vector_store/retriever 每层独立 + 内存实现，mock embedder 即可测——不依赖真实 embedding API / Qdrant。
2. **重叠分块**：`overlap` 让相邻块共享边界文本，避免把一个完整语义切到两块边界处（切分丢失跨块语义）。
3. **余弦相似度**：内存向量存储用 cosine 排序，`strict=True` 的 `zip` 强制"chunk 与向量等长"（维度错配是 bug）。
4. **Retriever 是单一入口**：`add_document`（切分+嵌入+入库）和 `search` 都挂在一个类上，调用方不用关心"分块→嵌入→存储"的细节。
5. **复用 Tool 机制**：`knowledge_search` 就是一个普通 `Tool`（`function` = 调 retriever.search），Agent 通过 Phase 2 的 `ToolManager`/`ToolProcessor` 调用它——RAG 零侵入接入现有 Agent。
6. **Provider 式抽象**：`Embedder`/`VectorStore` 都是抽象，真实 embedding API 与 Qdrant 后置（Phase 12），换实现不改管道。

### 说明（诚实记录的范围取舍）

- **Embedder 是 mock**：真实 embedding（OpenAI/本地模型）后置 Phase 12。
- **向量存储是内存**：Qdrant 后置 Phase 12。
- **只覆盖 §11.1 的"Vector Memory（RAG）"**：短期/长期/会话记忆（Redis/PostgreSQL）未做，后置 Phase 12（需 infra）。
- loader 只支持纯文本（txt/md），pdf/html 后置。

## 验证结果

- pytest：`109 passed` ✅（新增 8：pipeline 4 + vector_store 2 + retriever 2）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 66 source files` ✅
- git：P8.1–P8.3 共 3 个 commit（`d2bd589`→`3c115b2`）✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  Doc[文档] --> L[loader 读取]
  L --> S[splitter 重叠分块]
  S --> E[embedder 向量化]
  E --> V[向量存储]
  Q[查询] --> E2[embedder 向量化]
  E2 --> R[retriever 余弦检索]
  R --> K[knowledge_search 工具]
  K --> A[Agent 引用]
```

## 当前不足（启下）

1. **无 Trace/成本观测**：事件流已是单一事实源（Phase 2），但还没有 Trace 持久化、usage/cost 统计、回放查询。→ **Phase 9 Observability**。
2. **真实 embedding/Qdrant 未接**：mock 能跑通链路，真实向量检索待 infra。→ Phase 12。
3. **短期/长期记忆未做**（Redis/PG）。→ Phase 12。
4. **Retriever 无 rerank**：只做了向量 top-k，rerank 后置。

## 下一步

- Phase 9：Observability（TraceStore + usage/cost 统计 + 事件回放 + Trace 查询 API）。
- 前置依赖：✅ Phase 8 已就绪（事件流是单一事实源，可直接派生 Trace；dao EventStore 可复用）。
