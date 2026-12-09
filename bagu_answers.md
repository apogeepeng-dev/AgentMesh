# 八股问答（AgentMesh 项目口径）

> 说明：Agent 部分优先按本项目真实实现回答；本项目没有涉及的，标注「本项目未涉及/未实现」并给出回答思路。每题控制在 1–2 句话，展开时用分号串联。

---

## 一、Agent

### 1. agent 是怎么设计的

**答：** 本项目把 Agent 拆成「自研 Runtime（单 Agent 执行内核）+ LangGraph（多 Agent 编排）」：Runtime 用 Observe→Think→Act 循环、`ExecutionController` 状态机和事件流驱动，模型/工具/环境都通过抽象接口依赖注入；LangGraph 只负责 planner→research/vision/image→critic 的图路由与评审回环。

### 2. 这条链路里，哪些是你写的、哪些是框架给的？

**答：** 自研的是 `runtime/`（Agent 主循环、事件流、ToolCallEngine、ToolProcessor、Memory/压缩、Skill、Subagent）、`workflows/` 的图与 supervisor、`services/`、RAG、Auth 和评测；框架提供的是 LangGraph 的 StateGraph/条件边/MemorySaver、FastAPI/Pydantic、MCP Python SDK、sentence-transformers 与 Qdrant 客户端。

### 3. 一条用户请求从进来到出结果：经过哪些模块、调了几次模型、事件在哪几个点产生？

**答：** `POST /api/tasks` → `/run` → `AgentService.run_task`（召回长期记忆、选单 Agent 或 workflow、回灌同 session 历史）→ 后台 `AgentSession` 跑 `Agent.run`：每轮 Observe 发 `environment_input`、Think 调一次模型并发 `assistant_message`（流式另有 streaming 事件）、Act 发 `tool_call/tool_result`，最终发 `final_answer` 和 `agent_run_end`。模型调用次数不固定，单 Agent 每轮 ReAct 一次，workflow 还要加 planner/critic/supervisor 的调用，图像任务常见 2–4 次。

### 4. 如果我把你的 runtime 整个删掉、只用 LangGraph，会丢什么？

**答：** LangGraph 只给「图/路由/checkpoint」，模型调用、工具协议适配（native/prompt/structured）、事件流单一事实源、上下文预算与摘要压缩、错误分类重试与熔断、流式适配、HITL 挂起恢复、中止穿透都会丢，得重新用 LangChain 组件或自己再写一遍。

### 5. runtime 和 workflow 的区别

**答：** Runtime 管「一个 Agent 怎么跑」（循环、模型、工具、状态机、事件），Workflow 管「多个 Agent 怎么协作」（图、条件路由、计划、checkpoint）；本项目刻意让 LangGraph 节点只是 `wrap_agent` 薄壳，换编排框架不影响 Runtime。

### 6. 为什么要涉及多个 agent 而不是由一个 agent 统一处理？

**答：** 多 Agent 用于把复杂任务拆成可并行的独立工作流（规划、检索、生图、评审各有独立上下文、工具白名单和提示词），减少单 Agent 的上下文污染和工具误选；但本项目 AgentBench 实测多 Agent 总体成功率 0.8571 低于单 Agent 0.9206，只在 multi-step 上 +22.3pt，所以默认单 Agent、复杂任务按需 delegation。

### 7. 主 agent 和子 agent 是如何通信的，采用什么方式通信，使用了什么协议，哪一方为 client/server？

**答：** 本项目是单进程内的异步函数调用：主 Agent 通过 `delegate_task/delegate_parallel` 工具调 `DelegationService`，再调 `SubagentRunner` 起子 Agent，子 Agent 只回摘要字符串，不走网络协议；若拆成远程，主 Agent 是 client、子 Agent 是 server，可用 A2A/JSON-RPC over HTTP 或 MCP 承载。

### 8. 不同 agent 的工具选择范围一样吗，如果不一样怎么隔离的？

**答：** 不一样：每个 `AgentSpec` 声明自己的工具（research 只有 `knowledge_search`，direct 只有只读工具，image 无工具），子 Agent 有角色级 `allowed_tools`，MCP 有 allow/deny，Skill 的 `allowed-tools` 也是按需激活；隔离在 `ToolManager` 层做白名单，模型根本看不到未授权工具。

### 9. 意图识别怎么设计的？

**答：** 本项目没有单独的分类模型，而是轻量启发式 + 规划器：`is_image_goal` 关键词判断图像，`_looks_like_research` + 知识库有无判断检索，`needs_delegation` 按交付物类别判断复杂度，能唯一确定计划时用 `preset_plan` 跳过 planner，否则让 planner 输出 JSON 计划并在解析失败时退回关键词规则。

### 10. 分层记忆有几层，哪几层，放哪里，短期记忆会不会占很大上下文，直接放本地可以吗，考虑多用户场景了吗？

**答：** 严格说两层：短期记忆是任务内事件流重建的 `MessageHistory`（在内存，每轮 `_think` 重建），长期记忆是 SQLite 的 `MemoryService`（`session/global` 作用域，`remember/recall` + 任务开始自动召回 top-5）。短期确实会占上下文，靠 `TokenBudget` 按消息组裁剪 + 可选 LLM 摘要压缩控制；放本地 SQLite 单机没问题，但当前 Task 没有 `user_id`，多用户需要补用户维度和隔离。

### 11. 不同层级记忆的检索时机分别是什么，用户画像包含哪些内容，画像需要更新吗，怎么更新？

**答：** 短期每轮 `_think` 都从事件流重建（不是「检索」而是重放），长期在任务开始时按 goal 自动召回 + 模型可随时调 `recall`；本项目没有用户画像层，若要加可存偏好、角色、历史任务、约束，更新方式为显式 `remember` + 定期 LLM 摘要 + 置信度/衰减，并让用户可查看和纠正。

### 12. resume 机制是什么？

**答：** 本项目有两类：HITL 审批时协程在 `ApprovalService.wait_for_decision` 上真正挂起，批准后继续执行同一个 ToolCall；SSE 用 `events?after=seq` 做断线续传，LangGraph 的 `MemorySaver` 是进程内 checkpoint，进程重启后的断点恢复尚未实现。

### 13. 该项目想进一步优化应该从哪些方面入手？

**答：** 按评测驱动：把 LangGraph checkpointer 持久化到 SQLite/PG 实现重启恢复、降低多 Agent 的 p95 延迟、把 MCP 工具选择做成检索/路由、补多租户与分布式限流/审批、扩大评测集并把 RAG 重排按成本开关；每一项都用现有 AgentBench/RAG 指标做前后对照，不凭感觉优化。

### 14. langgraph 如何定义中间件，中间件如何绑定到 langgraph？

**答：** LangGraph 核心没有 Web 框架那种 middleware，常见做法是把横切逻辑包成前置/后置节点、子图或节点函数装饰器（LangChain v1 的 `create_agent` 另有 before_model/after_model/wrap_tool_call 中间件）；本项目没在 LangGraph 层做中间件，而是在 Runtime 层用 `AgentHooks` + `wrap_agent` + `ApprovalGate/ToolProcessor` 统一注入，绑定点是 `AgentRuntime.create_agent`。

### 15. langgraph 如何挂载 tool，底层如何实现？

**答：** 常规做法是 `model.bind_tools(tools)` 把 schema 交给模型，模型返回 `tool_calls` 后由 `ToolNode` 执行、结果写回 `messages` 再由条件边回到模型；本项目没用 `ToolNode`，工具挂在每个节点的 Runtime Agent 的 `ToolManager` 上，由 `ToolCallEngine` 生成/解析 function calling 协议，LangGraph 只负责节点路由。

### 16. mcp 和 tool 的区别，同样是工具，从哪些维度判断该实现现成 MCP 还是 tool？mcp 本身的协议和通信方式了解吗？

**答：** 判断维度：是否跨应用/跨团队复用、是否需要进程或语言隔离、是否独立部署和升级、是否需要统一权限/审计、是否第三方生态；第三方/外部/多语言选 MCP，和业务强耦合、低延迟、同进程的选原生 Tool。MCP 本身是 JSON-RPC 2.0 协议，支持 stdio（子进程）、SSE、Streamable HTTP，client 发 `initialize/list_tools/call_tool`，server 返回结果。

### 17. mcp 是什么，实现方式有哪些，mcp 设计解决了什么场景？

**答：** MCP 是让 LLM 应用以统一协议接入外部工具和数据的开放协议，server 暴露 tools/resources/prompts，client 负责发现和调用；实现方式有 stdio 子进程、SSE、Streamable HTTP，解决的是 M 个应用 × N 个工具的重复集成、动态发现和权限边界问题。

### 18. 在使用一个 mcp 时，如何与大模型结合，如何调用？

**答：** 先 `list_tools` 拿到工具名/描述/JSON Schema，转成模型能理解的 function 定义随请求下发，模型选中后由 MCP client 发 `call_tool`，结果作为 tool message 回给模型继续推理；本项目 `MCPManager` 把 MCP 工具统一成 `mcp__server__tool` 的 Runtime Tool，走同一套 ToolProcessor 和审批门。

### 19. agent 中模型能力和框架设计哪个更重要？

**答：** 模型决定效果上限，框架决定能否稳定、可控、低成本地接近上限；工程上更该投入框架，因为换模型很容易，但工具协议适配、重试、上下文预算、审批和可观测性都得自己搭——本项目用框架能力补模型短板（如 prompt 引擎让不支持 function calling 的模型也能用工具）。

### 20. 多 agent 是用来处理什么的，如何运作？

**答：** 处理需要多角色、多交付物或可并行子任务的复杂请求（架构+实现+测试+评审、检索+生图+自检）；运作方式是 planner/supervisor 拆解与路由，子 Agent 各有独立上下文和工具、只回摘要，主 Agent 汇总，项目里同时有 LangGraph 节点式多 Agent 和 `delegate_task/delegate_parallel` 动态子 Agent 两种形态。

### 21. memory 空间管理，有哪些 memory 方案？

**答：** 常见方案：上下文窗口预算与裁剪、摘要压缩、短期/长期分层、向量记忆检索、KV cache、分层分页（MemGPT）、知识图谱、TTL/衰减；本项目落地的是 token 预算 + LLM 摘要压缩 + SQLite 长期记忆（关键词打分），后续可把长期记忆换成向量召回并加用户画像。

### 22. 上下文压缩怎么实现的，了解哪些实现的思路？

**答：** 本项目在 `_think` 前估算 token，超预算先让 `SummaryCompactor` 按完整消息组摘要（保留 system、最近一轮 user、最近 2 组），摘要以 `context_compacted` 事件快照持久化，失败回退 `TokenBudget.fit` 的确定性裁剪；其他思路有滑动窗口、分层摘要、历史检索（RAG over memory）、工具结果截断、LLMLingua、MemGPT 分页。

### 23. 当工具越来越多，上下文信息杂乱，agent 选工具容易出错，可以怎么优化？

**答：** 从「让模型看全部工具」改成「先缩小候选集」：按 Agent/角色做工具白名单、按意图路由或工具描述检索 top-k、用 `mcp__server__tool` 命名空间和简洁 schema、把长尾工具放进 Skill/子 Agent 按需加载；本项目还用 Tool-F1、参数违规率、越界调用率做评测，避免只凭感觉加工具。

### 24. 为什么使用 agent，而不是普通工具或者固定 workflow，agent 的额外价值是什么？

**答：** 普通工具和固定 workflow 适合步骤确定、输入结构化的任务；Agent 的价值是能在自然语言、信息不全时自主规划、选工具、根据观察纠错，代价是延迟、成本和不确定性更高。本项目的做法是「能确定就用 preset plan/固定图，开放任务才交给 Agent 自主决策」，不把 Agent 当万能。

### 25. 当用户只给自然语言或零散数据时，agent 应该如何选择工具？

**答：** 先用意图识别和工具描述做候选筛选（图像/检索/时间/文件等），再让模型基于 JSON Schema 和当前上下文选择；信息不足时优先调用只读工具补齐，或向用户追问，而不是猜一个写操作。本项目用关键词启发式 + planner + function calling 三层，写操作还加审批。

### 26. agent 如何确定工具的执行顺序和依赖关系？

**答：** 顺序由 planner 的步骤队列、模型一次返回的多个 `tool_calls` 顺序、以及 delegation 的 `depends_on` DAG 决定；`ToolProcessor` 串行执行并在每个工具前检查中止，`delegate_parallel` 才按 DAG 分波并行，没有额外的自动依赖推断。

### 27. 如果 planner 第一次制定的计划错了，如何纠正？

**答：** 本项目有三层纠偏：解析失败退回关键词规则并标 `degraded`，步骤无结果/失败时 supervisor 触发 `replan`（最多 `max_replans=2`），图像任务由 critic 给 `suggestions` 回到 image refine（最多 2 轮），同时 `max_steps=8` 兜底防死循环；所有决策写入 `plan_update` 事件可回放。

### 28. agent 中是否涉及纯数学计算，这些数学逻辑由谁实现？

**答：** LLM 只适合理解题意和列式，纯算术/大数/精确计算不应交给模型「心算」，应调用确定性工具（calculator、Python 沙箱、数据库/Excel 计算）；本项目当前没有专用数学工具，若涉及会让模型生成表达式后由工具执行并回传结果，避免把幻觉当答案。

### 29. skill 自进化进化的到底是什么，这个过程是离线还是在线？离线是靠定制任务吗？用户正常使用的同时 skill 在进化，会不会出现读写冲突？更新时会加锁吗，什么锁？

**答：** 本项目没有实现自进化，只有静态 `SKILL.md` 渐进装载；所谓自进化通常是更新 skill 的指令、触发描述和工具白名单（不是模型权重），离线靠人工/历史 trace 构造任务挖候选，在线从成功轨迹进候选池，都要过评测和人工审核再版本化发布。并发上用单写多读 + 不可变版本快照 + 原子替换/CAS（文件锁如 `fcntl/portalocker`，或 DB 乐观锁），运行中的 Agent 读旧版本，新请求读新版本。

### 30. langgraph 的节点如何传输数据，langgraph 靠共享 state 数据，是如何做到的？

**答：** LangGraph 用 `StateGraph(StateSchema)` 定义共享状态，节点签名 `(state) -> dict` 返回部分更新，框架按 schema 合并（未声明字段会被过滤）；本项目 `WorkflowState` 是 `TypedDict`，节点返回 `plan_steps/step_index/results` 等键，checkpointer 按 `thread_id` 保存状态。

### 31. 并行边 + 多节点操作一个 state 的结果会汇总到一个节点，state 如何汇总？

**答：** LangGraph 对同一字段的并发更新要靠 reducer（`Annotated[list, operator.add]` 或自定义函数）定义合并规则，没有 reducer 时并发写同一 key 会冲突/报 `InvalidUpdateError`；本项目主图是串行计划不开并行边，delegation 的并行用 `asyncio.gather` 收结果到字典，不共享 LangGraph state。

### 32. 使用 deepagent、langgraph、dify 完成一个文问数智能体如何设计方案，三种技术有什么区别？

**答：** 设计思路：schema/指标语义检索 → LLM 生成 SQL → 只读校验（SELECT-only、LIMIT、EXPLAIN、成本/超时）→ 执行 → 结果解释/图表 → 失败把错误回喂重试 → 评测用 execution accuracy；Dify 最快、低代码适合快速验证，LangGraph 控制力最强适合复杂编排和自建治理，DeepAgents 介于两者之间、自带 planning/subagent/filesystem 但要接受其抽象，选型看团队、时间和安全要求。

---

## 二、RAG

### 33. rag 的原理，粗排和精排分别怎么打分？

**答：** 离线把文档切块、embedding 入向量库，在线把 query 编码后召回相关块再交给 LLM；粗排用双塔余弦（或 BM25 词法分）快速取候选，精排用 cross-encoder 把 (query, chunk) 拼一起打分（logit 经 sigmoid）取 top-k。

### 34. chunk 大小怎么选的，有没有设置上下限？

**答：** 本项目主口径是定长 500 字、50 字重叠，结构切块器另有 max 400/min 80 token 的上下限和「不跨章节」约束；大小由评测选（500/50 基线稳定），太小丢上下文、太大稀释向量，需按语料和问题类型做对照。

### 35. rag 召回结果是怎样 ranking/reranking？

**答：** 稠密 bge-m3 top-20 + 中文 BM25（字符二元组）top-20 → RRF（k=60）按排名融合 → 可选 cross-encoder 20→5；因为重排池 20 > k=5，重排也会提升 Recall@5（0.8376→0.9487），但 CPU 上约 0.85s/查询，生产默认关闭或换轻模型/GPU。

### 36. tok-k 召回的对象是什么？

**答：** 召回对象是 chunk（带 doc_id、section_path、page、score 等元数据的切片），不是整篇文档；评测真值是 quote 级原文片段，与切块解耦，所以换切块策略不用重标。

### 37. 召回片段如何交给模型，由模型自己选择还是直接放进上下文？

**答：** 本项目直接由 `knowledge_search` 工具把 top-k 片段（带「《文档》› 章节（页）」编号）放进工具结果，模型看到后自行引用/综合，可以再次检索；不是先给模型一个候选列表让它单独挑，top_k 工具侧封顶 5。

### 38. 文档不拆分的 embedding 和拆分后的 embedding 结果有什么不一样？

**答：** 整篇向量会把多个主题平均进一个向量，长文还可能被模型截断，语义被稀释、召回粒度粗；切块后每个向量更聚焦、可带章节/页码元数据，召回更准，但会丢跨块上下文，所以要用重叠、breadcrumb、small-to-big 补偿。

### 39. 一个文档做向量化和一个文档的一个块做向量化产生的结果维度是否一样？

**答：** 只要用同一个 embedding 模型，整篇和单块的向量维度就一样（bge-m3 都是 1024 维），维度由模型定义、与输入长度无关；不一样的是向量表示的质量和可解释性。

### 40. 向量检索这块主要调整、优化了哪些？

**答：** 做了 bge-m3（1024 维、L2 归一化）、500/50 切块、稠密+BM25 混合、RRF、cross-encoder 重排、candidate_k=20，并用 234 条 quote 级标注做四臂消融（Recall@5 0.8376→0.9487）；工程上评测用内存精确检索保证可复现，生产用 Qdrant ANN + payload 过滤，重排按延迟收益开关。

### 41. 用户上传 pdf 后，文档解析，分片，向量化和存储的流程？

**答：** pypdf 逐页抽取（单页失败降级为空）→ 两级清洗去页眉页脚水印 + 质量门禁（文字页≥60%、页均≥200 字）→ 4 路标题信号还原章节/页码 → 500/50 切块并生成 `embed_text`（章节面包屑+正文）→ bge-m3 编码为 1024 维归一化向量 → 向量库 upsert（InMemory/Qdrant）+ BM25 索引；当前是请求内同步完成。

### 42. 大文档上传过程中如果网络中断，如何保证上传可以恢复？

**答：** 本项目目前是同步入库，没有断点续传；要支持可做分片上传（tus/对象存储 multipart）+ `upload_id` + 每片 checksum/ETag，客户端按已上传 offset 续传，服务端以 `document_id` 幂等、临时文件合并后再异步入库，并暴露上传/索引进度接口。

### 43. 为什么使用向量数据库，而不是只使用关键词检索？

**答：** 关键词只能匹配字面，无法处理同义、改写、跨语言和语义相近的表达；向量检索用 embedding 的语义相似度补这块，但数字/型号/专名又是关键词更强，所以本项目用稠密+BM25 混合而不是二选一。

### 44. embedding 模型怎么保证它在你这个场景下效果足够好，embedding 转向量的原理？

**答：** embedding 把文本映射到高维向量，训练目标让语义相近的文本向量余弦更大（对比学习），bge-m3 在中英多语言检索上表现好、支持 1024 维/8192 长度；本项目用 234 条真实标注的 Recall@1/@5、MRR、nDCG 和随机基线验证它在本语料上的效果，并用 badcase 归因决定是否换模型/微调/加混合检索。

---

## 三、Docker

### 45. docker pull 的作用？

**答：** 从镜像仓库按层下载镜像到本地，供 `docker run`/compose 使用；只拉缺失层，tag 决定版本。

### 46. 如果要把宿主机内容挂载到容器中，应该怎么做？

**答：** `docker run -v /host/path:/container/path:ro` 或 compose 里写 `volumes: - ./host:/container`；开发用 bind mount，生产数据用 named volume，注意权限和路径（Windows 用 Docker Desktop 共享盘）。

### 47. docker compose 主要用于什么场景？

**答：** 单机多容器编排：用 YAML 定义服务、网络、卷、环境变量和依赖，一条 `docker compose up` 起前后端/数据库/缓存，适合开发、测试和小型部署。

---

## 四、Git

### 48. 合并代码时出现冲突，应该怎么解决？

**答：** 先 `git fetch`/`pull` 确认冲突文件，打开标记（`<<<<<<<` / `=======` / `>>>>>>>`）逐段合并，跑测试后 `git add` + `git commit`（rebase 则 `git rebase --continue`）；不确定时用 `git merge --abort`/`git rebase --abort` 回到干净状态，别强推覆盖别人。

### 49. 如果需要回退代码，用哪些命令？

**答：** 已推送用 `git revert <commit>` 生成反向提交；本地未推送可用 `git reset --soft/--mixed/--hard` 回退指针（hard 会丢工作区改动）；只想恢复某文件用 `git restore`，误操作可用 `git reflog` 找回。

### 50. git revert、git reset、git rebase 有什么区别？

**答：** revert 是「新增一个反向提交」，不改历史，适合公共分支；reset 是移动当前分支指针，改写本地历史，hard 会丢改动；rebase 把当前分支提交重放到新基底上，历史线性但会改 commit hash，别对已共享分支 rebase。

---

## 五、Linux 基础

### 51. 平时用哪些 linux 命令，分别用于解决什么问题？

**答：** `ls/cd/pwd` 看目录，`grep/find` 搜内容/文件，`tail -f` 看日志，`ps/top` 看进程，`df/du` 看磁盘，`ss/lsof` 看端口，`chmod/chown` 权限，`tar/zip` 打包，`systemctl/journalctl` 服务与日志，`curl/ssh/scp` 网络与传输。

### 52. 如何查看当前进程及其资源占用？

**答：** `ps aux` 快照、`top/htop` 实时、`pidstat -p <pid> 1` 看单进程 CPU/内存/IO、`/proc/<pid>/status` 看详情；容器里用 `docker stats`。

### 53. 如何查看磁盘空间使用情况？

**答：** `df -h` 看文件系统使用率，`du -sh *` 看目录占用，`ncdu` 交互式排查，`lsblk` 看块设备；inode 满用 `df -i`。

### 54. 如何查看端口被哪个进程占用？

**答：** `ss -lntp | grep :8000` 或 `lsof -i :8000`（Windows 用 `netstat -ano | findstr :8000` + `tasklist`），找到 PID 后 `kill`/`taskkill`。

### 55. kill -9 的含义是什么？

**答：** 发送 SIGKILL，强制终止进程，进程无法捕获、不会做清理（临时文件/连接/事务可能残留）；先试 `kill -15`（SIGTERM）优雅退出，`-9` 是最后手段。

### 56. 在 Vim 中如何跳到最后一行，进入编辑模式并粘贴外部文本？

**答：** 正常模式 `G` 跳最后一行（`gg` 第一行），`i/a/o` 进入插入模式，粘贴前 `:set paste` 避免自动缩进，正常模式 `p` 粘贴（或 `"+p` 从系统剪贴板），完成后 `Esc :wq`。

---

## 六、Python

### 57. python 中的 await 的用法，断点打到 await 所在的一行，await 后面的代码会不会执行？

**答：** `await` 挂起当前协程、把控制权交回事件循环，等被 await 的协程完成后再恢复；断点停在 `await` 行时，后面的代码还没执行，恢复后才会执行，若抛异常/被取消则可能不执行。

### 58. python 对象实例化如何申请内存？

**答：** Python 对象由解释器在堆上分配（CPython 用小对象分配器 pymalloc/arena），`__new__` 负责创建实例，`__init__` 负责初始化；内存回收靠引用计数 + 分代 GC，可用 `sys.getsizeof`/`id` 观察。

### 59. python 中的 `__init__` 在创建和初始化中做什么？

**答：** `__new__` 在实例创建阶段分配并返回对象，`__init__` 在对象已存在后初始化属性、返回 None；所以 `__init__` 不能创建对象，重写 `__new__` 才能控制不可变类型/单例等的创建。

### 60. python 对象的引用计数如何管理？

**答：** 每个对象有 `ob_refcnt`，赋值、传参、放进容器等增加引用，离开作用域/重新赋值/容器销毁减少引用，归零立即释放；循环引用由分代 GC（标记-清除）兜底，`sys.getrefcount` 可查看（会临时 +1）。

### 61. 电脑从开机上电到操作系统完成启动，经历什么过程？

**答：** 上电 → BIOS/UEFI 自检并选启动设备 → bootloader（GRUB/Windows Boot Manager）加载内核 → 内核解压、初始化硬件和驱动 → 挂载根文件系统、启动 init/systemd → 拉起服务并进入登录界面。

### 62. 关机前的快照或历史状态保存在哪里？

**答：** 休眠（hibernate）把内存写入磁盘的 swap/hiberfil.sys，睡眠（sleep）只保持内存供电；系统日志在 journald/事件查看器，应用状态由各自持久化，虚拟机/文件系统快照则是另一层（快照文件/CoW）。

---

## 七、Redis

### 63. 缓存三件套，击穿穿透雪崩，掌握是什么以及解决方案？

**答：** 穿透：查不存在的数据打穿到 DB，用布隆过滤器/空值缓存/参数校验；击穿：热点 key 过期瞬间大量请求打到 DB，用互斥锁/逻辑过期/热点永不过期；雪崩：大量 key 同时过期或 Redis 宕机，用随机 TTL/多级缓存/高可用集群/限流降级。

### 64. 缓存与数据库一致性，为什么删除缓存不是更新，为什么不能先删除缓存，数据库更新失败怎么办？

**答：** 一般用「先更新 DB 再删除缓存」（Cache-Aside），删除而不是更新是为了避免并发写导致旧值覆盖新值、也减少无效写；不能先删缓存再更新 DB，因为读请求可能在删后、更新前把旧值重新加载进缓存。DB 更新失败要重试/补偿（消息队列、binlog 订阅）并给缓存 TTL 兜底，强一致场景用分布式锁或直接读 DB。

### 65. redis 持久化方式，rdb 和 aof？

**答：** RDB 是定时 fork 快照，文件小、恢复快，但可能丢最后一次快照后的数据；AOF 追加写命令，`everysec` 最多丢 1 秒，文件大、恢复慢，需 rewrite；生产常用 RDB+AOF 混合，兼顾恢复速度和丢数据窗口。

### 66. redis 常见的数据类型，以及底层架构？

**答：** String（SDS）、List（quicklist）、Hash（listpack/hashtable）、Set（intset/listpack/hashtable）、ZSet（listpack/skiplist+dict），还有 Bitmap、HyperLogLog、Geo、Stream；小数据用紧凑编码，超过阈值转哈希表/跳表。

### 67. redis 为什么那么快？

**答：** 纯内存、单线程无锁（6.0 起 I/O 多线程但命令执行仍单线程）、epoll I/O 多路复用、高效数据结构、RESP 协议和 pipeline 减少 RTT；瓶颈通常在网络和 CPU 单核，不是磁盘。

### 68. 分布式锁的实现方式？

**答：** `SET key unique_value NX PX ttl` 抢锁，释放时用 Lua 比较 value 再删除，避免误删别人的锁；锁过期问题用 watchdog 续期（Redisson），多节点强一致可用 RedLock（仍有争议）或 etcd/ZK/DB 唯一键。

### 69. redis 高可用，主从复制，哨兵模式，redis 集群？

**答：** 主从复制做数据冗余和读扩展（异步，可能丢少量写）；哨兵监控+自动故障转移（quorum 选主）；Cluster 用 16384 slot 分片、gossip 通信，支持水平扩展但多 key 操作受限；按数据量和一致性要求选。

### 70. redis 内存淘汰策略？

**答：** `noeviction`（默认，写满报错）、`allkeys-lru/lfu/random`、`volatile-lru/lfu/random/ttl`；LRU/LFU 是近似采样实现，不是全局精确；选型看是否允许淘汰无 TTL 的 key 以及访问分布。

### 71. redis key 过期策略？

**答：** 惰性删除（访问时检查）+ 定期删除（周期性随机采样过期 key），不会为每个 key 起定时器；主从下过期由主节点驱动删除、从节点等主节点 DEL，RDB/AOF 也会处理过期。

### 72. 热点 key 和大 key？

**答：** 热点 key：本地缓存/多级缓存、读副本、key 拆分、限流，避免单分片打满；大 key：拆分（hash 分桶）、压缩、避免 `hgetall`/`keys`，用 `scan` 渐进遍历，监控 `redis-cli --bigkeys`/`--hotkeys` 并设 TTL。

---

## 八、RabbitMQ

### 73. rabbitmq、kafka、rocketmq 对比？

**答：** RabbitMQ 基于 AMQP，低延迟、路由灵活（exchange/binding）、单条 ack，吞吐中等；Kafka 是分区日志，高吞吐、可回放、顺序性强，适合流式/日志；RocketMQ 兼顾高吞吐与金融级特性（事务消息、顺序、延迟、重试），国内生态好。

### 74. 消息队列的作用和使用场景？

**答：** 解耦生产者与消费者、异步削峰、最终一致性（事务消息/本地消息表）、广播/事件驱动、延迟和重试；典型场景有订单异步处理、通知、日志、数据同步。

### 75. 如何保证消息队列的可靠性？

**答：** 生产者 confirm/return + 持久化 exchange/queue/message + 消费者手动 ack + 失败重试/死信队列 + 集群/镜像或 quorum queue；关键业务还要本地消息表/事务消息保证「发消息」和「落库」一致。

### 76. 如何防止消息重复消费（幂等性）？

**答：** MQ 一般是 at-least-once，消费端做幂等：业务唯一键/数据库唯一索引、Redis `SETNX` 去重、状态机只允许合法迁移、消费记录表；ack 放在业务处理成功之后，失败可重试。

### 77. 消息积压会发生什么问题，如何解决？

**答：** 积压会占内存/磁盘、拖高延迟，甚至触发流控/磁盘告警/OOM；解决是加消费者并行度、优化单条处理、批量消费、分区扩容、临时转存/降级，并监控 lag 和磁盘水位。

### 78. 消息队列算哪种设计模式？

**答：** 本质是生产者-消费者/发布-订阅（观察者）模式，配合队列做缓冲；也可以看作管道-过滤器、中介者（broker 解耦双方）。

### 79. rabbitmq 的底层框架是什么样的？

**答：** Erlang/OTP 实现，AMQP 0-9-1 模型：vhost → exchange → binding → queue → consumer，channel 复用 TCP 连接，支持 ack、prefetch、持久化和集群；现代高可用用 quorum queue（Raft）替代镜像队列。

### 80. rabbitmq 的交换机类型？

**答：** direct（按 routing key 精确匹配）、topic（通配符 `*`/`#`）、fanout（广播）、headers（按消息头匹配），另有默认交换机（按队列名直投）和死信交换机。

---

## 九、后端数据库

### 81. 后端数据库核心有哪些表，向量数据库主要存什么？

**答：** 项目关系库核心是 `tasks`（goal/model/status/session）、`sessions`（会话标题）、`events`（task_id+seq、type、JSON data，用于回放/Trace），长期记忆另有 `memories` 表；向量库存每个 chunk 的向量 + payload（正文 `text`、doc_id、chunk_id、section_path、页码、token_count 等元数据），不存整篇文档和 Agent 状态。
