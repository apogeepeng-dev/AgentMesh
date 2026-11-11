# 项目代码生成规则（Build Rules）

> 本文档是**"如何从 `PROJECT_PLAN.md` 生成代码"**的执行规则，与 `PROJECT_PLAN.md`（"要建什么"）配套，回答"怎么建、每步怎么才算完成"。
>
> 适用范围：Multimodal Multi-Agent Platform 的全部代码生成过程。
> 本文档是代码生成的**唯一流程依据**；若与 `PROJECT_PLAN.md` 冲突，以本文档的流程为准，以 `PROJECT_PLAN.md` 的接口/架构为准。

---

## 🚩 当前进度与下一步（下次从这里继续，无需检索历史）

> 本区域是跨会话续接的**唯一入口**：每次阶段收尾都更新它，让 agent 直接读这里就知道做到哪、下一步做什么。

**已完成**：
- Phase 01 项目骨架 ✅（`8167948`）
- Phase 02 Agent Runtime ✅（`009e29d`）
- Phase 03 FastAPI Backend ✅（`fe107f5`）
- Phase 04 LangGraph Multi-Agent ✅（`9b350eb`）
- Phase 05 MCP / Tool System ✅（`81fd9b4`）
- Phase 06 Multimodal / VLM ✅（`e486ee3`）
- Phase 07 Image Generation + Critic ✅（`c4c5965`）
- Phase 08 Memory + RAG ✅（`3c115b2`）
- Phase 09 Observability ✅（`79bde6e`）
- Phase 10 Auth / RBAC / Security ✅（`1be3cd7`）
- Phase 11 Frontend ✅（`d7566a9`）
- Phase 12 Docker / Deployment ✅（`5fc3a92`）
- Phase 13 Evaluation / Benchmark ✅（`1a1eabe`）
- Phase 14 优化与展示 ✅（`de2a6c4`）

**✅ 全部 14 个阶段完成**（Phase 0 源码调研在规划阶段完成）。

**✅ 增强轮 R1–R3 完成**（真实能力接入）：
- R1 真实模型链路：`scripts/demo_real_chain.py`（真实 DeepSeek + RAG 工具调用全链路）+ API 端到端实测
- R2 真实图像后端：`HTTPImageProvider`（pollinations / OpenAI 兼容）+ 像素级启发式 Critic（无 VLM 也可用）
- R3 SQLite 持久化：`dao/sqlite.py` 落盘实现 + `AGENTMESH_DAO=sqlite` 环境变量切换（内存为默认，行为不变）

**✅ 迭代轮 S1 完成：Agent Runtime token 级流式**（细节见 `ITERATIONS.md` 2026-10-12）：
- 后端：`ModelClient.stream_chat` 契约（默认退化为「一次 chat + 适配成单个 chunk」，
  因此**一条代码路径**同时服务流式与非流式后端）+ `OpenAICompatibleClient` 真实 SSE +
  `StreamAdapter`（`runtime/core/runner/`，runner 四子组件之三）+ 两个延迟口径
  （`ttft_ms` 首个 chunk / `first_content_ms` 首个带内容）
- **顺带修掉一个被流式激活的真实缺陷**：推流 seq 与回放 seq 曾是两套编号，
  重连会跳过 `final_answer`；已统一为落库分配的那一套，并加回归测试
- 前端：`lib/chatStream.ts` 纯函数归约（打字机 + ReAct 协议剥离）+ 断线重连补放
- 实测数字：用户看到第一个字 **624–801ms**（非流式 1289–1492ms，提前 0.6–0.8s）；
  后端测试 `372 → 403`，前端 vitest `5 → 33`

**✅ 后续迭代 B 完成：任务停止链路**（细节见 git `60cc51c`）：
- `POST /api/tasks/{id}/stop`（幂等 202）+ `ExecutionController.abort_event`（可 await 的中止信号）
- 四层检查点：流式 chunk 间 / 每个工具前 / `_think` 后（不执行半截输出）/ 状态机终端态守卫
- `AgentSession.abort()` 先写 `SYSTEM{stop_requested}` 审计事件再置中止；前端加停止按钮
- 后端测试 `403 → 422`

**✅ 后续迭代 A 完成：RAG 接入产品主链路**（细节见 `ITERATIONS.md` 2026-10-21）：
- `app/rag/knowledge_base.py`：切块 → bge-m3 → 稠密+BM25 共用同一份 chunk → RRF → 可选重排，
  进程级单例；`AGENTMESH_KNOWLEDGE=off|auto|on` 三态开关
- `AgentService` 在知识库**有内容时**才注册 `knowledge_search`（空库注册是负优化），
  工具返回带 `《文档》 › 章节（页）` 溯源，答案可标注引用
- 知识库 API：`POST /documents`、`POST /search`、`GET /stats`（未启用返回 503 并说明怎么开）
- **顺带修掉离线加载的误导性报错**：传 repo id 会回连 Hub 超时，被报成"仓库缺 tokenizer"；
  改为先解析本地 snapshot 路径
- 实测：混合检索 **231ms** vs 加 CPU 重排 **15567ms（67×）** → 重排默认关闭；
  后端测试 `422 → 450`

**✅ 后续迭代 C 完成：生产级 HITL 闭环**（细节见 `ITERATIONS.md` 2026-10-21）：
- 高危工具标记（`write_workspace_file`）+ `ApprovalGate` 注入 + **真挂起/真恢复**：
  Agent 协程 `await` 决策，批准后从断点继续同一次工具调用
- 拒绝只拦该工具（模型收错误改道），不把任务判失败；超时按拒绝处理；
  等待与 `abort_event` 竞速，点"停止"也能收敛
- 审计：`approval_required` / `approval_decided` durable 事件 + `decided_by` / 延迟 / 拒绝原因
- 前端审批面板改为轮询并显示参数摘要（否则 Agent 挂起后看不到请求）
- 后端测试 `450 → 469`

**✅ 后续迭代 D 完成：多智能体接入产品链路**（细节见 `ITERATIONS.md` 2026-10-22）：
- `AgentSpec` 声明式注册表（提示词/执行环境/工具/结果键/节点轮数上限）
- **一任务一条事件流一套 seq**：所有节点共享注入的 `EventStreamProcessor`
- **修掉两个真 bug**：critic 契约不一致（`== "pass"` vs JSON）导致 refine 永远命中、
  每轮真生一次图；refine 从不注入 suggestions（等于同 prompt 重抽卡）
- 计划驱动路由（planner 一次调用产出步骤）+ 关键词兜底 + **按能力裁剪计划**
- 纯文本模型下 critic 走**像素级评审**（零 LLM 调用），只有客观缺陷才触发重做
- `TaskRunner` 抽象：`SingleAgentRunner` / `WorkflowRunner`，B 的停止可穿透图
- 后端测试 `469 → 516`；`AGENTMESH_WORKFLOW=off|auto|force`

**✅ 后续迭代 H 完成：Agent 评测套件**（细节见 `ITERATIONS.md` 2026-10-22）：
- **把"假成功率"换掉**：旧定义是"有 final_answer 就算成功"，现在是四维判分
  （状态 + 事实命中 + 工具行为 + 步数上限）+ 失败归因
- `judge.py` 纯函数，27 个单测覆盖每种失败模式（不真跑模型即可验证判分器）
- `agent_runner.py` 走 **AgentService 产品链路**（不是裸 Agent），从 durable 事件采集
- 离线模式 = 脚本化"完美模型"跑通除模型外全链路（框架回归保护，应接近 100%）
- 能力不可用的用例**跳过并记账**，不算失败
- 真实 DeepSeek 实测：**8/8 通过**，工具 p/r 0.750/1.000，平均 1111 token、$0.000186/用例
- 顺带修掉三个真缺陷：动作 JSON 夹在正文里导致动作不执行、`查一下当前时间`被判成检索任务、
  指标聚合漏算 token/cost
- 后端测试 `516 → 540`

**✅ 后续迭代 G 完成：ErrorHandler + AgentHooks**（细节见 `ITERATIONS.md` 2026-10-22）：
- **分类比重试次数重要**：`RETRYABLE`（429/5xx/超时/连接）/
  `CONTEXT_OVERFLOW` / `FATAL`（400/401/403/404/**未知**）/ `ABORTED`（用户停止不算错误）
- **流式已输出不重试**：`StreamInterrupted(emitted=...)` 让上层能判断而不是猜
- **单次运行总重试预算**：防止"每层各重试 3 次"叠成 9 次真实请求
- **动作默认不重试**（非幂等，重试=重复副作用），但仍计入熔断失败
- **单进程熔断**：连续失败到阈值快速失败（真实测到"一个请求都没发出去"）
- **AgentHooks 消费驱动**：可选回调 + `combine()` 组合；钩子抛异常不拖垮任务
- 真实网络验证：连接被拒 3 请求/2 重试/6.2s；401 仅 1 请求/146ms；熔断后 0 请求
- 后端测试 `543 → 589`

**✅ 后续迭代 F 完成：Token 预算**（细节见 `ITERATIONS.md` 2026-10-22）：
- **按消息组裁剪**：`assistant(tool_calls)` 与其 `tool` 结果是一组，绝不切开（切开上游 400）
- **system 与最近一轮永不裁**；锚点是最后一条**非空** user（运行时会在末尾追加空的观察占位）
- **优先压工具结果**（最长且可丢弃），不够再丢最老的中间组
- `AgentModel.context_window` + 模型窗口表；估算用字符数（2 字符/token）+ 只用 75% 窗口
- 上游 `context_length_exceeded` → 收紧到一半**只重试一次**
- 裁剪发 `SYSTEM{event: context_trimmed}`，加严发 `context_overflow_retry`（可回放）
- 真实 DeepSeek 三段验证：`24161 → 394 → 342` token，每段 API 均接受
- 后端测试 `589 → 610`

**✅ 后续迭代 I 完成：AgentBench（论文口径指标 + 单/多 Agent 消融）**（细节见 `ITERATIONS.md` 2026-11-11）：
- 指标对齐论文通用口径：**SR / pass@1 / pass^k（τ-bench）/ Tool P-R-F1（BFCL）/
  irrelevance detection（BFCL）/ step efficiency / cost-per-task / cost-per-success / p50-p95**
- **21 条任务 × 8 类 × 3 档难度**，每条带 Oracle 轨迹（`expected_tools` + `optimal_steps`）
- 每条跑 **3 次**才能算 pass^k 与 reliability gap；延迟用**墙钟**（trace 聚合不可信）
- 4 种故障注入（429 / 401 / 流式中断 / 上下文超长）——让 G/F 的能力有证据
- **消融实测**：单 Agent SR 0.9206 / pass^3 0.9048 vs 多 Agent 0.8571 / 0.7619；
  multi_step **+22.3pt**，但 p95 **+71.5%**、可靠性更差（gap 0.095 vs 0）
- 消融挖出产品缺陷：`direct` 节点没注册工具 → force 下工具任务 SR=0 → 修复后 0.833
- 任务集**变异自检**：每条断言逐项破坏，必须能判失败（防"装饰性断言"）
- 后端测试 `610 → 705 passed`（另 56 条参数化跳过）

**后续可选增强**（非必须，作为迭代方向）：
- 流式收尾：`assistant_streaming_tool_call` 默认关（同 tarko）；`first_content_ms` 未进 Trace 聚合
- 主题 2 上下文窗口与 Token 预算管理 / 主题 3 生产级 HITL / 主题 4 多智能体编排接入产品主链路
- 知识库剩余：增量入库不删旧 chunk（缺 `DELETE /documents/{id}`）、检索无元数据过滤、
  大文件入库是同步阻塞、重排轻量模型（mmarco）未验证
- 图像后端换自建 ComfyUI/diffusers（本地推理，无第三方依赖）
- DAO 再接 PostgreSQL/Redis/Qdrant（compose 已占位；SQLite 已先行落地）
- Playwright 浏览器 Operator（Demo 2 网页自动化）
- 完整评估集（§26 的 25 条）+ CSV 报告 + 真实模型跑 `run_eval`
- 前端补齐 Workflow 图 / Memory / Knowledge 面板 + 认证对接 + E2E 测试

---

## 0. 文档关系

| 文档 | 回答 | 何时用 |
|---|---|---|
| `PROJECT_PLAN.md` | 要建什么（架构/接口/类/阶段） | 每个模块生成前，读对应章节 |
| `BUILD_RULES.md`（本文档） | 怎么建（流程/规则/完成定义） | 全程遵守 |
| `BUILD_LOG.md` | 建到哪了（进度 + 决策日志） | 每阶段结束后追加一行 |
| `phases/phase-NN-summary.md` | 每阶段总结 | 每阶段产物 |
| `phases/phase-NN-dev-mentor.md` | 每阶段模块/功能详解 | 每阶段产物（dev-mentor 输出） |

---

## 1. 铁律（反幻觉核心原则）

1. **小步可验证，每步必须"能跑"**：每次只交付"一个模块 + 它的测试"，跑绿（`pytest` 通过 / `uvicorn` 启动 / import 无错）才算完成。**代码能运行是最强的幻觉过滤器**——语法错、import 错、缺方法跑一次全暴露。

2. **契约先行**：先写抽象接口 / dataclass（纯契约，无业务逻辑），再写实现。所有实现对着契约写、对着契约测。契约文件小、好审、稳定，是防止跨文件漂移的锚点。

3. **只读相关章节，不靠记忆**：写每个模块前，用 `Read` 只读 `PROJECT_PLAN.md` 对应章节（§5 Runtime、§9 MCP、§10 Operator、§14 Observability…），对着真实文本生成；**不把整份方案塞进上下文硬背**。

4. **git 回滚网**：当前目录不是 git 仓库，**Phase 1 第一步先 `git init`**，之后每个增量 commit。任何一步跑偏，`git checkout` 一键退回，不整段重写。

5. **测试即规格（test-as-spec）**：把每个阶段的"验收标准"直接写成 pytest 用例，先写测试或边写边测。测试是可执行的规格。

6. **不提前并行**：正确性优先的活，**禁止**一开始就用多 subagent 并行生成文件（会各自为政、接口更难对齐）。正确顺序：契约层先串行定死 → 之后确实独立的模块（不同 Operator、不同 MCP server）再考虑并行。

7. **只推进到绿**：任何一步不通过，就地修复，**不假装完成、不跳到下一步**。

---

## 2. 每阶段固定工作流（The Loop）

每个阶段（以及阶段内的每个增量）都严格按这个循环执行：

```
① 读     → Read PROJECT_PLAN.md 对应章节 + 已生成的契约/实现文件
② 契约   → 若本阶段含新抽象，先写接口/dataclass
③ 实现   → 生成本模块实现（单个文件或紧密相关的一组文件）
④ 测试   → 同步写 pytest 单测（对应验收标准）
⑤ 验证   → 跑 pytest / 启动检查，红→就地修，绿→继续
⑥ 提交   → git commit（一条清晰的中文 commit message）
⑦ 总结   → 写 phases/phase-NN-summary.md + 追加 BUILD_LOG.md
⑧ 讲解   → 调用 skill: dev-mentor，生成 phases/phase-NN-dev-mentor.md
```

> **粒度铁律**：步骤 ②-⑥ 的最小单位是"一个文件 + 它的测试 + 跑绿 + commit"。绝不跨多步跳。

---

## 3. 每阶段结束：总结 + dev-mentor 讲解（强制）

### 3.1 总结（`phases/phase-NN-summary.md`）

每阶段结束时生成，固定包含：

```markdown
# Phase NN 总结

## 与前一阶段的承接（承上）
- 前一阶段产出了什么、本阶段在此之上新增了什么模块/能力

## 完成内容
- 新建文件清单（相对路径 + 一句话职责）
- 关键接口 / 类签名
- 关键设计决策（为什么这么做）

## 验证结果
- pytest 结果（用例数 / 通过数）
- 启动检查 / import 检查结果
- 遇到并解决的问题

## 数据流（本阶段视角）
- 谁调用谁、数据如何流动（可配 mermaid）

## 当前不足（启下）
- 本阶段尚未完成 / 做得不够的部分，下一阶段将解决

## 下一步
- 下一阶段入口 + 前置依赖是否就绪
```

### 3.2 dev-mentor 讲解（`phases/phase-NN-dev-mentor.md`）

调用 **skill: dev-mentor**，对**本阶段完成的每个模块/功能**生成详细讲解，**必须覆盖**：

1. **职责与设计**：这个模块干什么、为什么这么设计、对应 `PROJECT_PLAN.md` 哪个章节/哪个 UI-TARS 源码映射。
2. **数据流向**：输入 → 处理 → 输出，谁调用谁、数据如何在模块间流动（用 mermaid 时序图/流程图标注）。
3. **技术栈 / 框架发挥的作用**：明确本模块用到的每个技术（FastAPI / LangGraph / MCP / pydantic / asyncio / Redis / PostgreSQL / Qdrant / Playwright / ComfyUI / SSE 等）**在这里承担什么角色、为什么选它、没有它会怎样、换成别的会失去什么**。
4. **关键代码路径**：指向具体文件 / 函数 / 类。
5. **承上启下**：开头说明与前一阶段的承接，结尾指出本阶段不足与下一阶段方向。

> dev-mentor 的产物是**独立讲解文档**，与代码同存于 `docs/phases/`，作为面试复习与"我懂这行代码为什么这么写"的证据。

### 3.3 存档位置约定

```
docs/
├── PROJECT_PLAN.md          # 方案（只读参考）
├── BUILD_RULES.md           # 本文档
├── BUILD_LOG.md             # 进度日志（每阶段追加一行：阶段/状态/关键决策）
└── phases/
    ├── phase-01-summary.md
    ├── phase-01-dev-mentor.md
    ├── phase-02-summary.md
    ├── phase-02-dev-mentor.md
    └── ...
```

### 3.4 阶段收尾清单（更新 BUILD_RULES + 承上启下）

每阶段结束后，除 §3.1/§3.2 外，还要：

1. **更新本文件顶部「🚩 当前进度与下一步」**：标记当前阶段已完成（含 commit），列出下一阶段 todo 增量清单，写明"下一步做什么"。
2. **确保 phase 文档承上启下**：开头承接前一阶段，结尾指出不足 + 下一阶段将解决什么。

> 目的：让用户下次直接说"生成项目"时，agent 读 BUILD_RULES 顶部即可续接，无需检索历史 transcript。

---

## 4. 分阶段构建计划（对齐 PROJECT_PLAN.md 的 Phase 1–14）

> Phase 0（源码调研）已完成。以下为代码生成阶段。**大阶段（如 Phase 2）必须拆成内部增量，按 §2 循环逐个交付**。
>
> **项目根目录**：`E:\code\AgentMesh`（项目名 AgentMesh）。代码全部生成在此目录下；`docs/`（方案/规则/phases）随项目一同入库。

| 阶段 | 目标 | 交付物（核心） | 验证方式（Definition of Done） |
|---|---|---|---|
| **P1** 项目骨架 | git init + 工程化地基 | `pyproject.toml`、`app/core/config.py`、`app/main.py`、`GET /api/health`、pytest 配置 | `uvicorn` 启动；`curl /api/health` 返回 200；pytest 空跑绿 |
| **P2** Agent Runtime | 自研执行内核 | 契约层 + 事件流 + ToolManager + ToolCallEngine + MessageHistory + ExecutionController + Agent 组装 | mock Model/Operator 跑通完整 Observe→Think→Act→Finish；单测全绿 |
| **P3** FastAPI Backend | 后端服务 | Task/Session/文件 + `run` + SSE 流 + AgentService 桥接 | API 创建任务并流式返回事件 |
| **P4** LangGraph | 多 Agent 编排 | WorkflowState + orchestrator 图 + 节点薄壳 + checkpoint | 图跑通 Planner→…→Final；refine 有上限 |
| **P5** MCP/Tool | 统一工具接入 | MCPClient（多 transport）+ mcp-servers + 权限/超时/追踪 | MCP server 工具被发现、调用、追踪 |
| **P6** Multimodal/VLM | 多模态推理 | 模型 image content + Vision Agent + OCR | 图片输入 → VLM 输出 |
| **P7** Image Gen + Critic | 图像生成闭环 | ComfyUI Operator + Image Agent + Critic + refine | 生成图 → Critic 评分 → 自动 refine |
| **P8** Memory + RAG | 记忆与检索 | 短期/长期/会话记忆 + RAG 管道（Qdrant） | 文档入库 → 检索 → Agent 引用 |
| **P9** Observability | 可观测 | TraceStore + usage/cost + 事件回放 | 一次任务完整 Trace 可查询 |
| **P10** Auth/RBAC | 安全 | JWT + 权限 + 限流 + 审批 | 未授权拒绝；高危操作触发审批 |
| **P11** Frontend | 前端（参考 UI-TARS UI + `ui-ux-pro-max` 设计） | React 页面（Chat/Trace/Workflow/审批/图预览） | 页面实时显示 Agent 事件流 |
| **P12** Docker/Deploy | 部署 | compose + nginx + 健康检查 | `docker compose up` 一键起 |
| **P13** Evaluation | 评估 | 评估集 + 指标脚本 | 跑出成功率/成本/latency 报告 |
| **P14** 优化与展示 | 求职收尾 | README + 3 Demo 录屏 + 简历/QA 素材 | README 含架构图 + Demo 可演示 |

### 4.1 Phase 2（Agent Runtime）内部增量拆解（大阶段拆分的范例）

大阶段必须拆成如下"一个文件 + 一个测试"的可验证增量，逐个走 §2 循环：

```
P2.1 契约层   → runtime/event/events.py + tool/base.py + operator/base.py + model/base.py
               ✅ python -c "import app.runtime" 无错
P2.2 事件流   → EventStreamProcessor + 单测（subscribe/send/get_events）
P2.3 ToolManager → 注册表 + 单测（注册/调用/异常捕获）
P2.4 ToolCallEngine → native/prompt/structured_outputs 三策略 + 单测
P2.5 MessageHistory → 事件→消息重建 + 单测（含 maxImagesCount 图像省略）
P2.6 context_engineer → 图像压缩 + @file/@dir 引用展开 + 单测
P2.7 ExecutionController → 状态机/abort/防并发 + 单测
P2.8 Agent 组装 → Agent/BaseAgent/AgentRunner/LoopExecutor/LLMProcessor/StreamAdapter
               ✅ 用 mock Model/Operator 跑通完整循环
```

其余大阶段（P3/P5/P8…）在进入时按同样方式现拆，写进当阶段的 summary。

---

## 5. 代码规范

- **语言**：Python 3.11+，全量类型注解（`from __future__ import annotations`）。
- **异步**：IO 边界（模型调用/工具/Operator/DB）一律 `async`；纯计算/解析同步。
- **抽象先行**：Runtime 依赖抽象接口（`Protocol` 或 `ABC`），具体实现注入，不反向依赖。
- **命名**：文件 `snake_case.py`；类 `PascalCase`；函数/变量 `snake_case`；常量 `UPPER_SNAKE`。
- **目录**：严格按 `PROJECT_PLAN.md` §18 的 Monorepo 结构，`runtime/`（引擎）与 `agents/`（实例）与 `workflows/`（编排）三者解耦。
- **模型边界**：Agent 只调 OpenAI 兼容 `chat.completions.create`（含 stream），图片 `data:image/...;base64` 内联；不引入 LangChain 包。**模型层必须兼容国内外主流模型**（OpenAI / DeepSeek / Qwen(DashScope) / Moonshot / 智谱 GLM 等），统一走 OpenAI 兼容协议，换模型 = 换 `base_url` + `model_id`，用 `app/models/registry.py`（Model Registry）管理。
- **UI 设计**：前端页面（Phase 11 及任何 mockup）**参考 UI-TARS Desktop 的界面风格**，并使用 **`ui-ux-pro-max` 设计技能**产出可视化设计稿后再写代码；参考其"聊天 + 实时 Trace"交互骨架，但不照搬 GUI 自动化布局。
- **测试**：pytest + pytest-asyncio；Runtime 测试 100% 用 mock Model/Operator，不依赖真实模型/环境（这是"解耦"的直接证据）。
- **工具链**：ruff（lint+format）+ mypy（类型检查）从 P1 就配上，纳入验证步骤。
- **commit**：一条中文 message，格式 `phase(NN): 模块名 — 一句话说明`。

---

## 6. "完成"的统一定义（Definition of Done）

一个阶段（或增量）只有同时满足以下**全部**才算完成：

- [ ] 代码已生成，且 `ruff` + `mypy` 通过
- [ ] 对应 pytest 用例全绿
- [ ] 已 `git commit`
- [ ] `phases/phase-NN-summary.md` 已写（含数据流）
- [ ] 已调用 dev-mentor 生成 `phases/phase-NN-dev-mentor.md`（含数据流向 + 技术栈作用）
- [ ] `BUILD_LOG.md` 已追加一行

任何一项未满足，**不得**进入下一阶段。

---

## 7. 执行约定（每次生成代码时的开场确认）

每次开始一个新阶段前，我会：

1. 先 `Read` `PROJECT_PLAN.md` 对应章节 + 上一阶段的 summary/dev-mentor；
2. 把本阶段拆成增量，更新任务列表（TaskCreate/TaskUpdate）；
3. 报告"本阶段范围 + 增量清单 + 验证方式"，**得到你确认后再动工**；
4. 逐增量执行 §2 循环，跑绿给你看；
5. 阶段末执行 §3（总结 + dev-mentor 讲解）。

> 除非你明确说"直接生成不用确认"，否则每个阶段动工前先对齐范围，避免跑偏返工。
