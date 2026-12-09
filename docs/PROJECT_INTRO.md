# AgentMesh 项目介绍

AgentMesh 是一个多模态多智能体平台：后端 Python/FastAPI，核心是自研的 Agent Runtime（Observe→Think→Act）与「事件流即唯一事实源」的设计，LangGraph 负责多智能体编排，MCP 统一工具接入，前端 React/TypeScript，支持图像理解/生成、视觉自检、Memory、RAG、HITL 与全链路 Trace。

## 一、Agent 编排

编排层用 LangGraph 构建「规划驱动 + Supervisor 动态复核」的图：planner 一次 LLM 调用产出步骤列表，按可用能力裁剪后路由到 research / vision / image 等节点，critic 不通过时携带修改建议回到 image 重做（最多 2 轮），动态模式下 supervisor 可在执行中给出 continue / replan / finish，并受 `max_steps=8`、`max_replans=2` 双上限约束——规划解析失败会退回关键词规则并标记 `degraded`，而不是假装规划成功。单 Agent 之外还支持 `delegate_task` / `delegate_parallel` 动态派生子 Agent（6 种角色、DAG 依赖、并发 3、总数 4、深度 1），子 Agent 有独立上下文与工具白名单，事件通过 `span_id` 聚合进父 Trace 且不污染父消息历史。AgentBench（21 条任务 × 3 次 × 2 配置）实测单 Agent 成功率 0.9206、pass^3 0.9048，多 Agent 为 0.8571 / 0.7619，但在 multi-step 任务上多 Agent 提升 22.3pt、p95 延迟增加 71.5%——因此默认走单 Agent，多 Agent 按需启用。

## 二、RAG

离线侧用 pypdf 逐页抽取并做两级清洗与质量门禁（文字页 ≥60%、页均 ≥200 字），自研 4 路标题信号（编号 / 字号 / 目录词典 / 首行位置）还原章节层级与页码，500/50 定长切块后用 bge-m3 编码为 1024 维向量，向量库抽象出 InMemory（评测可复现）与 Qdrant（生产持久化）两套实现。在线侧查询同时走稠密 top-20 与中文 BM25（字符二元组）top-20，经 RRF（k=60）按排名融合后由 cross-encoder 精排 20→5，检索结果以 `knowledge_search` 工具回到 Agent，并带「《文档》› 章节（页）」溯源供答案标注引用。在 5 篇 / 213,690 字 / 476 块的语料与 234 条 quote 级标注上做四臂消融：Recall@5 0.8376→0.9487、Recall@1 0.5171→0.7778、MRR 0.6376→0.8489、nDCG@5 0.7358→0.9335，未完全命中从 38 条降到 12 条；代价是混合检索 231ms、叠加 CPU 重排涨到 15.6s（67×），所以重排默认关闭，且两个模块交互差为 −6~−11pp（各自增益之和会把组合收益高估）。

## 三、MCP / 工具调用

所有外部能力统一走 MCP：支持 stdio / SSE / Streamable HTTP 三种 transport，兼容 Claude Code 风格的 `.mcp.json`、YAML 与内联 JSON，工具统一命名为 `mcp__server__tool`，支持 fnmatch 的 allow/deny、单次超时与「远程工具默认人工审批」，单个 server 连接失败只记录状态、不阻塞任务，`/api/mcp/servers` 可查看连接状态与工具清单。调用侧由 ToolCallEngine 策略层适配 native / prompt_engineering / structured_outputs 三种协议，让不原生支持 function calling 的模型也能用工具而不改 Agent 代码；执行走统一生命周期（参数校验 → 审批门 → `tool_call` 事件 → 执行 → `tool_result`/错误事件），高危工具未批准会真正挂起、批准后从断点继续同一次调用，拒绝只拦该工具并让模型收错误后改道。MCP-Atlas 实测（10 任务 / 6 个 server / 11–20 工具档，单 trial 样本仍小）：coverage 0.9804、pass_rate 1.0、Tool P/R/F1 0.8121/0.9100/0.8429，参数 schema 违规率与越界工具调用率均为 0，平均 10.4 次工具调用、p50 14.0s / p95 53.2s。

## 四、后端框架

基于 FastAPI 分层：routes（薄路由）→ services（AgentService / AgentSession 负责会话与 Runtime 装配）→ DAO（IDAOFactory，内存与 SQLite 双实现，标准库 `sqlite3` + `asyncio.to_thread`，零新依赖且任务可跨进程重启存活），Pydantic schema 与依赖注入贯穿，JWT/RBAC、限流、审批 API 与 SSE 推流/回放入口同层收敛。执行侧 `POST /run` 立即返回 202 由后台跑任务，`/stream` 推 SSE、`/events?after=seq` 做回放，两者共用同一套 seq，断线重连不丢事件也不重复渲染；token 级流式走单一代码路径（非流式后端自动退化为单 chunk），同时记录 `ttft_ms` / `first_content_ms` / `ttlt_ms` 三口径。真实 DeepSeek 实测用户看到第一个字 624–801ms（非流式 1289–1492ms），上下文预算按消息组裁剪把 24,161 token 压到 394→342；仓库现有 815 个后端测试用例（pytest 收集），Docker Compose 可一键起前后端。

## 关键指标速查

| 维度 | 指标 | 值 |
|---|---|---|
| 编排 | AgentBench 成功率 / pass^3（单 Agent，21×3） | 0.9206 / 0.9048 |
| 编排 | 多 Agent multi-step 增益 / p95 延迟代价 | +22.3pt / +71.5% |
| RAG | Recall@5 与 Recall@1（234 条标注，v1→v2） | 0.8376→0.9487 / 0.5171→0.7778 |
| RAG | 混合检索延迟 / 叠加 CPU 重排 | 231ms / 15.6s（67×） |
| MCP | MCP-Atlas coverage / Tool F1 | 0.9804 / 0.8429 |
| MCP | 参数违规率 / 越界调用率 | 0 / 0 |
| 后端 | 首字延迟（流式 vs 非流式） | 624–801ms vs 1289–1492ms |
| 后端 | 后端测试用例数 | 815 |

> 口径提醒：README 与 `RESUME.md` 中的 403 / 131 / 738 是各阶段的历史快照，当前以 `pytest --collect-only` 的 815 为准；RAG 的 234 条标注由模型从片段生成、未人工审核，绝对分数偏乐观（约 14% 的失败属标注缺陷而非检索失败）。
