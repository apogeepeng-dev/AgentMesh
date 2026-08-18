# Phase 06 总结

> Multimodal / VLM：让模型"能看图"——图片输入 → VLM 输出（视觉理解 / OCR）。

## 与前一阶段的承接（承上）

- Phase 2 已备好多模态契约 `ContentPart`/`ImageContentPart`，`MessageHistory` 也已支持把 screenshot 事件转成 image content——但**没有真实的图片来源**，也没有 Agent 用得上。
- Phase 5 让 Agent 能"动手"（MCP 工具），但模型仍是"文本盲"，只能读文字。
- **本阶段**补齐"看图"：① `image_bytes_to_data_url` 把图片字节变成 base64 data URL；② `ImageOperator.observe` 产出 screenshot Observation（data URL）；③ `build_vision_agent` 把它们接进 Agent，跑通"图片输入 → VLM 输出"。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `runtime/model/content.py` | `image_bytes_to_data_url` + `build_multimodal_user_message`（多模态消息构建） |
| `operators/image.py` | `ImageOperator`：observe 读图 → screenshot data URL；execute 占位（Phase 7 ComfyUI） |
| `agents/vision.py` | `build_vision_agent`：Agent + ImageOperator + VLM |

### 关键接口 / 类

- `image_bytes_to_data_url(image_bytes, mime) -> str`：字节 → `data:<mime>;base64,...`
- `build_multimodal_user_message(text, image_data_urls) -> dict`：文本 + 多图 user 消息
- `ImageOperator(image_path | image_bytes).observe() -> Observation(type="screenshot")`
- `build_vision_agent(model, client, image_bytes, instructions) -> Agent`

### 关键设计决策

1. **复用 Phase 2 的 screenshot→image content 管线**：`ImageOperator.observe` 返回 `type="screenshot"`，`MessageHistory`（Phase 2.5）已能把截图转成 OpenAI image content——本阶段只补"图片字节→data URL"这一环，不重造消息重建。
2. **ImageOperator 与生成解耦**：`observe`（看图）先落地，`execute`（生成/编辑图）留占位——生成接 ComfyUI 是 Phase 7 的事（§13）。
3. **Vision Agent 用工厂函数而非子类**：`Agent` 尚未设计 hook 供子类扩展，工厂函数（`build_vision_agent`）更简单、更贴"AgentFactory"（§18）的意图。
4. **mock VLM 证明 DoD**：集成测试断言 mock VLM 收到的消息里含 `image_url` 内容块——证明图片真的进了模型，而非只测了"返回了答案"。

### 说明（诚实记录的范围取舍）

- **范围调整**：BUILD_RULES 里 Phase 6 TODO 原列了"内置 MCP server 扩展（browser/filesystem）"，但 `PROJECT_PLAN.md` §22 Phase 6 只写"image content / Vision Agent / OCR / ImageOperator.observe"，**不含 MCP server**——故本阶段按 §22 收敛到多模态，browser/filesystem server 后置到 Phase 7/8。
- Vision Agent 是**独立工厂**，尚未接进 Phase 4 LangGraph 图的 `vision` 节点（那个节点仍是 mock）——后续接线。
- OCR 用 mock VLM 证明链路，真实 OCR 需配 `qwen-vl-max`/`glm-4v` 的 base_url + api_key。
- `ImageOperator.execute` 是占位，真正的图像生成在 Phase 7。

## 验证结果

- pytest：`93 passed` ✅（新增 6：content 2 + image_operator 3 + vision 1）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 56 source files` ✅
- git：P6.1–P6.3 共 3 个 commit（`c14f90c`→`e486ee3`）✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  Img[图片字节] --> IO[ImageOperator.observe]
  IO -->|"screenshot Observation(data URL)"| A[Agent 循环]
  A -->|ENVIRONMENT_INPUT 事件| MH[MessageHistory]
  MH -->|"image_url content"| VLM[VLM 模型]
  VLM -->|答案| A
  A -->|FINAL_ANSWER| Out[最终回答]
```

## 当前不足（启下）

1. **只能"看"不能"画"**：`ImageOperator.execute` 是占位，没有图像生成。→ **Phase 7 ComfyUI 生成**。
2. **Vision Agent 未进图**：Phase 4 的 `vision` 节点还是 mock，`build_vision_agent` 还没接进 LangGraph。→ 后续接线。
3. **OCR 是 mock**：真实 OCR 需 VLM + base_url/key。→ 配真实模型验证。
4. **browser/filesystem MCP server 未做**（§9.4）。→ Phase 7/8。

## 下一步

- Phase 7：Image Generation + Critic（ComfyUI Provider + Image Agent + Critic Agent VLM 评分 + refine 循环）。
- 前置依赖：✅ Phase 6 已就绪（图片→VLM 链路贯通；`ImageOperator` 已有 execute 占位待填）。
