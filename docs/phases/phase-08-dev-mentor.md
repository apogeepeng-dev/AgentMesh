# Phase 08 模块详解（dev-mentor 讲解）

> 带徒弟模式：前七阶段 Agent 会思考、协作、动手、看图、画图，但都是"现学现卖"——每次从零开始，不能"查资料"。
> Phase 8 给它装一个"图书馆"：**RAG（检索增强生成）**。核心一句话：**文档切块 → 转向量 → 存库 → 查询时找最像的几块 → 喂给 Agent**。

---

## 0. 与前一阶段的承接（承上）

Phase 5 有了工具机制（`Tool`/`ToolManager`），Phase 2 有了事件驱动的 `MessageHistory`。但 Agent 没有"外部知识"——问它"我们公司年假几天"，它只能瞎编（幻觉）。

Phase 8 解决"查资料"：搭一条 RAG 管道，最后把它包成一个 **`knowledge_search` 工具**（就是 Phase 5 的普通 `Tool`），Agent 需要时调用它。**RAG 零侵入接入现有 Agent**——这正是 Phase 5 工具机制的兑现。

---

## 1. RAG 是什么：检索增强生成

### 是什么 / 用来干什么
LLM 的知识是"训练时"的，且会"编"（幻觉）。RAG 的思路：**先把你的文档存进向量库，Agent 回答前先检索相关片段，再基于片段回答**——用"检索到的真实文档"约束模型，减少幻觉。

### 类比
模型 = 一个记忆力不靠谱的专家。RAG = 给专家配一个**图书管理员**：专家被问到问题，先让管理员去图书馆找几本相关的书，专家**翻着书**回答，而不是凭印象瞎说。

### 完整链路（本阶段的成果）
```
文档 → loader(读) → splitter(切块) → embedder(转向量) → 向量存储
查询 → embedder(转向量) → retriever(找最像的 top-k) → knowledge_search 工具 → Agent
```

---

## 2. splitter：为什么"重叠分块"？（§12）

### 关键设计：`overlap`
```python
def split_text(text, chunk_size=500, overlap=50):
    ...  # 每块 chunk_size 个字符，相邻块重叠 overlap 个字符
```

**为什么要有重叠？** 如果硬切（`overlap=0`），一个完整的意思可能正好被切在两块边界处——"年假是" 在块 1 结尾，"5 天" 在块 2 开头，检索时无论命中哪块都不完整。重叠让边界处的文字**同时出现在两块里**，语义不断裂。

**类比**：切面包时，重叠 = 每片之间留一点"胶水"，保证涂酱时不会从接缝漏掉。切得太干净，接口处的酱就漏了。

---

## 3. Embedder + 向量：文字怎么变成"可比较的数字"（§12）

### 是什么 / 用来干什么
计算机不能直接比较"猫"和"猫科动物"像不像。Embedder 把文字映射成**向量**（一串数字），语义相近的文字 → 向量相近。

### 余弦相似度：怎么算"像不像"
```python
def _cosine(a, b):
    dot = sum(x*y for x, y in zip(a, b, strict=True))
    return dot / (|a| * |b|)     # 归一化，范围 [-1, 1]
```

**类比**：两个向量 = 两根从原点伸出的箭。余弦相似度 = **两根箭的夹角**。方向越一致（夹角越小），余弦越接近 1，表示语义越像。长度（文本长短）不影响——"猫"和"一只可爱的猫"方向一致，就判为相似。

### 本阶段的 mock：字符计数向量
真实 embedding 要调 API（Phase 12），MVP 用**字符计数**当向量（每个字符占一维，计数为值）。它不"聪明"，但**确定性**够用：相同文本→相同向量，能证明"检索链路"正确。**真实 embedder 换进来，管道一行不改**（又是抽象）。

---

## 4. Retriever：图书馆管理员（§12）

### 关键设计：入库和查询都在一个类上
```python
class Retriever:
    async def add_document(self, document_id, text) -> int:  # 切块+嵌入+入库
    async def search(self, query, top_k=3) -> list[ScoredChunk]:  # 查询→向量→top-k
```

调用方只需要两句话：`add_document("d1", 文档)` 和 `search("查询")`。中间的"切块→嵌入→存储"细节被藏起来了——**好的抽象让使用方不用背流程**。

---

## 5. `knowledge_search` 工具：RAG 接入 Agent 的方式

### 关键设计：复用 Phase 5 的 Tool 机制
```python
def build_knowledge_search_tool(retriever) -> Tool:
    async def search(query, top_k=3) -> str:
        results = await retriever.search(query, top_k)
        return "\n".join(r.chunk.text for r in results)
    return Tool(name="knowledge_search", ..., function=search)
```

**核心洞察**：RAG 不是给 Agent 加个"特殊能力"，而是**又注册了一个普通工具**。Agent 通过 Phase 2 的 `ToolManager`/`ToolProcessor` 调它，走的是和 MCP 工具、本地工具**完全相同的路径**。

**类比**：图书管理员（retriever）就是公司里又一个"办事窗口"（tool）。员工（Agent）办什么事，就去对应的窗口递单子（tool_call），窗口给结果（tool_result）。RAG 窗口和其它窗口一模一样，只是它后面连的是图书馆。

### 完整数据流（Agent 视角）
```mermaid
sequenceDiagram
    participant A as Agent
    participant T as ToolManager
    participant R as Retriever
    participant V as 向量存储

    A->>A: 模型决定"查一下知识库"
    A->>T: tool_call(knowledge_search, {query})
    T->>R: search(query)
    R->>V: 余弦检索 top-k
    V-->>R: 最像的分块
    R-->>T: 分块文本
    T-->>A: tool_result
    A->>A: 模型基于检索结果回答
```

---

## 6. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| Embedder/VectorStore 抽象 | 依赖倒置 | Phase 12 接真实 embedding + Qdrant |
| 重叠分块 | 文本切分策略 | Phase 13 评估检索质量 |
| 余弦相似度 | 向量检索基础 | Phase 12 Qdrant 同语义 |
| knowledge_search 工具 | 工具即能力 | Phase 5/7/8 统一走 Tool 机制 |
| 内存向量存储 | 可替换存储 | Phase 12 Qdrant |

---

## 7. 当前不足（启下）

1. **没有"事后查账"的能力**：事件流（Phase 2）记录了发生的一切，但没有 Trace 持久化、没有 token/cost 统计、没有回放查询。→ **Phase 9 Observability**。
2. **真实 embedding 是 mock**：字符计数不"懂"语义。→ Phase 12 接 embedding API。
3. **向量存储是内存**：重启即丢，无 Qdrant。→ Phase 12。
4. **短期/长期记忆未做**（Redis/PG）。→ Phase 12。
5. **无 rerank**：只做了向量 top-k。→ 后续。

## 下一步建议

1. **亲手换 embedder**：在 `tests/test_rag_retriever.py` 里把 `CharCountEmbedder` 换成"只数元音"的 embedder，看检索结果会不会变——体会"embedder 决定语义，管道不变"。
2. **读 `test_rag_retriever.py` 的两个用例**：一个纯检索、一个 Agent 调工具引用，是"文档入库→检索→Agent 引用"的可执行规格。
3. **进入 Phase 9**：给整个系统装上"行车记录仪"（Observability）。

有什么不明白的地方吗？
