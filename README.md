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

- **自研 Agent Runtime**：依赖倒置 + 组合根 + 状态机 + 事件流单一事实源，参考 UI-TARS `tarko` 框架设计，可用 mock 全量单测（131 个后端测试 + 前端 5 个）。
- **LangGraph 多智能体编排**：Supervisor 路由 + Critic-refine 自动迭代收敛（有上限防死循环）。
- **MCP 统一工具接入**：多 transport（stdio 已实现，SSE/HTTP 后置）、权限白名单、高危审批、调用追踪。
- **多模态**：VLM 图像理解/生成 + Critic 视觉自检闭环。
- **Memory / RAG**：文档 → 分块 → 嵌入 → 向量检索 → Agent 引用。
- **Observability**：全链路 Trace + Token/Cost/Latency + SSE 实时回放 + 断线重连。
- **HITL / 安全**：高危操作审批、JWT/RBAC、限流。
- **工程化**：Docker Compose 一键部署 + 评估 Benchmark。

## 目录结构

```
AgentMesh/
├── backend/          # Python + FastAPI（Runtime / workflows / dao / services / api / auth / observability / evaluator）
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
pytest -q                                   # 131 passed
python -m uvicorn app.main:app --reload     # 后端 http://127.0.0.1:8000
```

前端（另开终端）：

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

### 方式二：Docker 一键起

```bash
docker compose up --build                   # http://localhost
```

> 生产环境务必用环境变量覆盖 `AGENTMESH_SECRET_KEY`，并在 `backend/.env` 填入模型 API key。

## 三大 Demo

| Demo | 说明 | 脚本 |
|---|---|---|
| 1. 图像生成自检 | 生成 → Critic 评分 → 自动 refine → 通过 | `python -m scripts.demo_image_gen` |
| 2. 网页任务自动化 | 浏览器自动化（需 Playwright，当前 mock） | — |
| 3. 知识库问答 + HITL | RAG 检索 + 高危审批 | `python -m scripts.demo_rag_qa` / `python -m scripts.demo_hitl` |

Demo 1/3 用 mock 模型即可跑通（`cd backend && .venv/Scripts/python -m scripts.demo_image_gen`）。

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
