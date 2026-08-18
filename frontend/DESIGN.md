# AgentMesh 前端设计规范（Design Spec）

> 参考 UI-TARS Desktop 的「聊天 + 实时 Trace」交互骨架，深色开发者工具风格。
> 由 `ui-ux-pro-max` 设计技能产出：先定 tokens，再出 mockup，最后实现。

## 1. 交互骨架（借鉴 UI-TARS）

UI-TARS Desktop 的核心是**左聊天、右 Trace**的双栏布局：左侧和 Agent 对话（发任务、看结果），右侧实时显示 Agent 的"思考/行动"事件流。

AgentMesh 采用同样的骨架，按 §22 Phase 11 扩展更多面板：

```
┌────────────────────────────────────────────────────────────┐
│  Header：Logo AgentMesh · 模型选择 · 会话 · 登录/用户        │
├───────────────────────────┬────────────────────────────────┤
│  Chat Console             │  Trace Panel                   │
│  ├ 消息流（user/assistant）│  ├ 实时事件流（17 种事件）        │
│  ├ 输入框 + 发送           │  ├ Tool Call 卡片               │
│  └ （图片/附件）           │  ├ 审批卡片（pending/approve）   │
│                           │  ├ 图片预览                     │
│                           │  └ 结构化 Trace（latency/cost）  │
├───────────────────────────┴────────────────────────────────┤
│  （可选）Workflow 图 · Memory/Knowledge/Task 侧栏           │
└────────────────────────────────────────────────────────────┘
```

## 2. Design Tokens（CSS 变量）

### 色彩（深色主题）

| Token | 值 | 用途 |
|---|---|---|
| `--bg` | `#0d1117` | 页面背景 |
| `--surface` | `#161b22` | 面板背景 |
| `--surface-2` | `#1c2129` | 卡片/输入框 |
| `--border` | `#2d333b` | 边框 |
| `--text` | `#e6edf3` | 主文字 |
| `--text-muted` | `#8b949e` | 次要文字 |
| `--accent` | `#6366f1` | 主色（indigo） |
| `--accent-soft` | `rgba(99,102,241,.15)` | 主色淡底 |
| `--success` | `#3fb950` | 成功 |
| `--error` | `#f85149` | 错误 |
| `--warning` | `#d29922` | 警告/待审批 |

### 字体

| Token | 值 |
|---|---|
| `--font-sans` | `Inter, system-ui, -apple-system, "Segoe UI", sans-serif` |
| `--font-mono` | `ui-monospace, "JetBrains Mono", "SF Mono", Menlo, monospace` |

- 正文 / UI：`--font-sans`；事件数据 / 代码 / Trace：`--font-mono`。

### 间距（4px 基数）

`4 / 8 / 12 / 16 / 24 / 32`（对应 Tailwind 的 1–8）。面板内边距 `16`，卡片间距 `8`，区块间距 `24`。

## 3. 组件规范

| 组件 | 说明 |
|---|---|
| `ChatMessage` | 用户气泡（右，accent 底）vs 助手（左，surface 底）；含时间戳 + 状态 |
| `TraceEvent` | 事件类型徽章（`--font-mono` 小字）+ 摘要；streaming 类事件实时追加 |
| `ToolCallCard` | 工具名 + 参数摘要 + 结果/耗时；`requires_approval` 显示锁图标 |
| `ApprovalCard` | `pending` 黄色 → `approve`/`deny` 按钮 → `approved/denied` |
| `ImagePreview` | 图片缩略图，点击放大 |
| `StatusBadge` | 任务状态（pending/running/finished/aborted/error）着色 |
| `TraceSummary` | latency / tokens / cost 三指标条 |

## 4. 实现约定

- React + TypeScript + Vite；样式用 CSS 变量（`tokens.css` 定义，组件引用）。
- 后端 API（Phase 3/9/10）：`POST /api/tasks`、`POST /api/tasks/{id}/run`、`GET /api/tasks/{id}/stream`(SSE)、`GET /api/traces/{id}`、`GET /api/approvals`。
- SSE 用 `EventSource` 或 `fetch` 流式读取，事件 `data: {...}` 逐条追加到 Trace 面板。
