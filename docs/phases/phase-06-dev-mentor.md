# Phase 06 模块详解（dev-mentor 讲解）

> 带徒弟模式：前五阶段 Agent 都"只读文字"——给它一段文字，它回一段文字。
> Phase 6 让它"睁开眼睛"：**能看图、能 OCR**。核心一句话：**图片 → data URL → image content → VLM 输出**。

---

## 0. 与前一阶段的承接（承上）

Phase 2 就埋了伏笔：`ImageContentPart`/`ContentPart` 契约（model/base.py），`MessageHistory` 也已经会"把 screenshot 事件转成 image content"。但那时是"有锅没米"——有处理图片的代码，没有真实图片来源，也没有 Agent 用得上。

Phase 6 只做一件事：**把米下锅**。补上"图片字节 → data URL"这一环，用一个 `ImageOperator` 提供真实图片，再用一个 `VisionAgent` 工厂把它接进 Agent，跑通"图片输入 → VLM 输出"。

---

## 1. 多模态是什么：一条消息里既有文字又有图

### 是什么 / 用来干什么
以前发给模型的消息是 `{"role":"user","content":"你好"}`（纯文本）。多模态消息的 `content` 变成一个**列表**，可以同时塞文字块和图片块：

```json
{
  "role": "user",
  "content": [
    {"type": "text", "text": "这张图里有什么文字？"},
    {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBOR..."}}
  ]
}
```

### 关键：图片怎么塞进 JSON？—— base64 data URL
JSON 不能直接放二进制图片，所以要把图片字节**base64 编码成字符串**，再拼成 `data:image/png;base64,<编码>` 这样的 URL。这就是 `image_bytes_to_data_url` 干的活。

**类比**：base64 就像把"一箱货物（图片字节）"装进"集装箱（字符串）"，集装箱才能上"货运列车（JSON/HTTP）"。`data:` 前缀告诉对方"这节车厢里装的是图片"。

### 关键代码
```python
def image_bytes_to_data_url(image_bytes, mime="image/jpeg"):
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime};base64,{encoded}"
```
三行：编码 → 转字符串 → 拼前缀。这就是"多模态"最底层的基石。

---

## 2. `ImageOperator`：Agent 的"眼睛"（§10.2）

### 是什么 / 用来干什么
`Operator` 是 Agent 的"手和眼"（Phase 2 契约）。`ImageOperator` 是它的一个实现：`observe()` 返回一张图（截图），让 Agent"看见"。

### 关键代码 + 数据流（这是重点）

```python
class ImageOperator(Operator):
    async def observe(self):
        return Observation(
            type="screenshot",
            content=image_bytes_to_data_url(self._image_bytes, mime="image/png"),
        )
```

**为什么返回 `type="screenshot"` 而不是 `type="image"`？** 因为 Phase 2.5 的 `MessageHistory` 已经写好了：看到 `type="screenshot"` 的 `ENVIRONMENT_INPUT` 事件，就把它转成 image content。所以这里**只要产出一个 screenshot Observation，剩下的（消息重建）Phase 2 已经替我们做了**。

**类比**：`ImageOperator` 是"眼睛"，`MessageHistory` 是"把看到的东西转述给模型听的嘴"。眼睛负责"看到图"，嘴负责"告诉模型图长什么样"。两者解耦——眼睛换了（换个截图方式），嘴不用改。

### `execute` 为什么是占位？
`observe` 是"看图"，`execute` 是"生成/编辑图"。生成图要接 ComfyUI（§13），那是 Phase 7 的事。所以 Phase 6 只实现"看"，"画"留个占位方法——**先把能做的做扎实，不能做的留契约**。

---

## 3. `VisionAgent` 工厂：把眼睛装上（§7.1）

### 是什么 / 用来干什么
"Vision Agent" 不是什么新类，就是**一个配了 ImageOperator + VLM 模型的普通 Agent**。工厂函数把它组装出来：

```python
def build_vision_agent(model, client, image_bytes, instructions):
    return Agent(
        instructions=instructions,
        model=model,                 # VLM 模型（qwen-vl-max / glm-4v）
        client=client,               # OpenAI 兼容客户端
        operator=ImageOperator(image_bytes=image_bytes),  # 眼睛
        ...
    )
```

### 关键洞察：Agent 类一行没改
Vision Agent 用的还是 Phase 2 那个 `Agent` 类。区别只是**注入的 Operator 不同**（NoopOperator → ImageOperator）和**模型不同**（文本模型 → VLM）。

**这就是依赖注入的威力**：Phase 2 设计的"Agent 依赖抽象 Operator"，现在直接兑现——换个 Operator，Agent 就从"空谈"变成"能看图"，**核心循环一行没改**。这是你面试时最能体现架构功底的点。

### 数据流（图片怎么从字节跑到模型）

```mermaid
sequenceDiagram
    participant IO as ImageOperator
    participant A as Agent
    participant MH as MessageHistory
    participant V as VLM 模型

    A->>IO: observe()
    IO-->>A: Observation(screenshot, data URL)
    A->>A: 发 ENVIRONMENT_INPUT 事件
    A->>MH: 重建消息
    MH-->>A: user 消息（含 image_url content）
    A->>V: chat(messages)
    V-->>A: 答案（如 OCR 结果）
```

### 技术栈在这里发挥的作用
- **base64**：二进制→字符串，多模态消息的编码基础。
- **VLM（视觉语言模型）**：qwen-vl-max、glm-4v、gpt-4o 等。它们和普通 LLM 用**同一个 OpenAI 兼容接口**（§19.2），只是消息里能带图片。所以我们的 `OpenAICompatibleClient`（Phase 3）**不用改**就能调 VLM——换模型 = 换 `base_url` + `model_id`，多模态能力免费获得。

---

## 4. 完整数据流向（端到端）

```
图片字节 → image_bytes_to_data_url → data URL
        → ImageOperator.observe → Observation(screenshot)
        → Agent 循环 → ENVIRONMENT_INPUT 事件
        → MessageHistory → user 消息(含 image_url)
        → OpenAICompatibleClient → VLM /chat/completions
        → 答案 → FINAL_ANSWER
```

---

## 5. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| base64 data URL | 多模态消息编码 | Phase 7 生成图后喂 Critic 评分 |
| ImageOperator.observe | 依赖注入（换 Operator 换能力） | Phase 10 Browser/Computer Operator |
| VisionAgent 工厂 | 工厂模式 | Phase 7 Image/Critic Agent 工厂 |
| 复用 MessageHistory 截图管线 | 单一事实来源 + 契约复用 | Phase 7/8 全程复用 |

---

## 6. 当前不足（启下）

1. **只能看不能画**：`ImageOperator.execute` 是占位，没有图像生成。→ **Phase 7 ComfyUI 生成闭环**。
2. **Vision Agent 没进图**：Phase 4 的 `vision` 节点还是 mock。→ 后续把 `build_vision_agent` 接进 LangGraph。
3. **OCR 是 mock 证明**：真实 OCR 要配 VLM 的 base_url/key。→ 配真实模型验证。
4. **browser/filesystem MCP server 未做**。→ Phase 7/8。

## 下一步建议

1. **亲手改图片**：在 `tests/test_vision_agent.py` 里把 `image_bytes` 换成一张真实 PNG 的字节，看 data URL 是否变长、VLM 是否收到——体会"字节→URL"的真实链路。
2. **跑一下真实 VLM**（可选）：`.env` 配 `QWEN_API_KEY`，把 `model_id` 换成 `qwen-vl-max`，传一张真图看 OCR 效果——把 mock 换成真模型。
3. **进入 Phase 7**：接 ComfyUI，让 Agent 从"能看"到"能画"。

有什么不明白的地方吗？
