# Phase 07 总结

> Image Generation + Critic：让 Agent 从"能看"到"能画"，并闭环自检——生成图 → Critic 评分 → 自动 refine。

## 与前一阶段的承接（承上）

- Phase 6 让模型"能看图"（image content + `ImageOperator.observe`），但 `ImageOperator.execute` 是**占位**——只能看，不能画。
- Phase 5 有了工具（MCP），Phase 4 有了编排（LangGraph 图 + critic_route refine 骨架），但 `image`/`critic` 节点都是 mock。
- **本阶段**填上"能画"：① `ImageProvider` 抽象（生成后端）+ `ImageOperator.execute` 生成图片；② `ImageAgent`（Prompt 生成 → generate_image 动作）；③ `CriticAgent`（VLM 输出 `{score, passed, suggestions}`）；④ 集成测试证明「生成图 → Critic 评分 → 自动 refine → 上限」。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `operators/image_provider.py` | `ImageProvider` 抽象（ComfyUI/diffusers/云端 都实现它） |
| `agents/image.py` | `build_image_agent`（Agent + ImageOperator(provider)） |
| `agents/critic.py` | `CriticResult` + `parse_critic_result` + `build_critic_agent`（VLM 评分） |

### 修改文件

- `operators/image.py`：`ImageOperator.execute` 填 `generate_image` 实现 + `generated_image` 访问器
- `operators/__init__.py`：导出 `ImageProvider`
- `agents/__init__.py`：统一导出三个 Agent 工厂

### 关键接口 / 类

- `ImageProvider(ABC).generate(prompt) -> bytes`
- `ImageOperator(provider=...).execute(generate_image)` → 生成并存入 `generated_image`
- `build_image_agent(model, client, provider) -> Agent`
- `CriticResult(passed, score, suggestions)` + `parse_critic_result(answer)`
- `build_critic_agent(model, client, image_bytes) -> Agent`

### 关键设计决策

1. **Provider 抽象（§13）**：`ImageProvider` 抽象生成后端，ComfyUI/diffusers/云端只换实现，`ImageOperator` 无感知——又是依赖倒置。
2. **ImageOperator 是有状态的**：`execute(generate_image)` 把生成结果存入 `_generated`，`observe()` **优先返回刚生成的图**——所以 Critic Agent 能"看到"Image Agent 刚画的图（通过共享 provider 的字节）。
3. **Image Agent 是两步循环**：模型先输出 `generate_image` 动作（带 prompt），`operator.execute` 生成；下一轮模型输出 `finished`。这是 Phase 2 主循环"动作→环境→再观察"的自然延展。
4. **Critic 结构化输出**：VLM 的最终回答是 JSON `{passed, score, suggestions}`，`parse_critic_result` 解析；解析失败按"未通过"保守兜底（靠 refine 上限兜底）。
5. **refine 闭环复用 Phase 4 思想**：生成→评分→未通过→重生成（带上限），与 Phase 4 的 `critic_route`/`MAX_REFINE_ROUNDS` 同一套语义，证明"闭环自检"成立。

### 说明（诚实记录的范围取舍）

- **ComfyUIProvider（真实）未做**：仍是 mock Provider，真实 ComfyUI 需 HTTP API + workflow JSON（§13），后置到 Phase 12 Docker 或真实部署时。
- **refine 是独立测试**：写的是独立循环测试，**未接进 Phase 4 的 LangGraph 图**——图像字节穿透 WorkflowState 的接线后置（Phase 8/9 一并做）。
- **Critic 是 mock VLM**：真实评分需配 `qwen-vl-max`/`gpt-4o`。
- `edit_image` 动作仍是占位（只实现了 `generate_image`）。

## 验证结果

- pytest：`101 passed` ✅（新增 8：provider 2 + image_agent 1 + critic 3 + refine_loop 2）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 59 source files` ✅
- git：P7.1–P7.4 共 4 个 commit（`e1d3e93`→`c4c5965`）✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  IA[Image Agent] -->|generate_image 动作| IO[ImageOperator]
  IO --> P[ImageProvider]
  P -->|图片字节| IO
  IO -->|generated_image| CA[Critic Agent]
  CA -->|VLM 评分| R{passed?}
  R -->|"否, 未超限"| IA
  R -->|"是 / 超限"| Done[完成]
```

## 当前不足（启下）

1. **真实 ComfyUI 未接**：`ImageProvider` 只有 mock，真实生成后置。→ Phase 12。
2. **refine 未进 LangGraph 图**：独立循环 ≠ 图节点。图像字节穿透 state 的接线后置。→ Phase 8/9。
3. **无记忆/无知识库**：Agent 每次从零开始，不能"记住"、"检索文档"。→ **Phase 8 Memory + RAG**。
4. **Critic 是 mock VLM**：真实评分待配模型。

## 下一步

- Phase 8：Memory + RAG（loader/splitter/embedder/retriever + 向量存储 + 短期/长期记忆）。
- 前置依赖：✅ Phase 7 已就绪（生成闭环跑通；MCP 工具接入机制 Phase 5 已备，供 RAG 以 `knowledge_search` 工具暴露）。
