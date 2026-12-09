# 构建进度日志（BUILD LOG）

> 每阶段完成追加一行；关键决策在此留痕。

| 阶段 | 状态 | 提交 | 关键决策 |
|---|---|---|---|
| Phase 01 项目骨架 | ✅ 完成 | `8167948` | 应用工厂 `create_app`；模型供应商注册表 OpenAI/DeepSeek/Qwen 落地；pytest `pythonpath` 配置 |
| Phase 02 Agent Runtime | ✅ 完成 | `009e29d` | 自研执行内核：契约层抽象 + 事件流单一事实来源 + ToolCallEngine 三策略 + ExecutionController 状态机；mock 模型跑通 Observe→Think→Act→Finish（51 测试） |
| Phase 03 FastAPI Backend | ✅ 完成 | `fe107f5` | OpenAI 兼容客户端落地 + Repository/DAOFactory + AgentSession 会话包装器 + REST/SSE/事件回放；httpx ASGITransport 端到端验证（69 测试） |
| Phase 04 LangGraph Multi-Agent | ✅ 完成 | `9b350eb` | 编排/执行分离：wrap_agent 节点薄壳 + supervisor/critic 路由 + refine 上限 + MemorySaver；事件桥接全局流（77 测试） |
| Phase 05 MCP/Tool | ✅ 完成 | `81fd9b4` | MCPClient 契约 + stdio 真实 SDK + MCP→Tool 转换 + ToolProcessor 抽取 + 白名单/审批标记（87 测试） |
| Phase 06 Multimodal/VLM | ✅ 完成 | `e486ee3` | 图片→data URL + ImageOperator.observe + Vision Agent 工厂；图片输入→VLM 输出（93 测试） |
| Phase 07 Image Gen + Critic | ✅ 完成 | `c4c5965` | ImageProvider 抽象 + ImageOperator 生成 + Image/Critic Agent + refine 闭环；生成→评分→返工（101 测试） |
| Phase 08 Memory + RAG | ✅ 完成 | `3c115b2` | RAG 管道（loader/splitter/embedder/vector_store/retriever）+ knowledge_search 工具；文档入库→检索→Agent 引用（109 测试） |
| Phase 09 Observability | ✅ 完成 | `79bde6e` | usage 提取 + CostCalculator + build_trace + Trace 查询 API；事件→结构化 Trace（116 测试） |
| Phase 10 Auth/RBAC | ✅ 完成 | `1be3cd7` | JWT + bcrypt + RBAC 依赖注入 + HITL 审批门 + 令牌桶限流；未授权拒绝/高危触发审批（127 测试） |
| Phase 11 Frontend | ✅ 完成 | `d7566a9` | ui-ux-pro-max 设计稿 + React/Vite/TS 聊天+Trace 布局 + SSE 事件流 + Trace/审批/图预览；npm build + vitest 5 通过 |
| Phase 12 Docker/Deploy | ✅ 完成 | `5fc3a92` | 前后端 Dockerfile + compose（api/frontend/pg/redis）+ nginx SSE 反代 + 健康检查；compose config 通过（build 需 Docker Desktop） |
| Phase 13 Evaluation | ✅ 完成 | `1a1eabe` | 评估集 + compute_metrics + JSON 报告 + runner + Trace.success；指标从 Trace 派生（131 测试） |
| Phase 14 优化与展示 | ✅ 完成 | `de2a6c4` | README 架构图 + 简历/QA 素材 + 3 个可运行 Demo（图像自检/RAG/HITL） |
| Phase 15 Agent 能力补齐 | ✅ 完成 | — | MCP 产品化（stdio/SSE/HTTP + `.mcp.json` + 状态 API）；Skill 渐进式装载；长期记忆（SQLite + remember/recall + 召回注入）；LLM 摘要压缩（事件快照持久化）；动态编排 supervisor（max_steps/max_replans）；738 后端测试通过 |
| Phase 16 动态子 Agent | ✅ 完成 | — | 主 Agent 按需 delegation；SubagentRunner + 隔离事件桥 + `delegate_task`/`delegate_parallel`（依赖 DAG、并发/数量/中止上限）；workflow 的 research/direct 节点可 delegation；Trace 聚合可折叠 subagent 卡；747 后端测试通过 |
