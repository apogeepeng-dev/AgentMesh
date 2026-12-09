---
name: knowledge-research
description: 检索企业知识库，给出带文档与章节出处的回答
allowed-tools:
  - knowledge_search
---

# Knowledge research

当用户询问事实、数据、政策、流程、制度类问题时，按以下步骤执行：

1. 先调用 `knowledge_search`，用用户问题中的关键实体/术语检索；
2. 如果第一次结果不相关，换一种说法再检索一次（不要重复同一个 query）；
3. **只依据检索结果**作答；结果里没有的信息，明确说「知识库中未找到」，不要编造；
4. 答案中标注引用来源，格式如 `《文档名》 › 章节（p.页码）`；
5. 如果多个来源冲突，指出冲突并说明你采用的依据。
