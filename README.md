# AgentMesh — 多模态多智能体平台

> 借鉴 UI-TARS Desktop 的 Agent Runtime 思想，用 Python 自研独立的 Agent 执行内核，用 LangGraph 做多智能体编排，用 MCP 做统一工具接入，交付一个带完整 Observability / Memory / RAG / HITL 的多模态 Multi-Agent Web 平台。

## 目录结构

```
AgentMesh/
├── backend/       # Python + FastAPI 后端（自研 Agent Runtime + LangGraph 编排）
├── frontend/      # React + TypeScript 前端（参考 UI-TARS UI 风格，后续）
├── mcp-servers/   # 内置 MCP Server（后续）
├── docker/        # Docker Compose 部署（后续）
└── docs/          # 项目文档（方案 / 生成规则 / 阶段总结）
```

## 文档

| 文档 | 说明 |
|---|---|
| `docs/PROJECT_PLAN.md` | 详细项目执行方案（架构/接口/Phase 0–14） |
| `docs/BUILD_RULES.md` | 代码生成规则（分阶段 + 每阶段总结 + dev-mentor 讲解） |
| `docs/BUILD_LOG.md` | 构建进度日志 |
| `docs/phases/` | 各阶段总结与模块详解 |

## 技术栈

Python / FastAPI / LangGraph / MCP / PostgreSQL / Redis / Qdrant / ComfyUI / Playwright / React / TypeScript

## 快速开始（Phase 1 骨架）

```bash
cd backend
python -m venv .venv

# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -e ".[dev]"
uvicorn app.main:app --reload

# 访问 http://127.0.0.1:8000/api/health
```

## 模型兼容

模型层走 **OpenAI 兼容协议**，兼容国内外主流模型（换 `base_url` + `model_id` 即可切换）：

| 供应商 | base_url |
|---|---|
| OpenAI | `https://api.openai.com/v1` |
| DeepSeek | `https://api.deepseek.com/v1` |
| Qwen（DashScope） | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| Moonshot | `https://api.moonshot.cn/v1` |
| 智谱 GLM | `https://open.bigmodel.cn/api/paas/v4` |
