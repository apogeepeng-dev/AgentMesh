# Phase 07 模块详解（dev-mentor 讲解）

> 带徒弟模式：Phase 6 让 Agent"睁开眼"，Phase 7 让它"提起画笔"——能生成图，还能自检（生成→评分→返工）。
> 核心一句话：**Provider 抽象负责"怎么画"，Critic 负责"画得行不行"，refine 循环负责"不行就重画，但有上限"。**

---

## 0. 与前一阶段的承接（承上）

Phase 6 实现了 `ImageOperator.observe`（看图），但 `execute` 是占位——能看不能画。Phase 5 有工具、Phase 4 有 LangGraph 的 refine 骨架，但都还是 mock。

Phase 7 补上"画"和"评"两块，把「生成 → 评分 → 返工」这个闭环真正跑通。它没发明新架构，只是把前面的三块拼起来：**Provider 抽象（依赖倒置）+ Critic 结构化输出（VLM）+ refine 循环（Phase 4 思想）**。

---

## 1. `ImageProvider`：画图的后端抽象（§13）

### 是什么 / 用来干什么
生成图片有很多种后端：ComfyUI（本地工作流）、diffusers（Python 库）、云端 API。`ImageProvider` 把它们统一成一个接口：

```python
class ImageProvider(ABC):
    async def generate(self, prompt: str) -> bytes: ...
```

### 类比
`ImageProvider` = "画笔供应商"接口。你可以用**马克笔（ComfyUI）**、**水彩（diffusers）**或**打印店（云端 API）**，但对"画画的人"（ImageOperator）来说，都是"你给我一句话，我还你一张图"。

**换后端 = 换一个 Provider 实现**，ImageOperator、ImageAgent、CriticAgent 全部零改动。这是依赖倒置在"生成"这一侧的又一次兑现。

### 技术栈在这里发挥的作用
- **ComfyUI（Phase 12 接）**：本地图像生成工作流引擎，通过 HTTP API + workflow JSON 调用。它为什么值得单独抽象？因为它和 diffusers/云端 API 的调用方式完全不同，**抽象层让"换引擎"不影响业务**。

---

## 2. `ImageOperator` 有状态了：生成 → 观察（§10.2/§13）

### 关键设计：`observe` 优先返回刚生成的图
```python
class ImageOperator(Operator):
    async def execute(self, action):
        if action.type == "generate_image" and self._provider:
            self._generated = await self._provider.generate(prompt)  # ① 画，存起来

    async def observe(self):
        if self._generated is not None:
            return Observation(type="screenshot", content=data_url(self._generated))  # ② 优先给刚画的图
        ...  # 否则给初始图片/文件
```

**为什么这个"状态"很重要？** 因为 Agent 循环是"观察→思考→行动"。Image Agent 行动（`generate_image`）之后，下一轮观察到的应该就是**自己刚画的那张图**。没有这个状态，Agent 永远看不到自己的作品。

**类比**：画家在画布上画完（execute），退后一步看画（observe）——他看到的不是空白画布，而是自己刚画的画。画布（`_generated`）就是那个有状态的东西。

---

## 3. `ImageAgent`：两步循环（§7.1）

### 关键理解：为什么 Image Agent 需要两步？
Agent 循环一次只能做一个决定。Image Agent 的完整任务需要两个决定：

```
第 1 步：模型输出 generate_image 动作 {prompt:"一只猫"} → 生成图片
第 2 步：模型输出 finished → 结束
```

所以 mock 模型要返回**两个响应**（先 generate_image 动作，再 finished）。这体现了 Phase 2 主循环的"动作 → 环境变化 → 再观察 → 再决定"——动作之后环境变了（画布上有了图），下一轮模型基于新环境做决定。

### 关键代码
```python
def build_image_agent(model, client, provider):
    return Agent(..., operator=ImageOperator(provider=provider), ...)
```

注意：**Agent 类还是一行没改**。Image Agent = Agent + ImageOperator(provider)。和 Vision Agent 一样，只是注入的 Operator 不同。

---

## 4. `CriticAgent` + `CriticResult`：VLM 打分（§13）

### 是什么 / 用来干什么
Critic 观察生成图，输出结构化结论 `{passed, score, suggestions}`——通过没通过、打几分、怎么改。这是"图像生成自检"闭环的裁判。

### 关键代码：结构化输出
```python
@dataclass
class CriticResult:
    passed: bool
    score: float
    suggestions: str = ""

def parse_critic_result(answer: str) -> CriticResult:
    data = json.loads(answer)  # VLM 的最终回答是 JSON 字符串
    return CriticResult(passed=..., score=..., suggestions=...)
```

**为什么 VLM 输出 JSON 而不是自然语言？** 因为 Critic 的结论要**驱动循环**（`passed` 决定是继续 refine 还是结束）。如果 VLM 输出"我觉得这张图还行，就是颜色有点暗"，程序得费劲去解析"还行"到底算不算通过。JSON 让结论**机器可读**。

**类比**：让裁判举牌子。不举"红牌/绿牌"（JSON 的 `passed`），而是写一篇小作文——程序没法判断。结构化输出 = 裁判举牌，简单明确。

### 解析失败的兜底：按"未通过"
```python
except json.JSONDecodeError:
    return CriticResult(passed=False, score=0.0)
```
审不出结论 → 保守判"未通过" → 触发 refine。即使这样，refine 有上限（Phase 4 的 `MAX_REFINE_ROUNDS`），不会死循环。**每个"兜底"都要配一个"上限"，否则兜底可能变成新的坑。**

---

## 5. refine 闭环：生成 → 评分 → 返工（§13/§21.1）

### 是什么 / 用来干什么
把 ImageAgent + CriticAgent 串成一个循环：

```python
while not passed and refine <= max_refine:
    image = generate(...)          # 生成
    result = evaluate(image, ...)  # 评分
    passed = result.passed
    if not passed:
        refine += 1                # 未通过 → 返工计数 +1
```

### 为什么必须设上限？（Phase 4 讲过，这里再强调一次）
如果 Critic 永远说"不行"，这个循环就死循环了。`max_refine` 是刹车。**循环必须配上限**，这是写任何"重试/返工"逻辑的第一原则。

### 与 Phase 4 的关系
Phase 4 的 LangGraph 图里已经有 `critic_route` + `MAX_REFINE_ROUNDS` 的 refine 骨架，但节点是 mock。Phase 7 把 ImageAgent/CriticAgent 做真了，refine 语义和 Phase 4 完全一致——**同一个思想，先在图里（Phase 4），再在真实 Agent 里（Phase 7）落地**。

---

## 6. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant IA as Image Agent
    participant IO as ImageOperator
    participant P as ImageProvider
    participant CA as Critic Agent
    participant V as VLM

    IA->>IA: 模型输出 generate_image(prompt)
    IA->>IO: execute(generate_image)
    IO->>P: generate(prompt)
    P-->>IO: 图片字节
    Note over IO: 存入 _generated
    IA->>IO: observe() → 生成的图
    CA->>V: 观察图，输出 {passed, score, suggestions}
    V-->>CA: 结构化结论
    alt passed=false 且未超限
        CA-->>IA: 返工（带 suggestions）
    else
        CA-->>CA: 结束
    end
```

---

## 7. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| `ImageProvider` 抽象 | 依赖倒置 / 策略模式 | Phase 12 接 ComfyUI |
| 有状态的 ImageOperator | 状态管理 | Phase 10 BrowserOperator 同样有状态 |
| VLM 结构化输出（JSON） | 受约束输出 / 工具调用 | Phase 8 RAG 检索结果结构化 |
| refine + 上限 | 重试/熔断 | Phase 4/9 全程复用 |
| 两步循环（动作→finished） | 多步任务规划 | Phase 8 多步 RAG 检索 |

---

## 8. 当前不足（启下）

1. **真实 ComfyUI 没接**：`ImageProvider` 还是 mock。→ Phase 12 Docker 接真实生成。
2. **refine 没进 LangGraph 图**：独立循环 ≠ 图节点。图像字节穿透 state 的接线后置。→ Phase 8/9。
3. **没有记忆、没有知识库**：Agent 每次从零开始，不能"记住偏好"、"检索文档"。→ **Phase 8 Memory + RAG**。
4. **Critic 是 mock VLM**：真实评分待配模型。

## 下一步建议

1. **亲手改 Provider**：在 `test_refine_loop.py` 里把 `MockImageProvider` 换成"每次都返回不同字节"的实现，看 Critic 能不能区分两次生成——体会"生成结果影响评分"。
2. **读 `test_refine_loop.py` 的两个用例**：一个"一次 refine 通过"，一个"永远拒绝直到上限"——这是闭环的两种边界，可执行规格。
3. **进入 Phase 8**：接 RAG，让 Agent 能"查文档"。

有什么不明白的地方吗？
