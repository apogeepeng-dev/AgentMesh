# Phase 03 模块详解（dev-mentor 讲解）

> 带徒弟模式：Phase 2 造好了"发动机"（Runtime Agent），Phase 3 给这台发动机装上了"方向盘和仪表盘"（HTTP 接口 + SSE 流）。
> 核心一句话：**把 Agent 的一次运行包装成一个 HTTP 任务，让前端能"发起任务 + 实时看过程 + 断线后补看漏掉的部分"。**

---

## 0. Phase 3 全景（先看地图）

```
backend/app/
├── runtime/model/     OpenAI 兼容客户端（真实调模型）+ 解析器
├── dao/               数据访问层（Repository 模式，内存实现）
├── services/          AgentSession（会话包装器）+ AgentService（桥接）
├── api/               薄路由 + schema + 依赖注入
└── main.py            装配：注册路由
```

💡 **核心设计思想**：server 层（dao/services/api）与 Runtime 内核（runtime/）**严格分层**。这是 §3.3 最重要的边界——"单 Agent 怎么循环执行"归 Runtime，"怎么通过 HTTP 暴露、怎么存、怎么并发"归 server 层。两者只通过抽象接口（`ModelClient`、`Operator`、`DAOFactory`）对话。

---

## 1. OpenAI 兼容客户端 `OpenAICompatibleClient`（P3.1）

### 是什么 / 用来干什么
Phase 2 只定义了 `ModelClient` 这个**空契约**（`async chat(request) -> dict`），Phase 3 填上第一个真实实现：用 httpx 向任意 OpenAI 兼容端点发 `POST /chat/completions`。

### 类比
`ModelClient` = 插座标准（两孔/三孔的国标），`OpenAICompatibleClient` = 一个具体插座。你家的电器（Agent）只认"插座"这个接口，插哪个厂家的插座（DeepSeek/Qwen/OpenAI）都能通电，只要它符合国标（OpenAI 兼容协议）。

### 关键代码 + 为什么这么写

```python
class OpenAICompatibleClient(ModelClient):
    def __init__(self, base_url, api_key=None, timeout=60.0, transport=None):
        self.base_url = base_url.rstrip("/")          # 归一化：去掉尾部斜杠
        self._client = httpx.AsyncClient(transport=transport, timeout=timeout)

    async def chat(self, request: dict) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"   # 有 key 才带，兼容本地无鉴权模型
        resp = await self._client.post(f"{self.base_url}/chat/completions", json=request, headers=headers)
        resp.raise_for_status()                                   # 非 2xx 抛异常，让上层知道模型挂了
        return resp.json()
```

- `transport=None`：生产走真实网络，测试注入 `httpx.MockTransport`，**同一个类两处复用**（依赖注入的又一例）。
- `raise_for_status()`：模型 4xx/5xx 时立即失败，而不是拿一个错误 JSON 继续跑——"尽早失败"。

### 核心洞察：为什么"换模型"这么简单？
DeepSeek / Qwen / Moonshot / 智谱 GLM **都提供 OpenAI 兼容的 `/chat/completions`**，请求/响应格式几乎一致，只差三样：`base_url`、`model_id`、`api_key`。所以 `resolver.py` 里：

```python
def resolve_model(model_id, provider=None) -> AgentModel:
    # 从 DEFAULT_MODEL_PROVIDERS 找到 base_url，从环境变量找到 api_key
    # 拼出一个完整 AgentModel
```

**换模型 = 换 `base_url` + `model_id`，一行业务代码都不用改。** 这就是为什么我们不用各家私有 SDK——私有 SDK 意味着每家写一套适配，OpenAI 兼容协议意味着一个 client 通吃。

### 技术栈在这里发挥的作用
- **httpx**：Python 的异步 HTTP 客户端。选它而不是 `requests` 是因为 `requests` 是同步的——同步 IO 会阻塞整个事件循环，`async/await` 的优势全没了（§5 "IO 边界一律 async"）。

---

## 2. 仓储层 DAO（P3.2）—— Repository 模式

### 是什么 / 用来干什么
把"数据存哪、怎么查"这件事抽象成接口（`TaskRepository`/`SessionRepository`/`EventStore`），先给内存实现，将来换 PostgreSQL 只换实现。

### 类比
仓储 = **仓库管理员**。你（服务层）只跟管理员说"存这个任务""查 id=xxx 的任务"，至于管理员是把东西放进**铁柜（内存）**还是**大仓库（PostgreSQL）**，你不关心，也不该关心。换仓库只换管理员，不换你的工作流程。

### 关键设计：为什么接口是 `async`，即使内存实现不需要 await？
```python
class TaskRepository(ABC):
    @abstractmethod
    async def create(self, task: Task) -> Task: ...
```
内存实现里 `async def create` 里根本没 await。但接口保持 `async`，是因为**真正的 PostgreSQL 驱动（asyncpg）是异步的**。如果现在图省事写成同步接口，将来换 PG 时所有调用方都要改成 `await`——牵一发动全身。**接口朝"最贵、最真实"的实现对齐，而不是朝"最简单"的实现对齐。**

### EventStore 的 `seq`：为断线重连埋的伏笔
`StoredEvent.seq` 是每个任务独立的单调递增序号。它的唯一目的是：客户端断开重连后，拿着"我最后看到第 N 条"来问"给我 N 之后的"。这就是 §22 点名的 Phase 3 难点之一。

---

## 3. AgentService / AgentSession（P3.3）—— 会话包装器

### 是什么 / 用来干什么
`AgentService` 把 server 层的 `Task` 变成一次 Runtime Agent 运行；`AgentSession` 是"会话包装器"——它订阅 Agent 的事件流，把事件**一分为二**：durable 事件落库（供回放）、全部事件推进实时队列（供 SSE）。

### 关键边界：Agent 不持有 Session（§8.2）
这是本项目最容易被写错的地方。直觉上你会想"给 Agent 加个 session 字段"，但 tarko 的设计里 **`AgentSession` 在 server 层，`Agent` 完全不知道 Session 的存在**。为什么？

**类比**：发动机（Agent）不知道也没必要知道自己被装在哪辆车上（Session）。发动机只管"我转不转、输出多少马力"；"这辆车当前什么状态、跑了多久"是车身（server 层）的事。耦合了，发动机就没法换车（复用/测试都难）。

### 关键代码：同步→异步的桥接（本阶段的难点）
```python
async def _run(self):
    unsubscribe = self.agent.event_stream.subscribe(self._enqueue)  # ① 订阅（回调是同步的）
    drain = asyncio.create_task(self._drain())                       # ② 起一个"搬运"协程
    try:
        await self.agent.run(self.task.goal)                          # ③ 跑 Agent
    except Exception:
        pass                                                          # ④ 异常已在 controller 记了 ERROR
    finally:
        unsubscribe()
        await self._inbound.put(None)                                 # ⑤ 告诉搬运工"没货了"
        await drain                                                  # ⑥ 等搬运工把剩余事件刷完
        await self.task_repo.update_status(...)                       # ⑦ 落任务状态
        await self.queue.put(None)                                    # ⑧ 告诉 SSE"结束"

def _enqueue(self, event):                                            # 同步回调
    self._inbound.put_nowait(event)

async def _drain(self):                                               # 异步搬运
    while True:
        event = await self._inbound.get()
        if event is None: return
        ...  # durable 落库 + queue 推流
```

**为什么不能直接在回调里 `await` 落库？** 因为事件流的订阅回调是**同步函数**（`Callable[[BaseEvent], None]`），它被 `send_event` 同步调用。落库是异步 IO。同步函数里没法 `await`。所以用"同步回调 → `put_nowait` 进队列 → 异步 `_drain` 协程消费"来桥接。

**类比**：工厂流水线。质检员（同步回调）发现一个零件就扔进传送带（`put_nowait`，不阻塞）；另一头的打包工（`_drain` 协程）从传送带取货、慢慢打包（异步落库）。两者节奏解耦，质检员不会被慢吞吞的打包工拖住。

### 技术栈在这里发挥的作用
- **asyncio**：`create_task` 把 Agent 运行丢到后台（不阻塞 HTTP 响应），`Queue` 做线程/协程间解耦，`None` 做"结束信号"（哨兵值）。

---

## 4. API + SSE（P3.4）

### 是什么 / 用来干什么
用 FastAPI 暴露 REST + SSE 端点。REST 做"控制"（创建/运行任务），SSE 做"推流"（实时事件）。

### 为什么选 SSE 而不是 WebSocket？（§8.4）
| | SSE | WebSocket |
|---|---|---|
| 方向 | 单向（服务器→客户端） | 双向 |
| 复杂度 | 简单，就是 HTTP 长连接 | 要握手、要心跳、要协议 |
| 断线重连 | 天然支持（`Last-Event-ID` / 我们自建的 `after=`） | 要自己实现 |
| 适用 | Agent 事件流（单向） | 暂停/恢复等双向控制 |

Agent 的事件流**天然是单向的**（服务器不断往外吐事件），所以 SSE 更合适。双向控制（暂停/审批）MVP 用 REST 端点替代，将来真需要再上 WS。**选择的标准不是"哪个高级"，而是"哪个刚好够用"。**

### 关键代码：SSE 端点
```python
@router.get("/{task_id}/stream")
async def stream_task(...):
    async def gen():
        queue = service.get_queue(task_id)
        while True:
            item = await queue.get()
            if item is None:
                yield "data: [DONE]\n\n"
                return
            yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")
```

- `StreamingResponse` + 生成器：FastAPI 把生成器变成一个**流式响应**，客户端一行一行收到，不用等 Agent 跑完。
- `[DONE]`：约定俗成的结束标记（OpenAI 的 SSE 也这么用）。

### 断线重连 `events?after=N`
SSE 是"实时"的，一旦断开，断线期间的 durable 事件就错过了。`GET /api/tasks/{id}/events?after=N` 让客户端拿着"最后看到的 seq"来补课。live 流和回放**共用同一个 seq**，所以能精准衔接，不漏不重。

### 技术栈在这里发挥的作用
- **FastAPI `StreamingResponse`**：把 Python 生成器直接转成 HTTP 流，底层是 ASGI 的流式响应能力。
- **`Annotated[.., Depends(..)]`**：FastAPI 的依赖注入。比老的 `= Depends(...)` 写法更干净，也规避了 ruff B008（"不要在参数默认值里调用函数"）。

---

## 5. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant C as 前端/客户端
    participant R as FastAPI 路由
    participant S as AgentService
    participant AS as AgentSession
    participant A as Runtime Agent
    participant E as EventStore

    C->>R: POST /api/tasks {goal}
    R->>S: create_task → 落库(PENDING)
    C->>R: POST /api/tasks/{id}/run
    R->>S: run_task → 状态 RUNNING
    S->>AS: start()（asyncio 后台）
    AS->>A: run(goal)
    loop Observe→Think→Act
        A->>AS: 事件（同步订阅回调）
        AS->>E: durable 落库（分配 seq）
        AS->>AS: queue 推流
    end
    AS->>S: 状态 FINISHED
    C->>R: GET /api/tasks/{id}/stream（SSE）
    R->>AS: 读 queue
    AS-->>C: data: {seq,type,...} ... [DONE]
    C->>R: GET /api/tasks/{id}/events?after=N（断线补课）
    R->>E: get_events(after=N)
    E-->>C: seq > N 的事件
```

---

## 6. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| `ModelClient` 抽象 + OpenAI 兼容实现 | 依赖倒置 + 适配器模式 | Phase 6 多模态（图片 content）仍走同一 client |
| Repository + DAOFactory | Repository 模式 / 抽象工厂 | Phase 4 换 PostgreSQL（asyncpg）只换工厂 |
| `asyncio.Queue` + 哨兵值 | 生产者-消费者模式 | Phase 4 多 Agent 事件汇聚到全局流 |
| SSE + `after=` 回放 | 事件溯源（Event Sourcing）的增量拉取 | Phase 9 可观测性的事件回放 |
| `Annotated[.., Depends(..)]` | 依赖注入（FastAPI DI） | Phase 10 Auth 注入当前用户 |
| 后台任务 `create_task` | asyncio 并发 | Phase 4 LangGraph 的异步节点 |

---

## 7. 下一步建议

1. **亲手跑一下**：`cd backend && .venv\Scripts\python -m uvicorn app.main:app --reload`，浏览器开 `http://127.0.0.1:8000/docs`，用 Swagger 页面直接点 `/api/tasks` 的"Try it out"，体验"创建→运行→SSE"完整链路。
2. **换一个真模型试**：`.env` 里填 `DEEPSEEK_API_KEY=sk-xxx`，把任务 `model_id` 换成 `deepseek-chat`，看真实模型跑通（Phase 3 的 mock 只证明了"链路对"，真模型才证明"协议对"）。
3. **进入 Phase 4**：LangGraph 多 Agent 编排（把单个 Agent 变成一张图，Planner→…→Final）。

有什么不明白的地方吗？
