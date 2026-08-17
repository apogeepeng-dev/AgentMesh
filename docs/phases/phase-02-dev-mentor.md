# Phase 02 模块详解（dev-mentor 讲解）

> 带徒弟模式：Phase 2 是整个 AgentMesh 的**心脏**——一个自研的 Agent 执行内核。
> 你不需要先背代码，只需要先记住一句话：
> **Agent 的本质是一个循环：看环境（Observe）→ 想（Think）→ 动手（Act）→ 重复，直到"干完了"（Finish）。**
> 下面每个模块都在为这个循环服务。

---

## 0. Phase 2 全景（先看地图）

```
📦 runtime/（执行内核）
├── event/    事件流          —— 记录"刚才发生了什么"（单一事实来源）
├── tool/     工具            —— Agent 能调用的"函数"（注册表 + 三策略引擎）
├── memory/   记忆/上下文      —— 把事件重建成给模型看的消息 + 文件引用展开
├── model/    模型            —— 模型配置 + 客户端契约（换模型只换实现）
├── operator/ 环境            —— Agent 的"手和眼"（观察环境 + 执行动作）
├── action/   动作解析         —— 把模型输出翻译成 Action
└── core/     执行内核         —— 状态机 + 把上面所有东西组装起来的 Agent 主循环
```

💡 **核心设计思想**：`runtime/` 只依赖**抽象接口**（`Operator`、`ModelClient`、`ToolCallEngine`），具体实现从外面注入。
所以测试能 100% 用 mock 模型/环境跑通完整循环——**这本身就在证明"换真实模型 = 换一个 client 实现，别的都不用动"。**

---

## 1. 契约层：四个纯抽象（P2.1）

### 是什么 / 用来干什么
`event/events.py`、`tool/base.py`、`operator/base.py`、`model/base.py` 这四个文件里**只有数据结构和抽象方法签名，没有一行业务逻辑**。它们是"接口合同"：所有人照着合同写，谁也不能擅自改。

### 类比
契约层就像**盖楼前的施工图纸 + 材料规格书**。图纸上写"门宽 90cm"，木工（实现）就必须做 90cm 的门，泥瓦匠（另一个实现）也按 90cm 留门洞。图纸先行，两边才能各自干活、最后严丝合缝。如果各自凭感觉做，最后门装不进洞，返工成本巨大。

### 四个文件各是什么
| 文件 | 契约内容 | 作用 |
|---|---|---|
| `event/events.py` | `EventType`（17 种）+ `BaseEvent` | 定义"有哪些事件、事件长什么样" |
| `tool/base.py` | `Tool` / `ToolCall` / `ToolResult` | 定义"工具、工具调用、工具结果" |
| `operator/base.py` | `Operator` / `Action` / `Observation` | 定义"环境怎么观察、动作怎么执行" |
| `model/base.py` | `AgentModel` / `ContentPart` | 定义"模型配置、多模态内容" |

### 关键设计：`ToolCall`/`ToolResult` 为什么放在 `tool/` 而不是 `event/`？
初看会觉得"工具调用结果"也是一种事件，放 `events.py` 挺合理。但这里有个**依赖方向**的讲究：

```
❌ 如果 ToolCall 在 event/events.py：
   tool/ 要用 ToolCall → tool/ 依赖 event/
   event/ 又要记录 TOOL_RESULT 事件 → event/ 可能反过来引用 tool/
   → 循环依赖，越写越乱

✅ 现在：
   ToolCall/ToolResult 在 tool/base.py（纯数据，谁都能用）
   event/ 只记录 EventType.TOOL_RESULT 这个"类型枚举" + 数据的字典
   → 依赖方向单向：core → {tool, event, memory, model, operator}
```

**这是"抽象先行"的第一步，也是最容易被跳过的坑。** 很多人图快直接开写实现，写到一半发现 A 依赖 B、B 又依赖 A，只能推倒重来。

### 技术栈在这里发挥的作用
- **`StrEnum`**：`EventType` 用 `StrEnum` 而不是 `class X(str, Enum)`。区别：`StrEnum` 的成员**就是字符串本身**（`EventType.TOOL_RESULT == "tool_result"` 为真），序列化/比较都不用再 `.value`。
- **`@dataclass` + pydantic `BaseModel`**：纯数据结构。`Tool` 用 `@dataclass`（轻量、无需校验），`ToolCall`/`ToolResult` 用 `BaseModel`（需要默认值 + 序列化 + 校验）。

---

## 2. 事件流 `EventStreamProcessor`（P2.2）—— 单一事实来源

### 是什么 / 用来干什么
Agent 运行期间发生的**每一件事**（开始、用户消息、模型回复、工具调用、工具结果、截图、最终答案…）都被压成一条 `BaseEvent`，按顺序存进事件流。任何想知道"刚才发生了什么"的人（UI、记忆、成本核算、日志），都从这里读。

### 类比
事件流 = **飞机上的黑匣子 + 现场直播**二合一。黑匣子（`get_events`）让你事后回放；直播（`subscribe`）让你实时监听某类事件。而且它**只追加、不篡改**，所以谁读到的都是一致的历史。

### 关键设计：为什么"事件流是单一事实来源"？
如果没有事件流，你会看到一堆互相通知的对象：UI 存一份状态、记忆存一份、成本模块又算一份，改一个忘了同步另两个，bug 就来了。事件流把"发生了什么"变成**一份权威记录**，所有人都订阅它，而不是各自维护副本。

### 关键代码

```python
class EventStreamProcessor:
    def create_event(self, event_type, data) -> BaseEvent:  # 追加一条事件 + 广播给订阅者
    def get_events_by_type(self, event_type) -> list[BaseEvent]
    def subscribe(self, listener) -> Unsubscribe            # 监听全部
    def subscribe_to_types(self, types, listener) -> Unsubscribe  # 监听某几类
    def subscribe_to_streaming_events(self, listener) -> Unsubscribe  # 只监听 4 种流式事件
```

- `subscribe` 返回一个 `Unsubscribe` 函数：调用它就能取消订阅。**类比**：订阅杂志送一张"退订卡"，不想看了寄回去。避免监听器泄漏（对象销毁了还在被调用）。

### 技术栈在这里发挥的作用
- 纯 Python，**不依赖消息队列**。单进程内用回调列表（`list[Listener]`）就够了。等 Phase 12 要多进程/多实例部署时，才会把事件流换成 Redis Pub/Sub 或队列——**那时接口不变，只换存储介质**，这正是"单一事实来源"抽象带来的好处。

---

## 3. `ToolManager`（P2.3）—— 工具注册表

### 是什么 / 用来干什么
一个"工具清单 + 执行器"。`add_tool` 把工具登记进去，`execute(tool_call)` 按工具名找到函数、传入参数、执行、返回结果。

### 关键设计：`execute` **永不抛异常**
工具执行可能出错（网络断了、参数错了、代码 bug）。`ToolManager.execute` 把异常**捕获进 `ToolResult.error`** 而不是让异常一路炸穿整个 Agent 循环。

**类比**：餐厅传菜员端菜时摔了一跤，不能把整个餐厅炸了——他得回来报告"这道菜摔了（error）"，让后厨决定重做还是换菜。Agent 也一样：工具挂了，模型要看到"这个工具出错了"，才能调整策略，而不是整个任务崩掉。

```python
async def execute(self, tool_call) -> ToolResult:
    try:
        result = await tool.function(**tool_call.arguments)
        return ToolResult(tool_call_id=..., name=..., result=result)
    except Exception as exc:
        return ToolResult(tool_call_id=..., name=..., error=str(exc))  # 兜底
```

- `add_tool` 遇到**重名工具直接抛 `ValueError`**：防止两个工具悄悄覆盖，这是"尽早失败"原则。

---

## 4. `ToolCallEngine` 三策略（P2.4）—— 策略模式

### 是什么 / 用来干什么
不是所有模型都支持 function calling（有些国产/小模型不支持）。`ToolCallEngine` 把"怎么让模型调用工具"这件事抽象成**三种策略**，用工厂 `create_tool_call_engine(engine_type)` 按需选择。

### 三种策略（取舍）
| 策略 | 做法 | 适用 | 代价 |
|---|---|---|---|
| `native` | 走 OpenAI function calling（工具列表 + `tool_calls` 字段） | 支持 function calling 的模型 | 模型必须支持 |
| `prompt_engineering` | 把工具说明写进 system prompt，让模型输出 `<tool_calls>...</tool_calls>` | 只支持纯文本的模型 | 要手动解析标记，易出错 |
| `structured_outputs` | 用 `response_format: json_object` 强制 JSON 输出 | 支持 JSON mode 的模型 | 一次只能表达一个工具调用 |

### 类比
三种策略 = 三种"点餐方式"：
- native = 有扫码点餐系统（结构化下单）；
- prompt = 没系统，服务员口头转述"你要 A、B、C 对吗？"；
- structured = 给你一张固定格式的点菜单（只填一项）。

都能点成菜，只是"传话"的严谨程度不同。我们根据餐厅（模型）有什么设备（能力）来选。

### 关键接口（抽象基类）

```python
class ToolCallEngine(ABC):
    def prepare_prompt(self, instructions, tools) -> str              # 造 system prompt
    def prepare_request(self, messages, tools, params) -> dict        # 造请求体
    def parse_model_response(self, response) -> ParsedModelResponse   # 解析响应 → 统一结构
    def build_historical_assistant_message(self, parsed) -> dict      # 助手消息入历史
    def build_historical_tool_result_messages(self, results) -> list  # 工具结果入历史
```

**核心价值**：`Agent` 主循环只对着 `ToolCallEngine` 这个抽象写，**完全不知道**背后是哪种策略。`parse_model_response` 返回统一的 `ParsedModelResponse`（`content` + `tool_calls`），把三种策略的差异**挡在接口后面**。

### 技术栈在这里发挥的作用
- **策略模式**（设计模式）：把"算法"（怎么让模型调工具）和"使用"（Agent 主循环）解耦。换策略 = 工厂传个不同参数，主循环一行不改。

---

## 5. `MessageHistory`（P2.5）—— 事件 → 消息重建

### 是什么 / 用来干什么
模型是无状态的——它只看你这次喂给它的 `messages` 列表。但 Agent 是有状态的（跑了 N 步）。`MessageHistory` 负责把事件流**重建成**模型能看懂的对话历史（system / user / assistant / tool 四类消息）。

### 类比
模型 = 一个**每次见面都失忆的顾问**。你每问一句，都得把"我们之前聊了什么、你上次让我做了什么、结果怎样"重新讲一遍。`MessageHistory` 就是那个"每次帮你复述前情提要的助理"。

### 关键设计：截图上限 `max_images_count=5`
多模态 Agent 每步都会往历史里塞一张截图（很占 token）。历史越长，截图越多，成本爆炸。所以只保留**最近 5 张**截图，更早的截图省略。

**类比**：给失忆顾问复述时，你不会把每一张历史截图都重新打印一遍——只打印最近几张，更早的用文字概括即可。

### 事件 → 消息的映射（约定）
| 事件 | 变成的消息 |
|---|---|
| `USER_MESSAGE` | `{"role": "user", "content": ...}` |
| `ASSISTANT_MESSAGE` | `{"role": "assistant", ...}`（含 `tool_calls` 或文本） |
| `TOOL_RESULT` | `{"role": "tool", "content": ...}`（native）或 `user`（prompt） |
| `ENVIRONMENT_INPUT`(screenshot) | `{"role": "user", "content": [{"type": "image_url", ...}]}` |

注意：**`TOOL_RESULT` 变成 `tool` 还是 `user` 角色，取决于引擎策略**（native 用 `tool`，prompt/structured 用 `user`）。这就是为什么 `to_message_history` 要接收 `engine` 参数——它把"角色差异"委托给引擎，自己不硬编码。

---

## 6. `ContextEngineer`（P2.6）—— `@file`/`@dir` + 图片压缩

### 是什么 / 用来干什么
两件事：
1. 把用户输入里的 `@file:path` / `@dir:path` 展开成真实文件内容（让 Agent 能读本地文件）。
2. 把截图压缩成 webp（省 token）。

### 关键设计：路径穿越防护
用户可能写 `@file:../../etc/passwd` 想读工作目录之外的文件。`_safe_resolve` 用 `Path.is_relative_to` 检查解析后的路径**是否还在工作目录内**，越界就拒绝。

**类比**：图书馆管理员只让你在"允许借阅区"找书，你递来一张写有"去仓库拿"的条子（越界路径），管理员核对后直接拒绝。

```python
def _safe_resolve(self, raw_path):
    resolved = (self.workspace_dir / raw_path).resolve()
    if not resolved.is_relative_to(self.workspace_dir):
        return None          # 越界，拒绝
    return resolved
```

### 技术栈在这里发挥的作用
- **Pillow**：图片压缩/转格式的瑞士军刀。`Image.open` 读入 → `convert("RGB")` → `resize` 限宽 → `save(..., "WEBP")`。webp 同画质下比 png 小很多，直接把截图 token 成本打下来。

---

## 7. `ExecutionController`（P2.7）—— 状态机

### 是什么 / 用来干什么
管理一个 Agent 实例的**运行状态**，防止非法状态转换。比如：已经在跑了就不能再 `start`（防并发）；`abort` 之后不可逆。

### 状态机（类比红绿灯）
```
IDLE(待机) → EXECUTING(运行中) → FINISHED / ABORTED / ERROR（终态）
                 ├→ PAUSED(暂停) ⇄ EXECUTING
                 └→ APPROVAL_PENDING(等审批) → 回到 EXECUTING
```

**类比**：绿灯(EXECUTING) 只能从红灯(IDLE) 变过来；已经在绿灯时再喊"变绿灯"是非法操作（`start` 抛 `RuntimeError`）。有些状态是"单向门"——`ABORTED` 之后进不去 `FINISHED`，就像刹车踩死不能再继续开。

### 关键设计：为什么用状态机而不是一个 bool `is_running`？
bool 只能表达"在跑/没跑"两种状态，但 Agent 有 7 种状态（还要暂停、等审批）。用 bool 就得堆一堆 `is_paused`、`is_approval_pending` 标志位，组合起来容易漏。**显式状态机**把"合法状态 + 合法转换"写死在代码里，非法操作当场报错，是"尽早失败"的又一体现。

---

## 8. `Agent` 主循环（P2.8）—— 组装一切

### 是什么 / 用来干什么
把前面所有模块**接线**：模型客户端、工具注册表、执行环境、事件流，组装成一个能跑完整循环的 `Agent`。这是 Phase 2 的"验收大考"。

### 关键代码：主循环（Observe → Think → Act）

```python
async def run(self, user_message: str) -> str:
    self.controller.start()
    self.event_stream.create_event(EventType.AGENT_RUN_START)
    self.event_stream.create_event(EventType.USER_MESSAGE, {"content": user_message})

    final_answer = ""
    for _ in range(self.max_iterations):              # 防止死循环的上限
        if self.controller.is_aborted:
            break
        observation = await self.operator.observe()   # ① Observe：看环境
        self.event_stream.create_event(EventType.ENVIRONMENT_INPUT, ...)

        parsed = await self._think()                  # ② Think：调模型
        if parsed.tool_calls:                          # ③ Act：有工具调用就执行工具
            await self._act_on_tools(parsed.tool_calls)
            continue
        action = parse_action(parsed.content)          # 没有工具调用 → 解析成动作
        if action.type == "finished":                  # 是 finished → 结束
            final_answer = action.inputs.get("answer", parsed.content)
            break
        await self.operator.execute(action)            # 否则执行环境动作
    self.controller.finish()
    self.event_stream.create_event(EventType.AGENT_RUN_END)
    return final_answer
```

### 三种"动手"方式（关键理解）
模型的一次输出可能对应三种"Act"：
1. **调工具**（`tool_calls` 非空）→ `ToolManager.execute` → 结果进历史 → 继续循环。
2. **GUI 动作**（解析出 `action_type != finished`）→ `operator.execute(action)` → 环境变化 → 继续循环。
3. **结束**（`finished`）→ 产出最终答案 → 跳出。

**类比**：就像你指挥一个机器人干活。机器人的"一步"可能是"查资料"（调工具）、"点按钮"（环境动作）、或"报告完成"（finished）。主循环就是"给它派活 → 看它干了什么 → 决定下一步"，直到它说"干完了"。

### `ModelClient` 契约 + `parse_action` 两个新组件
- `ModelClient`（`model/client.py`）：抽象类，只声明 `async def chat(request) -> dict`。Phase 3 的 `OpenAICompatibleClient` 实现它——**这就是"换模型"的插槽**。
- `parse_action`（`action/parser.py`）：把模型文本解析成 `Action`。纯文本（非 JSON）直接当 `finished` 的 answer——兼容那些不输出结构化 JSON 的模型。

### 技术栈在这里发挥的作用
- **asyncio（`async`/`await`）**：模型调用、工具执行、环境操作全是**异步 IO**。`await` 期间这个协程"让出"控制权，事件循环去跑别的任务。**类比**：服务员下了单不傻站着等菜，而是去招呼下一桌——单个服务员（单进程）能同时服务多桌（多个并发请求）。
- **依赖注入**：`Agent.__init__` 接收 `client`/`tool_manager`/`operator`，而不是自己 `new` 出来。测试注入 mock，生产注入真实实现，同一个 `Agent` 类两处复用。

---

## 9. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant U as 调用方
    participant A as Agent
    participant C as ExecutionController
    participant E as EventStreamProcessor
    participant O as Operator(环境)
    participant M as ModelClient
    participant T as ToolManager

    U->>A: run("帮我查一下")
    A->>C: start() (IDLE→EXECUTING)
    A->>E: AGENT_RUN_START / USER_MESSAGE
    loop 直到 finished 或达到上限
        A->>O: observe()
        O-->>A: Observation
        A->>E: ENVIRONMENT_INPUT
        A->>M: chat(重建的 messages)
        M-->>A: 响应
        A->>E: ASSISTANT_MESSAGE
        alt 有 tool_calls
            A->>T: execute(tool_call)
            T-->>A: ToolResult
            A->>E: TOOL_CALL / TOOL_RESULT
        else action_type == finished
            A->>E: FINAL_ANSWER
            A->>C: finish() (→FINISHED)
        else 其它动作
            A->>O: execute(action)
        end
    end
    A->>E: AGENT_RUN_END
    A-->>U: 最终回答
```

注意这条链里**事件流是横切的主干**——每一步都往 `E` 里写一笔，UI/记忆/成本将来都从 `E` 读，这就是"单一事实来源"落到实处的样子。

---

## 10. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| 契约层抽象 + 依赖注入 | 依赖倒置原则（SOLID 的 D） | Phase 3 `OpenAICompatibleClient` 实现 `ModelClient` |
| 事件流单一事实来源 | Event Sourcing / 事件溯源 | Phase 9 事件回放做 Trace |
| 策略模式（ToolCallEngine） | 策略模式 | Phase 5 MCP 工具接入可再加策略 |
| 状态机（ExecutionController） | 状态机 / 有限状态自动机 | Phase 3 任务级状态机（TaskStatus）复用同思路 |
| async/await | asyncio 事件循环 | Phase 3 SSE 流式输出 |
| `StrEnum` / `X \| Y` / `collections.abc` | Python 3.10+ 现代写法 | 全程沿用 |
| `Path.is_relative_to` | 路径安全 | Phase 8 文件上传同样要防穿越 |

---

## 11. 下一步建议

1. **亲手改一个工具试试**：在 `tests/test_agent_loop.py` 里给 `ToolManager` 加一个"加法"工具，写一条 mock 响应让它调 `add(1,2)`，看 `TOOL_RESULT` 事件里 result 是不是 `3`——亲身体会"工具调用 → 结果回传"这条链。
2. **读一遍 `test_agent_loop.py` 的 4 个用例**：它们分别覆盖了"工具调用 / GUI 动作 / 纯文本 finished / 迭代上限"，是主循环行为的**可执行规格**，比注释更准确。
3. **进入 Phase 3**：实现 `OpenAICompatibleClient`（填 `ModelClient` 的 `chat`），把 `Agent.run` 接到 FastAPI 的 REST + SSE 上。

有什么不明白的地方吗？
