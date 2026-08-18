# Phase 11 模块详解（dev-mentor 讲解）

> 带徒弟模式：前面十个阶段造了一个强大的后端——Agent 内核、编排、工具、多模态、RAG、观测、安全，但都是"黑盒"，只能 `curl` 看。
> Phase 11 给它装上"脸"：**React 前端**。核心一句话：**用户发任务（Chat），右边实时看 Agent 的每一步（Trace）**。

---

## 0. 与前一阶段的承接（承上）

Phase 3 就有 SSE 事件流，Phase 9 有 Trace 查询，Phase 10 有审批——但都只能在终端里 `curl`。普通用户（甚至面试官）需要一个**能点、能看**的界面。

Phase 11 做前端，并且**严格按 BUILD_RULES §5**：先参考 UI-TARS 风格 + 用 `ui-ux-pro-max` 出设计稿，再写代码。产出两样设计物（`DESIGN.md` tokens + `mockup.html` 可视化稿），然后 React 实现。

---

## 1. UI-TARS 的"聊天 + 实时 Trace"骨架（§4 借鉴点）

### 是什么 / 用来干什么
UI-TARS Desktop 的核心交互是**左聊天、右 Trace**：左边和 Agent 对话，右边实时滚动显示 Agent 的"思考/行动"事件。用户不只看到"结果"，还看到"过程"。

**为什么这个骨架值得抄？** 因为 Agent 系统和普通聊天机器人不同——它有一堆中间过程（拆解、调工具、评分、返工）。把过程可视化，用户才能**信任**这个系统（知道它没在瞎搞）。

### 类比
普通聊天机器人 = 只给你"答案"的黑盒。UI-TARS 式布局 = 一边跟你对话，一边让你看它"草稿纸"（Trace）。就像看医生，不只告诉你结果，还给你看诊断过程。

---

## 2. Design Tokens：一套 CSS 变量统治全局

### 关键设计：颜色/字体/间距全部抽成变量
```css
:root {
  --bg: #0d1117;       /* 页面背景 */
  --accent: #6366f1;   /* 主色 */
  --text-muted: #8b949e;
  --font-mono: ui-monospace, "JetBrains Mono", monospace;
}
```

组件里只写 `background: var(--bg)`、`color: var(--accent)`，**不写死颜色值**。

**为什么？** 换主题（深色↔浅色）或改品牌色，只改 `:root` 里的变量，几十个组件零改动。这就是"设计系统（design system）"的核心：**把"好看"变成"可维护"**。

**类比**：CSS 变量 = 调色盘。画家（组件）只说"用主色"，不说"用 #6366f1 这个具体的蓝"。换一套调色盘，画还是那张画，但颜色全变了。

### 技术栈在这里发挥的作用
- **`ui-ux-pro-max` 设计技能**：产出 design tokens + 组件规范 + mockup。它的"New Design System"流程是 Brand → Tokens → Implement，本阶段遵循了后两步。

---

## 3. SSE 在前端怎么"吃"：fetch 流式 vs EventSource

### 关键设计：为什么用 fetch 流式，不用 EventSource
```ts
export async function streamEvents(taskId, onEvent) {
  const res = await fetch(`/api/tasks/${taskId}/stream`)
  const reader = res.body.getReader()      // 拿到流
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    // 按 \n 切完整行，逐行解析 "data: {...}"
  }
}
```

| | EventSource | fetch 流式 |
|---|---|---|
| 请求 | 只支持 GET | GET/POST 任意 |
| 自定义头 | ❌ | ✅（能加鉴权） |
| 控制 | 自动重连 | 手动控制 |

MVP 用了 fetch 流式，因为**将来要加 JWT 鉴权头**（Phase 10 已有），EventSource 加不了自定义头。

### 关键：逐行解析 + 缓冲区
SSE 是**流式**的，一次 `read()` 可能拿到半行。所以用 `buffer` 攒着，按 `\n` 切出**完整行**再解析——**不能假设每次 read 恰好一行**。这是流式解析的经典坑。

---

## 4. 纯函数 + 单测：前端也能测

### 关键设计：把"好测的部分"抽成纯函数
```ts
// sse.ts —— 纯函数，输入文本，输出事件列表
export function parseSseEvents(text: string): TraceEvent[] { ... }

// format.ts —— 纯函数
export function formatLatency(ms: number | null): string { ... }
```

这两个函数**不碰 DOM、不碰网络、不碰 React**，所以能像后端一样用 vitest 单测。流式的 I/O 逻辑（fetch reader）留在 `api.ts` 里不测——**测"纯逻辑"，不测"胶水"**。

**类比**：后端我们测 `build_trace`（纯逻辑）不测 HTTP；前端同样——测 `parseSseEvents`（纯逻辑），不测 fetch。**测试策略和架构分层是同一个思路的延续**。

---

## 5. 状态提升：单向数据流

### 关键设计：状态都在 App，子组件纯展示
```tsx
// App 持有状态
const [events, setEvents] = useState<TraceEvent[]>([])
const [messages, setMessages] = useState<Message[]>([])

// ChatConsole / TracePanel 只接收 props，纯展示
<ChatConsole messages={messages} onSend={handleSend} />
<TracePanel events={events} />
```

**为什么？** 两个面板（Chat 和 Trace）要共享同一份事件流（一个事件既进 Trace 又可能派生消息）。如果各管各的状态，就不同步了。**把共享状态提到公共父组件**（lift state up），子组件只管渲染。

**类比**：两个显示器（Chat、Trace）接同一台主机（App 的状态）。主机是唯一事实源，显示器只是"投影"。

---

## 6. 完整数据流（端到端）

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as React
    participant B as FastAPI
    U->>F: 输入目标，点发送
    F->>F: 追加 user 消息
    F->>B: POST /api/tasks → run
    B-->>F: SSE 事件流
    F->>F: parseSseEvents → Trace 追加 + final_answer 派生消息
    F->>B: GET /api/traces/{id}（结束后）
    B-->>F: 结构化 Trace
    F->>F: TraceSummary 显示 latency/tokens/cost
```

---

## 7. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| 聊天+Trace 骨架 | 可视化"过程"建立信任 | Phase 14 Demo 录屏 |
| CSS 变量 tokens | 设计系统 / 主题化 | Phase 12 生产主题 |
| fetch 流式 SSE | 流式数据消费 | Phase 14 真实模型流式输出 |
| 纯函数单测 | 前后端统一的测试思路 | Phase 13 评估脚本 |
| 状态提升 | 单向数据流 / 状态管理 | 后续复杂化再引 Zustand/Redux |

---

## 8. 当前不足（启下）

1. **只能本地 dev**：前后端分开手动起，没容器化、没反向代理。→ **Phase 12 Docker**。
2. **连的是 mock 模型**：前端看到的"Agent 回答"是假的。→ Phase 13/14 接真实模型。
3. **没评估**：无 benchmark、无成功率/成本/latency 报告。→ Phase 13 Evaluation。
4. **前端缺 Workflow 图/Memory/Knowledge/Task 面板、认证对接、E2E 测试**。

## 下一步建议

1. **亲手起一下**：`cd backend && .venv\Scripts\python -m uvicorn app.main:app --reload`，再 `cd frontend && npm run dev`，浏览器开 `http://localhost:5173`，发个任务看右侧 Trace 滚动——体验"聊天 + 实时 Trace"。
2. **读 `src/lib/sse.test.ts`**：SSE 解析的边界（`[DONE]` 停止、坏 JSON 忽略）是可执行规格。
3. **进入 Phase 12**：Docker 一键起，让前后端 + 数据库 + nginx 都容器化。

有什么不明白的地方吗？
