# Phase 11 总结

> Frontend：给后端 API 装上"脸"——React 前端（参考 UI-TARS 风格 + `ui-ux-pro-max` 设计），可视化使用 Agent。

## 与前一阶段的承接（承上）

- Phase 3/9/10 交付了完整的后端 API：REST（任务）、SSE（事件流）、Trace 查询、认证、审批、限流——但都是"黑盒"，只能 `curl` 测。
- **本阶段**加上前端：先用 `ui-ux-pro-max` 技能产出设计 tokens + 可视化 mockup（参考 UI-TARS 的「聊天 + 实时 Trace」交互骨架），再用 React + TS + Vite 实现，打通「发任务 → SSE 实时事件流 → Trace 摘要 → 审批」的完整可视化链路。

## 完成内容

### 新建文件（`frontend/`）

| 文件 | 职责 |
|---|---|
| `DESIGN.md` | 设计规范：design tokens（色彩/字体/间距）+ 布局 + 组件规范 |
| `mockup.html` | 可视化设计稿（静态 HTML，聊天 + Trace 骨架） |
| `package.json` / `vite.config.ts` / `tsconfig*.json` / `index.html` | Vite + React + TS 工程配置（`/api` 代理到后端） |
| `src/App.tsx` | 布局（header + 双栏 chat/trace）+ 状态提升 |
| `src/api.ts` | `createTask`/`runTask`/`streamEvents`/`getTrace`/`listApprovals`/`approve`/`deny` |
| `src/lib/sse.ts` | `TraceEvent`/`Message` 类型 + `parseSseEvents`（纯函数） |
| `src/lib/format.ts` | `formatLatency`/`formatCost`/`isImageDataUrl`（纯函数） |
| `src/components/*.tsx` | `ChatConsole`/`TracePanel`/`TraceSummary`/`ApprovalPanel` |
| `src/lib/*.test.ts` | vitest 单测（sse 2 + format 3） |

### 关键设计决策

1. **参考 UI-TARS「聊天 + 实时 Trace」骨架**：左 Chat Console、右实时 Trace，深色开发者工具风格——这是 UI-TARS Desktop 最值得借鉴的"交互骨架"（§4）。
2. **先设计稿后代码**（BUILD_RULES §5）：`ui-ux-pro-max` 产出 `DESIGN.md`（tokens）+ `mockup.html`（可视化稿），再落 React。
3. **设计 tokens 用 CSS 变量**：`--bg/--surface/--accent/...` 集中在 `index.css`，组件只引用变量——换主题只改变量。
4. **SSE 用 fetch 流式读**（非 EventSource）：`ReadableStream` + `TextDecoder` 逐行解析，兼容 `data:` 格式、可加鉴权头。
5. **纯函数 + 单测**：SSE 解析（`parseSseEvents`）与格式化（`formatLatency`/`formatCost`）抽成纯函数，vitest 可测；流式 I/O 逻辑留在 api 层。
6. **状态提升到 App**：`events`/`messages`/`taskId`/`done` 都在 App，子组件纯展示——单向数据流。
7. **Vite `/api` 代理**：dev 环境把 `/api` 转发到 `127.0.0.1:8000`，规避 CORS。

### 说明（诚实记录的范围取舍）

- **只做了 MVP 面板**：Chat + Trace + 审批 + 图预览；Workflow 图 / Memory / Knowledge / Task 面板（§22 Phase 11 列的）未做，留 Phase 13/14。
- **认证未接前端**：header 的"admin"是写死的；登录页/令牌持久化未做（后端 JWT 已有）。
- **前端只有纯函数单测**：无组件测试/E2E（浏览器）测试，后置 Phase 14。
- **连的是 mock 模型**：后端 Agent 仍用 mock 模型跑通链路，真实 deepseek/qwen 需配 key。

## 验证结果

- 前端 `npm run build`（tsc + vite）✅
- 前端 vitest：`5 passed`（sse 2 + format 3）✅
- 后端 pytest 保持：`127 passed` ✅（未受影响）
- git：P11.1–P11.4 共 4 个 commit（`46180b3`→`d7566a9`）✅

## 数据流（本阶段视角）

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as React 前端
    participant B as FastAPI 后端
    U->>F: 输入目标 → 发送
    F->>B: POST /api/tasks → POST /api/tasks/{id}/run
    B-->>F: GET /stream 流式事件（SSE）
    F->>F: parseSseEvents → 追加 Trace + 派生消息
    F->>B: GET /api/traces/{id}（结束后）
    B-->>F: 结构化 Trace
    F->>F: TraceSummary（latency/tokens/cost）
```

## 当前不足（启下）

1. **只能本地 dev**：前后端分开手动起，未容器化、无反向代理。→ **Phase 12 Docker/Deploy**。
2. **真实模型未接**：Agent 用 mock 模型，前端看到的是假结果。→ Phase 13/14 配真实模型。
3. **未评估**：无基准测试、无成功率/成本/latency 报告。→ Phase 13 Evaluation。
4. **前端缺 Workflow 图/Memory/Knowledge/Task 面板 + 认证对接 + E2E 测试**。

## 下一步

- Phase 12：Docker / Deployment（Dockerfile + compose + nginx SSE 反向代理 + 健康检查）。
- 前置依赖：✅ Phase 11 已就绪（前端可 build、后端可跑，容器化即可一键起）。
