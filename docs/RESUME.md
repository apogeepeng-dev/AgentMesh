# 简历描述 + 面试 QA

> 求职素材：项目一句话简介 + 核心 Bullet + 面试高频问题答案。整合自 PROJECT_PLAN §32/33/34。

## 一句话简介

独立设计并实现一个**多模态多智能体平台**：后端 Python/FastAPI + **自研 Agent Runtime** + LangGraph 编排 + MCP 统一工具接入，前端 React/TypeScript，支持 VLM 图像理解/生成、视觉自检（Critic）闭环、Memory/RAG、Human-in-the-loop 与全链路可观测。

## 简历 Bullet（选 4–6 条）

- 自研**独立 Agent Runtime**（观察→思考→行动循环、状态机、事件驱动），参考 UI-TARS `tarko` 框架：`ToolCallEngine` 策略模式（native/prompt/structured_outputs 三引擎）、事件流单一事实源，与编排框架完全解耦，可用 mock 全量单测（131 后端 + 5 前端测试）。
- 基于 **LangGraph** 实现 Supervisor 多智能体编排（Planner/Research/Vision/Image/Critic），条件路由 + Critic-refine 自动迭代收敛（带硬上限）。
- 基于 **MCP** 统一接入工具（stdio 真实 SDK + 多 transport 抽象），权限白名单、高危审批、超时、调用追踪。
- 设计**事件流驱动的 Observability**：17 种事件 → 全链路 Trace + Token/Cost/Latency 统计 + SSE 实时回放/断线重连。
- 实现 **Memory + RAG**（文档→分块→嵌入→向量检索→Agent 引用）+ **多模态**（VLM 图像理解/生成 + Critic 视觉自检）。
- 实现 **HITL**（高危操作审批）、JWT/RBAC/限流，Docker Compose 一键部署，评估 Benchmark。

## 面试高频问题（10 个）

1. **Agent Runtime 和 LangGraph 怎么分工？为什么不直接用 LangGraph 当 Runtime？**
   → Runtime 负责"单 Agent 怎么跑"（循环/状态/重试/事件），LangGraph 负责"多 Agent 怎么协作"（图/路由/checkpoint/interrupt）。解耦后 Runtime 可单测、可复用、可替换编排框架；LangGraph 节点只是 `wrap_agent` 薄壳。

2. **为什么事件流是唯一事实源？**
   → 所有行为序列化成事件（17 种）→ 前端渲染、记忆构建、持久化、回放、成本统计都从同一事件流派生，不建旁路状态；`MessageHistory` 每次迭代从事件流重建 LLM 消息。

3. **ToolCallEngine 三策略是什么？为什么需要？**
   → native（OpenAI function calling）/ prompt_engineering（工具内联 + `<tool_calls>` 标签解析）/ structured_outputs（JSON schema）。让不原生支持 function-call 的模型也能用工具，不改 Agent 代码——策略模式。

4. **模型层为什么不直接用 LangChain？**
   → 保持 Runtime 纯净、少依赖；薄封装 OpenAI 兼容 `chat.completions`（`ModelClient` 抽象），换模型 = 换 `base_url` + `model_id`，兼容 DeepSeek/Qwen/OpenAI。

5. **Critic 怎么保证 refine 收敛？**
   → 评分阈值 + 次数上限（`MAX_REFINE_ROUNDS`）+ 建议注入 Image Agent 提示词，闭环有硬上限防死循环。

6. **MCP 和直接调函数区别？为什么用 MCP？**
   → 统一协议，第三方零改造（stdio 子进程隔离、远程 SSE/HTTP），动态发现/过滤/超时。

7. **怎么算 Token 成本？怎么统计 Trace？**
   → 模型响应 `usage` + 单价表（input/output 分开计价）；Trace 从事件流落库（seq 支持回放），`build_trace` 现场聚合 latency/llm/tool/tokens/cost。

8. **Human-in-the-loop 怎么实现暂停/恢复？**
   → 状态机 `APPROVAL_PENDING`（ExecutionController）+ 审批门（`requires_approval` 工具未批准即阻止）+ 审批 API（approve/deny）+ 防并发。

9. **前端怎么消费 SSE 实时事件？**
   → `fetch` 流式读（非 EventSource，可加鉴权头）+ 逐行解析 `data:`（含 `[DONE]` 哨兵）；nginx 部署需 `proxy_buffering off`。

10. **这个项目哪里体现"Agent Infra"能力？**
    → Runtime 抽象、事件流、ToolCallEngine 策略、MCP 编排、Memory/RAG、Observability、HITL、Evaluation——覆盖 Agent 基础设施的完整链路。
