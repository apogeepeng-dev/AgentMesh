# AgentMesh — 多模态多智能体平台

> 借鉴 UI-TARS Desktop 的 Agent Runtime 思想，用 Python **自研独立 Agent 执行内核**，LangGraph 做多智能体编排，MCP 统一工具接入，交付一个带完整 Observability / Memory / RAG / HITL / 前端的 Multi-Agent 平台。

## 架构

```mermaid
flowchart TD
  FE["React 前端<br/>Chat Console + 实时 Trace"] -->|"REST / SSE"| API["FastAPI Backend"]
  W["LangGraph 编排<br/>planner→research/vision/image→critic"] --> SVC
  API --> SVC["AgentService + AgentSession"]
  SVC --> RT["Runtime Agent<br/>Observe→Think→Act"]
  RT --> M["ModelClient<br/>OpenAI 兼容（DeepSeek/Qwen/OpenAI）"]
  RT --> T["ToolManager + ToolProcessor<br/>策略引擎 + 权限 + 审批"]
  T --> MCP["MCPClient<br/>stdio / SSE / HTTP"]
  MCP --> MS["MCP Servers"]
  RT --> O["Operator<br/>Image / Noop"]
  RT --> E["事件流（单一事实源）"]
  E --> TR["Observability<br/>Trace + Token/Cost"]
  E --> MH["MessageHistory"]
  SVC --> DAO["DAO<br/>Task / Session / Event"]
  RAG["RAG 管道<br/>loader→splitter→embed→retrieve"] --> T
  AUTH["Auth / RBAC / HITL / 限流"] --> API
```

**核心设计主张**：`runtime/`（引擎）只依赖抽象接口（`ModelClient`/`Operator`/`ToolCallEngine`/`DAOFactory`），编排（LangGraph）、工具（MCP）、服务（server 层）全部通过依赖注入接入——**换模型/换工具/换环境不改引擎一行代码**。

## 核心亮点

- **自研 Agent Runtime**：依赖倒置 + 组合根 + 状态机 + 事件流单一事实源，参考 UI-TARS `tarko` 框架设计，可用 mock 全量单测（403 个后端测试 + 前端 33 个）。
- **token 级流式**：`stream_chat` 契约（非流式后端自动退化为单 chunk，**一条代码路径**）+ `StreamAdapter` 增量事件 + TTFT/TTLT 双口径。真实 DeepSeek 实测：用户看到第一个字 **624–801ms**（非流式 1289–1492ms）。
- **LangGraph 多智能体编排**：Supervisor 路由 + Critic-refine 自动迭代收敛（有上限防死循环）。
- **MCP 统一工具接入（已产品化）**：stdio / SSE / Streamable HTTP 三种 transport；支持 Claude Code 风格 `.mcp.json` 或 YAML 配置；工具统一命名 `mcp__server__tool`；工具有 allow/deny 白名单、远程工具默认人工审批；`/api/mcp/servers` 可查看连接状态与工具列表。
- **Skill 渐进式装载**：扫描 `backend/skills/<name>/SKILL.md`，system prompt 只放 name + description；模型按需调用 `load_skill` 取回完整指令，并动态激活 `allowed-tools`。与 Claude Code Skills 的目录/frontmatter 语义对齐。
- **长期记忆**：`remember` / `recall` 工具 + 任务开始时按 goal 自动召回；会话隔离/全局作用域、重要度+新近度+关键词打分、SQLite 跨进程持久化、`/api/memories` 管理接口。
- **上下文压缩升级**：在确定性按组裁剪之上增加 LLM 摘要压缩（保留 system、最近一轮与工具调用组）；摘要以事件快照持久化，后续轮次不会重建旧历史；失败自动回退裁剪。
- **动态编排**：`AGENTMESH_WORKFLOW_DYNAMIC=adaptive|always` 启用 supervisor；计划走完或步骤失败时可 replan，`max_steps` / `max_replans` 双上限防死循环，决策进 `plan_update` 事件可回放。
- **动态子 Agent（Delegation）**：主 Agent 可通过 `delegate_task` / `delegate_parallel` 按需派生子 Agent（architect / coder / tester / reviewer / researcher / general）；子 Agent 有独立上下文、工具白名单、模型与会话，支持依赖 DAG、并发上限、数量上限与中止传播；Trace 以可折叠 `subagent` 卡聚合子 Agent 的工具/思考过程。
- **多模态**：VLM 图像理解/生成 + Critic 视觉自检闭环（含无 VLM 时的像素级启发式评审）。
- **RAG 检索链路（已接入 Agent）**：文档解析 → 结构感知切块 → bge-m3 嵌入 → BM25+稠密 RRF 混合检索 → 可选 cross-encoder 重排。带 234 条真实标注的四臂消融（R@5 0.838 → **0.949**）。`AGENTMESH_KNOWLEDGE=on` 后 Agent 自主调用 `knowledge_search`，工具返回带 `《文档》 › 章节（页）` 溯源，答案可标注引用。**重排默认关闭**：实测混合检索 231ms、加 CPU 重排变成 15.6s（67×），而小语料下答案没有差异。
- **Observability**：全链路 Trace + Token/Cost/Latency + SSE 实时回放 + 断线重连（推流与回放共用同一套 seq）。
- **HITL / 安全**：高危工具（如写文件）触发审批——Agent **真的挂起**，批准后从断点继续同一次调用；拒绝只拦该工具、模型收错误改道（任务不失败）；超时与任务中止都会收敛；每次决策留可回放的审计事件。另有 JWT/RBAC、限流。
- **工程化**：Docker Compose 一键部署 + **AgentBench**（21 条 × 3 次 × 2 配置；SR / pass@1 / pass^k / Tool-F1 / irrelevance detection / 步数效率 / cost-per-success / p95；单 Agent SR 0.9206 vs 多 Agent 0.8571，但多 Agent 在 multi-step 上 +22.3pt）+ 错误处理内核（四类错误分类、流式已输出不重试、总重试预算、单进程熔断）+ 上下文预算（按消息组裁剪，真实 API 验证 24161→394→342 token）。

## 目录结构

```
AgentMesh/
├── backend/          # Python + FastAPI（Runtime / workflows / dao / services / api / auth / observability / evaluator）
│   ├── skills/       # <name>/SKILL.md 渐进式指令包（knowledge-research / workspace-file-writer）
│   └── data/         # SQLite / 长期记忆等本地持久化
├── frontend/         # React + TypeScript + Vite（Chat + Trace + 审批 + 图预览）
├── mcp-servers/      # 内置 MCP Server（echo，扩展 search/filesystem…）
├── docker-compose.yml
├── docs/             # PROJECT_PLAN / BUILD_RULES / BUILD_LOG / phases/
└── README.md
```

## 技术栈

Python 3.12 / FastAPI / LangGraph / MCP / Pydantic / httpx / PyJWT / bcrypt · PostgreSQL / Redis / Qdrant（占位，后接）· React / TypeScript / Vite · Docker

## 快速开始

### 方式一：conda（开发）

```bash
conda env create -f backend/environment.yml
conda activate agentmesh
cd backend
pytest -q                                   # 403 passed
python -m uvicorn app.main:app --reload     # 后端 http://127.0.0.1:8000
```

前端（另开终端）：

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
npm test                                    # vitest：33 passed
```

### 方式二：Docker 一键起

```bash
docker compose up --build                   # http://localhost
```

> 生产环境务必用环境变量覆盖 `AGENTMESH_SECRET_KEY`，并在 `backend/.env` 填入模型 API key。

## 真实能力接入（增强版，已实测跑通）

### 1. 真实模型链路（DeepSeek）

`backend/.env` 配置 `DEEPSEEK_API_KEY` 后即可跑通真实链路：

```bash
cd backend && .venv/Scripts/python -m scripts.demo_real_chain
# 真实 DeepSeek 收到 knowledge_search 工具调用 → 执行检索 → 基于结果作答（已验证）
```

### 2. 真实图像生成 + 像素级 Critic

`HTTPImageProvider` 是 `ImageProvider` 的真实网络实现，两种后端模式（环境变量切换）：

| 环境变量 | 取值 | 说明 |
|---|---|---|
| `AGENTMESH_IMAGE_BACKEND` | `pollinations`（默认）\| `openai_compatible` | pollinations 免 key；openai_compatible 需下面三项 |
| `AGENTMESH_IMAGE_BASE_URL` | e.g. `https://dashscope.aliyuncs.com/api/v1` | OpenAI 兼容图像端点 |
| `AGENTMESH_IMAGE_API_KEY` | — | 图像服务 key |
| `AGENTMESH_IMAGE_MODEL` | e.g. `wanx-v1` | 图像模型 |
| `AGENTMESH_IMAGE_SIZE` | 默认 `1024x1024` | 生成尺寸 |

```bash
cd backend && .venv/Scripts/python -m scripts.demo_real_image
# 真实生成图片（artifacts/demo_real_image_*.jpg）→ Pillow 解码真实像素评分 → 不合格自动 refine（已验证）
```

无视觉模型 key 时，`app/agents/image_critic.py` 的启发式 Critic 直接分析真实像素
（尺寸/亮度/色彩），不依赖 VLM。

#### 直接和 Agent 对话生成图片（API / 前端聊天）

`AgentService` 已接入图像意图识别：goal 命中关键词（画/生成/图片/海报/image/draw…）
时自动走图像链路——**真实 ImageProvider 生成 → 截图以 data URL 事件推给前端
（TracePanel 直接渲染显示）→ 图片落盘 `backend/artifacts/task_*.jpg`**（实测跑通）。

启动后端后（`python -m uvicorn app.main:app --reload`），在 ChatConsole 或直接调 API 输入：

- 「画一只赛博朋克猫」
- 「生成一张霓虹森林的插画」
- 「画一只蓬松的白色毛球生物，圆眼睛，淡粉色背景，卡通风格」
- 「draw a mechanical cat」

> ⚠️ 改代码后**必须重启后端**（前端 `/api` 代理到 `127.0.0.1:8000`，旧进程不会自动加载新代码）。

可靠性保证：即使模型偶尔不按 JSON 指令走（直接回文字），图像任务也会**兜底**——
`AgentSession` 检测到图像意图但未生成图时，直接用你的描述作为 prompt 强制生成并推送截图。

说明：`deepseek-chat` 是纯文本模型，无法"看"生成的图，因此截图不会发回模型
（`max_images_count=0`），模型按指令生成后直接输出 finished；将来配了视觉模型 key
（如 `qwen-vl-max`）即可升级为"看图自检"闭环。

### 3. SQLite 持久化（Task/Session/Event 落盘）

DAO 层新增 SQLite 实现（标准库 `sqlite3` + `asyncio.to_thread`，零新依赖），
内存/落盘一键切换：

```bash
set AGENTMESH_DAO=sqlite            # 或写入 .env：AGENTMESH_DAO=sqlite
# 可选：AGENTMESH_DB_PATH=D:\path\to\agentmesh.db（缺省 backend/data/agentmesh.db）
cd backend && python -m uvicorn app.main:app --reload
```

已验证：任务在服务器重启后依然存在（跨进程落盘）。不设该变量时仍为内存实现，行为不变。

### 4. token 级流式输出（含双延迟口径）

`ModelClient.stream_chat` 有默认实现：退化为「一次 `chat()` + 适配成单个 chunk」，
因此**不支持流式的后端与全部测试替身都走同一条流式解析链路**，Agent 里没有分支。
是否真流式由 `supports_streaming` 声明，并写进 `assistant_message.streamed`。

两个延迟口径（都进事件流）：

| 字段 | 含义 |
|---|---|
| `ttft_ms` | 首个 chunk 到达（口径同 tarko，语义是「流已打开」） |
| `first_content_ms` | 首个**带内容**的 chunk 到达——**用户真正看到第一个字的时间** |
| `ttlt_ms` | 整段结束（末字延迟） |

```bash
cd backend && .venv/Scripts/python -m scripts.demo_stream
```

真实 DeepSeek（`deepseek-chat`，同一提问，4 次运行）：

| 运行 | TTFT（首个 chunk） | 首个带内容 | 流式整段 | 非流式整段 |
|---|---|---|---|---|
| 1 | 186 ms | 624 ms | 1363 ms | 1289 ms |
| 2 | 138 ms | 697 ms | 1583 ms | 1492 ms |
| 3 | 160 ms | 801 ms | 1659 ms | 1442 ms |
| 4 | 165 ms | 677 ms | 1408 ms | 1485 ms |

- 用户看到第一个字：流式 **624–801 ms** vs 非流式 **1289–1492 ms**（提前约 0.6–0.8 秒，约为非流式的 46–56%）
- ⚠️ **口径提醒**：只报 `ttft_ms` 会把用户等待**虚低 4.1–5.1 倍**——实测 DeepSeek 的第 1 个 chunk
  是 `delta={'content': '', 'role': 'assistant'}`（content 为空串），真正的第一个 token 在第 2 个 chunk。
- 整段到齐：流式 1363–1659 ms vs 非流式 1289–1492 ms，**流式略慢**（SSE 往返开销），这是取舍。
- 一致性：4 次运行「流式增量拼接 == 落定正文」均为 True（否则前端会打完字又被替换）。

### 7. MCP / Skill / 长期记忆 / 上下文压缩 / 动态编排

| 能力 | 环境变量 | 说明 |
|---|---|---|
| MCP | `AGENTMESH_MCP_ENABLED=true` + `AGENTMESH_MCP_CONFIG_PATH=./mcp.json` | 支持 `.mcp.json`（`mcpServers`）或 YAML；也接受 `AGENTMESH_MCP_SERVERS` 内联 JSON |
| Skill | `AGENTMESH_SKILLS=true` | 扫描 `backend/skills/`；模型先看到目录，再按需 `load_skill` |
| 长期记忆 | `AGENTMESH_MEMORY=true` | 默认 SQLite：`backend/data/memory.db`；`remember`/`recall` 工具 + 启动召回 |
| 上下文摘要压缩 | `AGENTMESH_CONTEXT_COMPACTION=true` | 超预算时先 LLM 摘要，再确定性裁剪；失败自动回退 |
| 动态编排 | `AGENTMESH_WORKFLOW_DYNAMIC=adaptive|always` | adaptive：计划走完/失败时 supervisor；always：每步后都复核 |
| 动态子 Agent | `AGENTMESH_DELEGATION=true` | 主 Agent 按需调用 `delegate_task` / `delegate_parallel`；支持 DAG 与并发上限 |

管理接口：`/api/mcp/servers`、`/api/skills`、`/api/memories`。所有开关默认关闭，保持原有行为与零额外模型调用。

## 三大 Demo

| Demo | 说明 | 脚本 |
|---|---|---|
| 1. 图像生成自检 | 生成 → Critic 评分 → 自动 refine → 通过（mock） | `python -m scripts.demo_image_gen` |
| 2. 网页任务自动化 | 浏览器自动化（需 Playwright，当前 mock） | — |
| 3. 知识库问答 + HITL | RAG 检索 + 高危审批 | `python -m scripts.demo_rag_qa` / `python -m scripts.demo_hitl` |
| 4. **真实模型链路** | 真实 DeepSeek + RAG 工具调用全链路（需 API key） | `python -m scripts.demo_real_chain` |
| 5. **真实图像生成** | pollinations/OpenAI 兼容后端 + 像素级 Critic 自检闭环 | `python -m scripts.demo_real_image` |
| 6. **真实流式输出** | 真实 DeepSeek SSE + 双延迟口径 + 非流式对照 | `python -m scripts.demo_stream` |

Demo 1/3 用 mock 模型即可跑通（`cd backend && .venv/Scripts/python -m scripts.demo_image_gen`）；Demo 4 需要 `DEEPSEEK_API_KEY`，Demo 5 默认用免 key 的 pollinations。

## Benchmark

`backend/app/evaluator/` 提供评估框架：评估集（qa/image/web）+ `compute_metrics`（成功率/latency/tokens/cost/tool 调用）+ JSON 报告。当前用 mock 模型验证链路；接入真实模型后跑 `run_eval` 得到真实性能指标。

## 文档

| 文档 | 说明 |
|---|---|
| `docs/PROJECT_PLAN.md` | 详细执行方案（架构/接口/Phase 0–14） |
| `docs/BUILD_RULES.md` | 代码生成规则 + 进度速览（下次续接入口） |
| `docs/BUILD_LOG.md` | 构建进度日志 |
| `docs/phases/` | 各阶段总结 + dev-mentor 模块详解 |
| `docs/RESUME.md` | 简历描述 + 面试 QA |
