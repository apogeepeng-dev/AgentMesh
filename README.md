# AgentMesh — 多模态多智能体平台

> 自研 Agent Runtime + LangGraph 多智能体编排 + MCP 工具接入，具备 RAG、长期记忆、Skills、上下文压缩、HITL 与全链路可观测。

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

核心设计：`runtime/` 只依赖抽象接口（`ModelClient` / `Operator` / `ToolCallEngine` / `DAOFactory`），模型、工具、存储通过依赖注入替换，引擎不感知具体实现。

## 项目描述

AgentMesh 是一个可本地运行的多模态多智能体平台。后端用 Python 自研 ReAct 执行内核，以事件流为唯一事实源；用 LangGraph 做计划驱动的多 Agent 编排，MCP 统一接入外部工具。前端提供 Chat、实时 Trace、任务列表、人工审批与图片展示。RAG、长期记忆、Skills、上下文压缩、HITL、Token/Cost 观测均为可独立开关的模块，关闭时保持单 Agent 的最小行为。

## 技术栈

| 层次 | 技术 |
|---|---|
| 后端 | Python 3.12、FastAPI、Uvicorn、Pydantic v2、pydantic-settings、httpx |
| Agent 内核 | 自研 ReAct Runtime、事件流、依赖注入、流式适配、错误分类与重试 |
| 编排 | LangGraph 1.x、planner / research / vision / image / critic / supervisor |
| 工具协议 | MCP 2.x（stdio / SSE / Streamable HTTP）、OpenAI function calling |
| RAG | pypdf、结构感知切块、bge-m3（SentenceTransformers）、BM25、RRF、cross-encoder 重排、Qdrant |
| 存储 | SQLite（WAL）、进程内 DAO、Qdrant、本地文件 |
| 安全 | JWT（PyJWT）、bcrypt、RBAC、限流、HITL 审批 |
| 前端 | React 18、TypeScript 5、Vite 5、SSE、Markdown 渲染 |
| 部署 | Docker Compose、nginx |
| 评测 | AgentBench、RAG 四臂消融、MCP-Atlas、matplotlib |

## 功能描述

| 模块 | 功能 | 关键实现 / 入口 |
|---|---|---|
| Agent Runtime | ReAct 循环、状态机、事件流单一事实源、token 级流式、停止与错误重试 | `backend/app/runtime/`；事件 `assistant_message` / `tool_call` / `final_answer` |
| Agent 编排 | planner 生成计划，按 research / vision / image 执行；image 后 critic 评审并按建议 refine；支持 auto / force 选路 | `backend/app/workflows/graph.py`；`AGENTMESH_WORKFLOW` |
| 动态编排与子 Agent | supervisor 在计划走完或失败时决定 continue / replan / finish；主 Agent 可 `delegate_task` / `delegate_parallel` 派发 6 种子角色 | `workflows/supervisor.py`、`runtime/subagent/` |
| RAG | PDF / TXT / MD → 清洗 → 结构感知切块 → bge-m3 1024 维 → BM25 + 稠密 RRF → 可选重排；Agent 自动获得 `knowledge_search` | `backend/app/rag/`；`AGENTMESH_KNOWLEDGE` |
| Memory | `remember` / `recall` 工具；任务开始按 goal 自动召回 top-5；session / global 作用域；SQLite 跨进程持久化 | `runtime/memory/long_term.py`；`AGENTMESH_MEMORY` |
| Skills | 扫描 `skills/<name>/SKILL.md`，system prompt 只放目录；`load_skill` 装载完整指令并激活 `allowed-tools` | `runtime/skill/`；`AGENTMESH_SKILLS` |
| 上下文压缩 | 按消息组裁剪，保护 system 与最近一条 user；优先压缩工具结果；可选 LLM 摘要，失败自动回退裁剪 | `runtime/memory/token_budget.py`、`compactor.py`；`AGENTMESH_CONTEXT_COMPACTION` |
| 工具 / MCP / HITL | 内置工具、MCP 三种 transport、allow/deny 白名单；高危工具挂起等待审批，批准后继续同一次调用 | `runtime/tool/`、`auth/gate.py` |
| 可观测性与多模态 | Trace 聚合 token / cost / latency；SSE 实时推流与断线回放；图像生成 + 像素级或 VLM Critic | `observability/`、`agents/`、`operators/` |

## 前后端接口

REST 负责业务操作，SSE 负责任务事件流；开发环境由 Vite 将 `/api` 代理到 `127.0.0.1:8000`，生产环境由 nginx 反向代理。

| 模块 | 方法 | 路径 | 前端调用 | 说明 |
|---|---|---|---|---|
| 系统 | GET | `/api/health` | — | 健康检查，返回 status / app / version / environment |
| Auth | POST | `/api/auth/register` | — | 注册并返回 access / refresh token，201 |
| Auth | POST | `/api/auth/login` | — | 登录返回 token |
| Auth | GET | `/api/auth/me` | — | 当前用户（需 JWT） |
| Auth | GET | `/api/auth/admin` | — | 管理员 RBAC 示例 |
| Session | POST | `/api/sessions` | `createSession` | 创建会话，201 |
| Session | GET | `/api/sessions` | — | 列出会话 |
| Task | POST | `/api/tasks` | `createTask` | 创建任务，body：goal / model_id / session_id，201 |
| Task | GET | `/api/tasks?session_id=` | `listTasks` | 任务列表，可按会话过滤 |
| Task | GET | `/api/tasks/{id}` | — | 任务详情 |
| Task | POST | `/api/tasks/{id}/run` | `runTask` | 后台启动任务，202 |
| Task | POST | `/api/tasks/{id}/stop` | `stopTask` | 幂等停止请求，202；下一个检查点生效 |
| Task | DELETE | `/api/tasks/{id}` | `deleteTask` | 删除任务及事件，204；运行中返回 409 |
| Task | GET | `/api/tasks/{id}/stream` | `streamEvents` | SSE 实时事件流，直到 `[DONE]` |
| Task | GET | `/api/tasks/{id}/events?after=` | `replayEvents` | 回放 seq > after 的 durable 事件，用于断线重连 |
| Trace | GET | `/api/traces/{task_id}` | `getTrace` | 聚合 latency / tokens / cost / tool calls |
| Approval | GET | `/api/approvals?status=` | `listApprovals` | pending / approved / denied / expired / all |
| Approval | POST | `/api/approvals/{id}/approve?decided_by=` | `approveApproval` | 批准并唤醒挂起中的 Agent |
| Approval | POST | `/api/approvals/{id}/deny?decided_by=&note=` | `denyApproval` | 拒绝；模型收到工具错误后改道 |
| Knowledge | POST | `/api/knowledge/documents` | — | 文档入库，body：title / document_id / text 或 path，201 |
| Knowledge | POST | `/api/knowledge/search` | — | 混合检索，body：query / top_k，返回溯源字段 |
| Knowledge | GET | `/api/knowledge/stats` | — | 文档数 / chunk 数 / embedder / 是否重排 |
| Memory | GET | `/api/memories?scope=&scope_id=&query=&limit=` | — | 列出或检索记忆 |
| Memory | POST | `/api/memories` | — | 写入记忆，201 |
| Memory | DELETE | `/api/memories/{id}` | — | 删除记忆 |
| Skill | GET | `/api/skills` | — | skill 目录（name / description / allowed_tools） |
| Skill | GET | `/api/skills/{name}` | — | 查看完整指令，调试用 |
| MCP | GET | `/api/mcp/servers` | — | server 连接状态、工具数、错误原因 |
| MCP | POST | `/api/mcp/refresh` | — | 重连全部 MCP server |
| MCP | GET | `/api/mcp/servers/{name}/tools` | — | 某 server 的工具列表与审批标记 |

| 事件组 | 事件 | 说明 |
|---|---|---|
| 会话 | `user_message` / `assistant_message` / `assistant_thinking_message` | 持久化消息，Trace 与多轮历史的基础 |
| 流式 | `assistant_streaming_message` / `assistant_streaming_thinking_message` / `assistant_streaming_tool_call` / `final_answer_streaming` | 仅推流不落库，前端用于打字机效果 |
| 工具 | `tool_call` / `tool_result` | 调用参数、结果、耗时、错误 |
| 计划 | `plan_start` / `plan_update` / `plan_finish` | planner 计划、supervisor 重规划 |
| 系统 | `system` | `approval_required` / `approval_decided` / `context_compacted` / `context_trimmed` / `critic_verdict` / `supervisor_decision` / `stop_requested` 等 |
| 环境 | `environment_input` | 截图或生成图片（data URL） |
| 运行边界 | `final_answer` / `agent_run_start` / `agent_run_end` | 最终答案与运行起止 |

| 前端组件 | 职责 | 使用接口 |
|---|---|---|
| `ChatConsole` | 输入、流式消息、图片内嵌、停止 | `streamEvents`、`stopTask` |
| `TaskList` | 当前会话任务列表与删除 | `listTasks`、`deleteTask` |
| `TracePanel` | 实时 Trace、工具 / 计划 / 审批 / 子 Agent 卡片 | `streamEvents`、`replayEvents` |
| `TraceSummary` | token / cost / latency 汇总 | `getTrace` |
| `ApprovalPanel` | 待审批列表与批准 / 拒绝 | `listApprovals`、`approveApproval`、`denyApproval` |

## 工具与 MCP

| 来源 | 工具 | 功能 | 审批 |
|---|---|---|---|
| 内置工具 | `current_time` | 获取当前时间 | 否 |
| 内置工具 | `read_workspace_file` | 读取工作区内文件（防路径穿越） | 否 |
| 内置工具 | `write_workspace_file` | 写入工作区文件，上限 256 KB | 是 |
| RAG | `knowledge_search` | 检索知识库，返回 `《文档》 › 章节（页）` 溯源 | 否；知识库有内容时才注册 |
| Memory | `remember` / `recall` | 写入 / 召回长期记忆 | 否 |
| Skills | `list_skills` / `load_skill` | 查看目录 / 装载完整指令并激活工具 | 否 |
| Delegation | `delegate_task` / `delegate_parallel` | 派发单个 / 并行子 Agent | 子 Agent 继承父级审批策略 |
| MCP | `mcp__<server>__<tool>` | MCP server 暴露的任意工具 | 远程默认审批，stdio 默认放行，可配置覆盖 |

| MCP 配置字段 | 说明 |
|---|---|
| `name` | server 唯一名称，工具名前缀 `mcp__<server>__` |
| `transport` | `stdio` / `sse` / `http`；也兼容 Claude Code 的 `type` |
| `command` / `args` / `env` / `cwd` | stdio 启动命令、参数、环境变量、工作目录 |
| `url` / `headers` | 远程 SSE / HTTP 端点与请求头 |
| `enabled` | 是否启用该 server |
| `tool_allowlist` / `tool_denylist` | 工具名 fnmatch 白名单 / 黑名单 |
| `require_approval` | 需要人工审批的工具名 pattern；为空时按 transport 默认 |
| `timeout_seconds` | 单次工具调用超时，默认 30 秒 |
| `${VAR}` / `$VAR` | 配置值中的环境变量展开，避免写死密钥 |

| 示例 server | transport | 启动方式 | 说明 |
|---|---|---|---|
| `echo` | stdio | `python ../mcp-servers/echo_server.py` | 内置回显示例 |
| `filesystem` | stdio | `npx -y @modelcontextprotocol/server-filesystem artifacts` | 文件读写；写操作审批，`read_media_file` 禁用 |

## 参数配置

| 供应商 | API Key 环境变量 | Base URL | 模型 |
|---|---|---|---|
| OpenAI | `OPENAI_API_KEY` | `https://api.openai.com/v1` | `gpt-4o` / `gpt-4o-mini` |
| DeepSeek | `DEEPSEEK_API_KEY` | `https://api.deepseek.com/v1` | `deepseek-chat` / `deepseek-reasoner` |
| Qwen | `QWEN_API_KEY` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-vl-max` / `qwen-max` |

| 模块 | 参数 | 默认 | 说明 |
|---|---|---|---|
| 基础 | `AGENTMESH_ENVIRONMENT` | `development` | 运行环境标识 |
| 基础 | `AGENTMESH_HOST` / `AGENTMESH_PORT` | `127.0.0.1` / `8000` | 服务监听地址 |
| 基础 | `AGENTMESH_SECRET_KEY` | 开发默认值 | JWT 签名密钥，生产必须覆盖 |
| 存储 | `AGENTMESH_DAO` | `memory` | `memory` / `sqlite`；sqlite 落盘 Task / Session / Event |
| 存储 | `AGENTMESH_DB_PATH` | `backend/data/agentmesh.db` | SQLite 文件路径 |
| 存储 | `AGENTMESH_VECTOR_STORE` | `memory` | `memory` / `qdrant` |
| 存储 | `AGENTMESH_QDRANT_PATH` / `AGENTMESH_QDRANT_URL` | 空 | 本地持久化路径 / 服务端地址，二选一 |
| 存储 | `AGENTMESH_QDRANT_COLLECTION` | `agentmesh_chunks` | Qdrant 集合名 |
| RAG | `AGENTMESH_KNOWLEDGE` | `off`（示例） | `off` / `auto` / `on`；`on` 缺依赖直接报错 |
| RAG | `AGENTMESH_KNOWLEDGE_COLLECTION` | `agentmesh_knowledge` | 知识库集合名 |
| RAG | `AGENTMESH_KNOWLEDGE_RERANK` | `false` | 是否启用 cross-encoder 重排 |
| RAG | `AGENTMESH_KNOWLEDGE_RERANK_MODEL` | 空 | 可换轻量重排模型 |
| RAG | `AGENTMESH_KNOWLEDGE_MAX_TOKENS` / `AGENTMESH_KNOWLEDGE_OVERLAP_TOKENS` | `500` / `50` | 切块大小与重叠 |
| RAG | `AGENTMESH_KNOWLEDGE_CANDIDATE_K` | `20` | 重排前的召回池大小 |
| RAG | `AGENTMESH_MODEL_CACHE` / `HF_ENDPOINT` | 空 | 模型缓存目录 / HuggingFace 镜像 |
| Memory | `AGENTMESH_MEMORY` | `false` | 启用 `remember` / `recall` 与任务开始召回 |
| Memory | `AGENTMESH_MEMORY_DB_PATH` | `backend/data/memory.db` | 长期记忆 SQLite 文件 |
| Skills | `AGENTMESH_SKILLS` | `false` | 启用 Skill 目录扫描 |
| Skills | `AGENTMESH_SKILLS_DIR` | `backend/skills` | SKILL.md 根目录 |
| 上下文压缩 | `AGENTMESH_CONTEXT_COMPACTION` | `false` | 超预算时先 LLM 摘要，再确定性裁剪 |
| 上下文压缩 | `AGENTMESH_CONTEXT_COMPACTION_MAX_CHARS` | `2000` | 摘要最大字符数 |
| 上下文压缩 | `AGENTMESH_CONTEXT_WINDOW_OVERRIDE` | 空 | 仅测试用：覆盖模型上下文窗口 |
| 编排 | `AGENTMESH_WORKFLOW` | `auto` | `off` / `auto` / `force` |
| 编排 | `AGENTMESH_WORKFLOW_DYNAMIC` | `off` | `off` / `adaptive` / `always` |
| 编排 | `AGENTMESH_WORKFLOW_MAX_STEPS` / `AGENTMESH_WORKFLOW_MAX_REPLANS` | `8` / `2` | 最大执行步数与重规划次数 |
| Delegation | `AGENTMESH_DELEGATION` | `false` | 启用 `delegate_task` / `delegate_parallel` |
| Delegation | `AGENTMESH_DELEGATION_MAX_SUBAGENTS` / `AGENTMESH_DELEGATION_MAX_PARALLEL` | `4` / `3` | 子 Agent 总数 / 并发上限 |
| Delegation | `AGENTMESH_SUBAGENT_MAX_ITERATIONS` | `8` | 单个子 Agent 最大轮数 |
| Delegation | `AGENTMESH_SUBAGENT_MODEL` | 空 | 子 Agent 模型，空则跟随父任务 |
| Delegation | `AGENTMESH_DELEGATION_FORCE_COMPLEX` | `true` | 复杂任务强制先 delegation |
| MCP | `AGENTMESH_MCP_ENABLED` | `false` | MCP 总开关 |
| MCP | `AGENTMESH_MCP_CONFIG_PATH` | `./mcp.json` | `.mcp.json` 或 YAML 配置路径 |
| MCP | `AGENTMESH_MCP_SERVERS` | 空 | 内联 JSON，优先级高于配置文件 |
| 工具 / HITL | `AGENTMESH_BUILTIN_TOOLS` | `false` | 注册 current_time / read / write 工作区工具 |
| 工具 / HITL | `AGENTMESH_HITL_TIMEOUT_SECONDS` | `300` | 审批等待时长，超时按拒绝处理 |
| 图像 | `AGENTMESH_IMAGE_BACKEND` | `pollinations` | `pollinations`（免 key）/ `openai_compatible` |
| 图像 | `AGENTMESH_IMAGE_BASE_URL` / `AGENTMESH_IMAGE_API_KEY` | 空 | OpenAI 兼容图像端点与密钥 |
| 图像 | `AGENTMESH_IMAGE_MODEL` / `AGENTMESH_IMAGE_SIZE` | 空 / `1024x1024` | 图像模型与生成尺寸 |

## 数据库

| 类型 | 实现 / 选项 | 配置 | 用途 |
|---|---|---|---|
| 任务 / 会话 / 事件 | 进程内 DAO 或 SQLite | `AGENTMESH_DAO=memory / sqlite`、`AGENTMESH_DB_PATH` | Task / Session / Event 持久化；SQLite 使用 WAL + busy_timeout |
| 长期记忆 | SQLite | `AGENTMESH_MEMORY_DB_PATH` | remember / recall 跨进程保留 |
| 向量库 | 内存全量余弦或 Qdrant | `AGENTMESH_VECTOR_STORE=memory / qdrant`、`AGENTMESH_QDRANT_PATH / URL` | RAG chunk 向量、元数据与持久化 |
| 实时队列 | `asyncio.Queue` | 进程内 | SSE 推流，不落库 |
| 占位服务 | PostgreSQL 16 / Redis 7 | `docker-compose.yml` | 已编排但未接入业务 |
| 文件 | 本地文件系统 | `backend/data/`、`backend/artifacts/` | SQLite 文件、生成图片、工作区文件 |

| 表 / 集合 | 关键字段 | 说明 |
|---|---|---|
| `tasks` | `id`、`goal`、`session_id`、`model_id`、`status`、`created_at` | 任务状态：pending / running / finished / aborted / error |
| `sessions` | `id`、`title`、`created_at` | 会话分组，任务可按 session_id 归档 |
| `events` | `id`、`task_id`、`type`、`data`（JSON）、`seq`、`timestamp`；主键 `(task_id, seq)` | 事件流；seq 用于 SSE 推流与断线回放 |
| `memories` | `id`、`scope`、`scope_id`、`content`、`tags`（JSON）、`importance`、`source_task_id`、`created_at`、`last_accessed_at`、`access_count` | 长期记忆；scope 为 session / global |
| `agentmesh_knowledge` / `agentmesh_chunks` | point id、vector（1024 维）、`text`、`doc_id`、`chunk_id`、`doc_title`、`section_path`、`page_start` / `page_end`、`token_count`、`content_type`、`lang` | Qdrant collection；point id 由 chunk_id 确定性映射为 UUIDv5 |
| `artifacts` | `task_*.jpg`、`workspace/*` | 生成图片与工作区文件，非数据库表 |

## 测评数据集与指标

| 数据集 | 规模 | 内容 | 复现命令（`cd backend`） |
|---|---|---|---|
| AgentBench | 21 条任务 × 3 次 × 2 配置 = 126 次运行 | qa / retrieval / tool / irrelevance / multi_step / multimodal / robustness / control 八类；含故障注入 | `python -m scripts.run_agent_bench --live --trials 3 --ablation` |
| RAG 四臂消融 | 234 条查询、476 个 chunk | NIO ESG 报告；k=5、候选池 20；quote 级标注 | `python -m scripts.run_ablation --evalset data/evalset/nio-esg.jsonl --k 5 --candidate-k 20` |
| MCP-Atlas | 官方 500 条；本地 taskset 500 条 | MCP 多 server 工具调用任务；claims judge，pass 阈值 coverage ≥ 0.75 | `python -m scripts.run_mcp_atlas_eval --limit 10 --mode sandbox` |
| 内置 Agent 评测 | 8 条 | qa / knowledge / tool / image / control 冒烟用例 | `python -m scripts.run_agent_eval` |

| 评测 | 指标 | 口径 |
|---|---|---|
| 检索 | Recall@k、MRR、nDCG@k、HitRate | Recall 以标注 quote 为计数单位；MRR / nDCG / HitRate 以 chunk 为计数单位；另报随机基线判断区分度 |
| Agent | SR、pass@1、pass^k、Reliability Gap、Tool P/R/F1、Irrelevance Detection、Step Efficiency、Cost/Task、Cost/Success、Latency p50/p95 | SR 为 micro；pass@1 / pass^k 为 macro；跳过能力不可用的用例，不计入失败 |
| MCP-Atlas | coverage_score、pass_rate、FirstToolAcc、SequenceF1、Tool P/R/F1、ParamHallucinationRate、EnabledViolationRate、Avg Calls / Steps | coverage 按 claim 0 / 0.5 / 1 计；工具序列用 LCS-F1；参数幻觉只统计 schema 可判定的违规 |
| 判分 | 状态、事实、工具行为、步数效率 | 四项全部满足才通过；失败归因进入报告 |

| 已跑结果 | 配置 | 关键指标 |
|---|---|---|
| AgentBench 单 Agent | deepseek-chat，21 任务 × 3 次 | SR 0.9206、pass@1 0.9048、pass^k 0.9048、Tool-F1 0.7895、Irrelevance 1.0、Step Efficiency 0.9474、p95 5.28s |
| AgentBench 强制编排 | deepseek-chat，21 任务 × 3 次 | SR 0.8571、pass@1 0.8571、pass^k 0.7619、Tool-F1 0.8182、Step Efficiency 0.7251、p95 9.06s |
| RAG 消融 | bge-m3，k=5，候选池 20 | Recall@5：基线 0.8376 → +重排 0.9188 → +混合 0.9316 → 混合+重排 0.9487；四臂耗时 38s / 344s / 40s / 207s |
| MCP-Atlas 10 条冒烟 | deepseek-chat，sandbox | coverage 0.9804、pass_rate 1.0、Tool-F1 0.8429、参数幻觉 0、p95 53.2s |

> 检索标注由 LLM 自动生成且未人工审核（`reviewed=false`），分数偏乐观，适合版本间对比；AgentBench 与 MCP-Atlas 的结果来自仓库内报告，不等同于通用榜单成绩。

## 启动方式

| 方式 | 命令 | 地址 |
|---|---|---|
| 后端（conda） | `conda env create -f backend/environment.yml` → `conda activate agentmesh` → `cd backend` → `python -m uvicorn app.main:app --reload` | `http://127.0.0.1:8000` |
| 前端（开发） | `cd frontend` → `npm install` → `npm run dev` | `http://localhost:5173` |
| Docker 一键 | `docker compose up --build` | `http://localhost` |

```bash
cp backend/.env.example backend/.env
# 至少填写 DEEPSEEK_API_KEY（或 OPENAI_API_KEY / QWEN_API_KEY）
# 持久化：AGENTMESH_DAO=sqlite；启用 RAG：AGENTMESH_KNOWLEDGE=on
# 生产环境务必覆盖 AGENTMESH_SECRET_KEY
```

## 目录结构

```text
AgentMesh/
├── backend/
│   ├── app/
│   │   ├── runtime/        # Agent 内核：ReAct、事件流、工具、记忆、Skill、子 Agent
│   │   ├── workflows/      # LangGraph 编排：planner / research / vision / image / critic / supervisor
│   │   ├── services/       # Task ↔ Agent 桥接、后台运行、事件落库与推流
│   │   ├── api/            # FastAPI 路由与 Pydantic schema
│   │   ├── rag/            # 加载、清洗、结构切块、bge-m3、BM25 + RRF、Qdrant
│   │   ├── evaluator/      # AgentBench、检索消融、MCP-Atlas
│   │   ├── dao/            # Task / Session / Event 存储（memory / SQLite）
│   │   ├── auth/           # JWT、RBAC、限流、HITL 审批
│   │   └── observability/  # Trace、Token / Cost
│   ├── skills/             # knowledge-research / workspace-file-writer / concise-answer
│   ├── scripts/            # demo 与评测入口
│   ├── data/               # SQLite、记忆库、评测数据
│   ├── artifacts/          # 生成图片与工作区文件（运行时生成）
│   └── .env.example
├── frontend/
│   └── src/
│       ├── components/     # ChatConsole / TracePanel / TaskList / ApprovalPanel / TraceSummary
│       └── lib/            # SSE、流式事件归约、Markdown 渲染
├── mcp-servers/            # 内置 MCP server（echo）
├── mcp.json                # MCP server 配置示例
├── MCP-Atlas.parquet       # MCP-Atlas 原始评测集
├── docker-compose.yml
└── README.md
```
