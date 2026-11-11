# 迭代与面试素材日志

> **记录粒度**：一条记录 = 一个**功能主题包**（一个新能力），不记微小编码改动。附带的小修补并入所属主题的改动清单，**不单独成条**。
> **改动纪律**：一次只改一个主题，改完即停；每条记录必须附**改动清单**（文件 + 位置 + 改了什么 + 为什么）。
> **判定标准**：这个改动能否回答 —— ①为什么这么选（替代方案+判据）②数字是多少（评测）③踩了什么坑（badcase+修法）？能答任一即记录。
> **追加规则**：最新日期在最上；同一天的多次改进追加到同一天之下。
> **口径纪律**：三档如实标注 —— `已跑通` / `接口就绪未接主链路` / `仅设计`。未测就写"未测"，绝不编造数字。

## 功能主题包进度

> 只有"能写成简历 bullet + 有对外行为变化 + 有数字"的能力才占一行。附带修复项不在此表。

| # | 主题包 | 状态 | 关键数字 | 对应 JD 条目 |
|---|---|---|---|---|
| 1 | RAG 知识增强链路（骨架 → 可用） | ✅ 已接入产品主链路（Agent 工具 + 知识库 API）；重排默认关闭 | 检索 231ms（混合）/ 15567ms（CPU 重排，67×）；端到端答案带《文档》（页）引用 | 第 5 条 |
| 2 | 上下文窗口与 Token 预算管理 | 未开始 | — | 第 3 条 |
| 3 | 生产级 HITL（挂起-恢复-单次授权-审计） | ✅ 挂起-恢复闭环已跑通（内置高危工具触发）；审批历史仍为内存、多实例唤醒待做 | 拒绝后无副作用、任务不失败；决策延迟约 22ms | 第 3/8 条 |
| 4 | 多智能体编排接入产品主链路 | ✅ 已接入（off/auto/force）；断点恢复未做、无附件上传、无并行分支 | 516 passed；一次任务一套 seq；停止可穿透图 | 第 4 条 |
| 7 | Token 预算（横向支撑） | ✅ 按消息组裁剪 + 压缩优先 + 超长加严重试；估算非精确、无摘要压缩、尾部超预算仍照发 | 24161 → 394 → 342 token 三段真实 API 均接受；610 passed | 通用 |
| 6 | ErrorHandler + Hook（横向支撑） | ✅ 四类错误分类 + 总重试预算 + 单进程熔断 + 消费驱动钩子；CONTEXT_OVERFLOW 仅归类未处理、无 jitter、钩子未接入产品 | 连接被拒 3 请求/2 重试/6.2s；401 仅 1 请求/146ms；熔断后 0 请求 | 通用 |
| 5 | 评测体系（横向支撑） | ✅ AgentBench 已跑通（21 条 × 3 次 × 2 配置，论文口径指标）；无语义判分、样本仍偏小、温度未固定 | 单 Agent SR 0.9206 / pass^3 0.9048；多 Agent 0.8571 / 0.7619；multi_step +22.3pt 但 p95 +71.5% | 通用（L3 证据来源） |
| — | 真实语料接入（PDF 解析/清洗/自动标注） | 🟡 链路已通；标注缺陷过滤待补 | 6 篇→纳入 4 篇/80 块；泄漏拦 6/32 | 第 5 条 |
| — | 文档结构解析与语义切块 | 🟡 三信号识别 + 结构化 chunk 已完成；表格、层级校验待做 | 4 篇真实文档跨节违规 0；NIO 544 chunks | 第 5 条 |
| 6 | 流式体验与可观测性升级 | 🟡 token 级流式已跑通（后端 + 前端）；流式工具调用参数事件默认关；TTFT/TTLT 已真实测量 | 首个带内容 624–801ms（比非流式提前 0.6–0.8s）；TTFT 口径差 4.1–5.1× | 第 3 条 |
| 7 | 供应链垂直场景（集大成） | 未开始 | — | 第 6/8 条 |

## 面试素材索引

| 主题 | 一句话卖点 | 关键数字 | 日期 |
|---|---|---|---|
| 消融前先排除 bug | 多 Agent 工具任务 SR=0，差点写成"架构劣势"；实为 direct 节点没工具 | 修复后 0 → 0.833 | 2026-11-11 |
| 延迟一直是 0 | 依赖 trace 聚合不可靠；改墙钟计时 | 首次得到 p50/p95 | 2026-11-11 |
| micro ≠ macro | SR 按运行算、pass@1/pass^k 按任务算，混用会让结论反向 | 单测钉了反例 | 2026-11-11 |
| 成本要看两个数 | cost-per-task −6% 但 cost-per-success +1%，只看前者会得错误结论 | $0.000185 vs $0.000174 | 2026-11-11 |
| 裁剪必须按「消息组」 | 切开 assistant(tool_calls) 与其 tool 结果 → 上游 400 | 真实 API 三段验证均接受 | 2026-10-22 |
| 空占位抢占保护位 | "最后一条 user"可能是空的观察占位 → 真问题被裁掉 | 锚点改为最后一条**非空** user | 2026-10-22 |
| 「跑通」不等于「验证」 | demo 首次报"完成、0 次裁剪"，其实历史只有 99 token | 改为强制触发的三段验证 | 2026-10-22 |
| 流式不可重试的判据 | 已吐字后重试会让用户看到重复正文；`StreamInterrupted` 带上 `emitted` | 已吐字 → 1 次请求即失败 | 2026-10-22 |
| 一次性生成器不能重放 | 重试时若复用旧生成器，第二次拿到空流并**静默成功** | 每次尝试重建生成器 | 2026-10-22 |
| 重试也要算总账 | 每层各重试 3 次会叠成 9 次请求；改单次运行总预算 | 预算跨调用累计 | 2026-10-22 |
| 假成功率的诱惑 | 断言只查"答案里有图字"，结果图没生成也判通过；改为必须有 screenshot 事件 | 1 例被抓 | 2026-10-22 |
| 动作 JSON 夹在正文里 | 严格 json.loads 失败 → 整段当纯文本 → 动作不执行；改为扫描嵌入对象 | 图从 0 张变 1 张 | 2026-10-22 |
| 判分器要能单测 | 四维判分写成纯函数，每种失败模式构造数据断言，不真跑模型 | 27 例单测 | 2026-10-22 |
| 成本为 0 很可疑 | `aggregate` 忘算 token/cost，"0"看起来却合理 | 1111 token / $0.000186 | 2026-10-22 |
| 多智能体烧钱 bug | critic 判字面量 `pass` 而提示词要求 JSON → refine 永不过、每轮真生图 | 每任务多 1 次生图 | 2026-10-22 |
| 无效 refine | 评审建议从不传给下一轮，"refine"= 同 prompt 重抽卡 | 建议进第二/三轮提示词 | 2026-10-22 |
| LangGraph 静默丢键 | 未在 TypedDict 声明的 state 键会被静默丢弃，不报错 | `final_result` 恒为空 | 2026-10-22 |
| 像素评审的边界 | "低饱和"是风格不是缺陷；只有客观缺陷才值得重做 | 1×1 图触发、纯色图不触发 | 2026-10-22 |
| 预设计划省调用 | 意图明确时跳过 planner，不再为"要不要生图"付一次 LLM | 纯图像任务少 1 次调用 | 2026-10-22 |
| HITL 挂起语义 | 高危工具让 Agent **真的停在原地**，批准后从断点继续同一次调用 | 挂起期任务仍 running；决策延迟 22ms | 2026-10-21 |
| 拒绝 ≠ 失败 | 拒绝一个工具只拦这次调用，模型收错误改道，任务仍 finished | 拒绝后文件未生成 | 2026-10-21 |
| 审批的两个收敛口 | 超时按拒绝处理 + 等待与 abort_event 竞速（否则任务永久挂住） | 0.05s 超时 → expired | 2026-10-21 |
| 会"说谎"的 demo | 契约变更后 demo 仍打印"已批准放行"而工具其实被拦；重写为断言副作用 | 文件是否存在 | 2026-10-21 |
| 重排的真实成本 | CPU 上 bge-reranker-v2-m3 单查询 **15.6s**，混合检索只要 **231ms**——重排默认关闭 | 231ms → 15567ms（67×） | 2026-10-21 |
| 离线加载误导性报错 | 传 repo id 会回连 Hub，超时被报成"仓库缺 tokenizer"；改为先解析本地 snapshot | 本地路径 vs repo id 对照 | 2026-10-21 |
| 空知识库不该注册工具 | 空库注册了只会白跑一轮工具调用拿到"未找到" | 空库/有库两种断言 | 2026-10-21 |
| 流式重连编号 | 推流与回放两套 seq，重连会**跳过 final_answer**；统一为落库分配的那一套 | 对每条 durable 事件重连都能对上 | 2026-10-12 |
| TTFT 口径 | 只记"首个 chunk"会把用户等待**虚低 4.1–5.1 倍**，改为两个口径都报 | 138–186ms vs 624–801ms | 2026-10-12 |
| 流式协议剥离 | ReAct 下助手正文就是动作 JSON，必须保证半截 JSON **一个字都不泄漏** | 对每个前缀断言过 | 2026-10-12 |
| 纯文本模型多模态兼容 | 发现纯文本模型收到 `image_url` 会 400，用 `max_images_count=0` 隔离截图 | 未测 | （回溯补录） |
| ReAct 文本协议的历史消息陷阱 | ReAct 助手消息缺 `tool_calls` 字段会导致 OpenAI 兼容接口 400，改用 THINKING 事件承载动作状态 | 未测 | （回溯补录） |
| 图像意图兜底 | 纯文本模型对 JSON 动作协议遵循率不稳定，加兜底强制生成保证"必然出图" | 未测 | （回溯补录） |
| 事件流单一事实源 | 前端渲染/记忆重建/持久化/成本统计全部从同一事件流派生，无旁路状态 | 17 种事件 | （回溯补录） |
| 检索评测体系 | 自建评测时发现 Recall@5 虚高（随机基线 62.5%），扩语料 + 加随机基线列与 k 扫描修正 | Recall@1 0.588 vs 随机 0.063 | 2026-10-08 |
| 标注与分块解耦 | 相关性按原文片段标注而非 chunk id，使分块策略可变而数据集不失效 | — | 2026-10-08 |
| 真实语料准入 | 用"文字覆盖率"而非文件格式判断文档可用性（有字体表 ≠ 有文字） | 6 篇纳入 4 篇 | 2026-10-08 |
| 清洗分级与预算 | 清洗器曾把全文删成空字符串，改为分级清洗 + 非对称移除预算 | 水印页移除 21.2% 未降级 | 2026-10-08 |
| 自动标注质检 | LLM 出题 + 三道自动校验；人工抽检又发现三类自动校验抓不到的缺陷 | 泄漏拦 6/32；供应商管理类 Recall 仅 0.143 | 2026-10-08 |
| 结构感知切块 | 目录锚定 + 编号 + 版式三信号识别章节，保证 chunk 不跨节 | 跨节违规 0；NIO 470→221 标题、1002→400 token | 2026-10-08 |
| 职责边界教训 | 结构层重复做页脚过滤，把中文正文整段吃掉；删掉后由 cleaner 单点负责 | — | 2026-10-08 |
| 字号不可用 | 先用验证推翻"按字号识别标题"：pypdf 的 font_size 恒为 1.0 | — | 2026-10-08 |
| 控制变量救回结论 | 首版对照得出"结构切块更差 12.5pp"，追查发现差距全部来自重叠 | 去掉重叠定长即 0.2917→0.2083 | 2026-10-08 |
| 重叠的两个坑 | 按整段携带永不生效；按尾部携带会突破尺寸上限，改为放不下就放弃 | 结构 623→664 chunks，R@5 0.1667→0.2083 | 2026-10-08 |
| 层级一致性 | 编号命名空间 + 脚本一致性校验，修掉跨语言与错挂父级 | 跨节违规恒为 0 | 2026-10-08 |
| 真实 embedding | 占位哈希换成 bge-m3 本地模型（批量编码 + 懒加载单例） | R@5 0.2917→0.7917、MRR 3.1× | 2026-10-08 |
| 权重文件名陷阱 | 按惯例过滤 *.safetensors，导致"下载成功"只有 42MB——bge-m3 权重是 pytorch_model.bin | 2166MB 权重 | 2026-10-08 |
| Qdrant point id 约束 | 只接受整数或合法 UUID，用确定性 UUIDv5 映射保留可读 chunk id | 11 个契约测试先红后绿 | 2026-10-08 |
| 向量库契约测试 | 同一批用例跑两个实现并要求指标逐位一致，抓出 upsert 语义不一致 | memory/qdrant 指标完全相同 | 2026-10-08 |
| 检索延迟口径 | 151ms→68ms，但含查询编码约 60ms；报延迟必须说清包含什么 | Qdrant 2.2× | 2026-10-08 |

---

## 记录模板（复制使用）

```markdown
## YYYY-MM-DD

### [模块名] 一句话主题

> 本次只改这一个模块/功能。范围内没碰的、范围外发现的问题，写进"待办 / 残留风险"。

- **变更类型**：新增能力 / 重构 / 缺陷修复 / 性能优化 / 评测建设 / 领域迁移
- **背景与问题**：
- **候选方案与取舍**：
- **实现要点**：
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  |  |  |  |  |

- **验证与数据**：
- **踩坑与改进**：
- **⭐ 面试可用点**：
- **待办 / 残留风险**（本次故意没改的）：
- **相关文件**：
```

---

## （回溯补录）

> 以下条目来自代码注释中已存在的真实经验，先补录占位，**细节与数字待从 git 历史补全**。
> 它们是目前项目里最有面试价值的三条"真踩过坑"的证据。

### [Runtime / 模型层] 纯文本模型收到 image_url 直接 400

- **变更类型**：缺陷修复（兼容性）
- **背景与问题**：图像生成链路把生成结果作为 `screenshot` 类型的 `ENVIRONMENT_INPUT` 事件推给前端，`MessageHistory` 会把截图重建为 `image_url` 消息。使用 `deepseek-chat` 这类**纯文本模型**时，请求被上游以 400 拒绝，任务直接失败。
- **候选方案与取舍**：
  - A. 换多模态模型（`qwen-vl-max`）——能力最强，但需要视觉模型 key，成本更高；
  - B. 发送前做模型能力探测，按模型决定是否带图——通用，但需要维护模型能力表；
  - C. **图像链路直接设 `max_images_count=0`**——最小改动、确定性强，代价是失去"看图自检"能力。
  - 选择 C，理由：MVP 阶段先保证不挂；能力探测表留到接入视觉模型时再做。复评条件：配置了视觉模型 key 即切回按能力决定。
- **实现要点**：`AgentService._build_agent` 在命中图像意图时构造 Agent 并传 `max_images_count=0`，使截图不进入文本模型历史，仅通过事件流推给前端渲染。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/services/agent_service.py` | `AgentService._build_agent`（图像意图分支） | 图像链路传 `max_images_count=0` | 把截图挡在文本模型上下文之外，消除 400 |
  | `backend/app/runtime/memory/message_history.py` | `MessageHistory.__init__` / `_latest_screenshot_ids` | 按 `max_images_count` 过滤旧截图，为 0 时全部跳过 | 让"是否带图、带几张"成为可配置项而非硬编码 |
  | `backend/tests/test_image_chat.py` | 图像对话链路用例 | 覆盖"截图不进文本模型历史" | 回归防护 |

- **验证与数据**：未测（缺少真实模型报错率统计）。
- **踩坑与改进**：现象 → 任务 400 失败；根因 → 纯文本模型不接受 `image_url` 内容块；修法 → 图像链路隔离截图；回归 → `tests/test_image_chat.py`。
- **⭐ 面试可用点**：
  - "生成结果要回灌给模型看，但我的主模型是纯文本的，带图请求直接被 400。我没有立刻换多模态模型，而是先把截图从模型上下文里隔离出去、只走事件流给前端，先保证链路不挂；等接入视觉模型再按模型能力决定是否带图。"
  - 这条能延伸出"多模态上下文成本"和"模型能力矩阵"两个话题。
- **相关文件**：`backend/app/services/agent_service.py`、`backend/tests/test_image_chat.py`

### [Runtime / 消息历史] ReAct 文本协议的助手消息缺 tool_calls 导致 400

- **变更类型**：缺陷修复（协议一致性）
- **背景与问题**：动作执行前后需要向前端发状态事件（长耗时动作如生成图片时消除静默期）。最初用 `TOOL_CALL` / `TOOL_RESULT` 事件承载，但 `MessageHistory` 会把它们重建成带 `tool_calls` 的 assistant 消息 + `tool` 角色消息，而这是 ReAct 文本协议——助手消息里并没有配套的 `tool_calls` 字段，OpenAI 兼容接口校验不通过，返回 400。
- **候选方案与取舍**：
  - A. 给文本协议的助手消息补上伪 `tool_calls` 字段——会污染协议语义，且回填的参数与正文可能不一致；
  - B. **用 `ASSISTANT_THINKING_MESSAGE` 事件承载动作状态**——该类事件不进入历史重建，语义也正确（"思考/执行中"）。
  - 选择 B，理由：事件类型语义与"是否进历史"解耦，是最小且正确的改动。复评条件：若将来改用原生 function calling 协议，则恢复用 tool 事件。
- **实现要点**：`Agent.run` 在 `operator.execute` 前后发 `ASSISTANT_THINKING_MESSAGE`，带 `phase=action_start/action_end`、动作名与参数；`MessageHistory` 只重建 `USER/ASSISTANT/TOOL_RESULT/ENVIRONMENT_INPUT`，THINKING 类天然被排除。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/runtime/core/agent.py` | `Agent.run`（`operator.execute` 前后） | 动作状态改用 `ASSISTANT_THINKING_MESSAGE` 事件 | 该事件不进历史重建，避免助手消息缺 `tool_calls` 导致 400 |
  | `backend/app/runtime/memory/message_history.py` | `MessageHistory.to_message_history` 的事件白名单 | 明确只重建四类事件 | 把"哪些事件进 LLM 上下文"的边界显式化 |
  | `backend/tests/test_message_history.py`、`backend/tests/test_agent_loop.py` | 历史重建与主循环用例 | 覆盖 thinking 事件不入历史 | 回归防护 |

- **验证与数据**：未测。
- **踩坑与改进**：现象 → 加了状态事件后请求 400；根因 → 事件类型选择影响了历史消息结构，助手消息缺 `tool_calls` 字段；修法 → 换事件类型；回归 → `tests/test_message_history.py`、`tests/test_agent_loop.py`。
- **⭐ 面试可用点**：
  - "我给前端加执行状态事件时把接口打挂了。原因是我的消息历史是**从事件流重建**的，换一种事件类型就等于换了喂给模型的消息结构——ReAct 文本协议下助手消息没有 `tool_calls`，带上 `tool` 角色消息就 400。这件事让我意识到'事件流单一事实源'的代价：事件类型的语义边界必须同时考虑 UI 和 LLM 两侧。"
  - 这条直接展示了"事件驱动架构的隐性耦合"这一深度理解，是很好的架构反思素材。
- **相关文件**：`backend/app/runtime/core/agent.py`、`backend/app/runtime/memory/message_history.py`

### [服务层 / 可用性] 纯文本模型不遵循 JSON 动作协议，图像任务偶发不出图

- **变更类型**：可用性兜底
- **背景与问题**：图像链路要求模型按两步 JSON 输出动作。实测 `deepseek-chat` 有概率忽略该指令、直接回自然语言，导致"用户要图但没图"。
- **候选方案与取舍**：
  - A. 提高 prompt 约束强度 / 加 few-shot——概率降低但无法归零；
  - B. 换用原生 function calling（native 引擎）——协议更稳，但需要模型支持且要改图像链路为工具化；
  - C. **在会话层加兜底：检测到图像意图但未生成图时，直接用用户 goal 作为 prompt 强制生成并补 final_answer**。
  - 选择 C，理由：确定性保证优于概率优化，且不依赖模型能力；复评条件：native 引擎在图像链路验证稳定后，可下沉为 A+B 组合。
- **实现要点**：`AgentSession._run` 在 `finally` 中调用 `_fallback_generate_if_needed`，判断条件为"goal 命中图像关键词 且 operator 未产出图片"，随后补发 screenshot 与 final_answer 事件。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/services/agent_service.py` | `AgentSession._run`（`finally` 分支） | 增加兜底生成调用与状态判定 | 把"偶发无图"变成"必然出图" |
  | `backend/app/services/agent_service.py` | 新增 `_fallback_generate_if_needed` | 图像意图未出图时用 goal 强制生成并补事件 | 不依赖模型的协议遵循率 |
  | `backend/app/services/agent_service.py` | 新增 `_resolve_status` | 兜底成功也判为 FINISHED | 避免兜底成功但任务状态为错误 |
  | `backend/tests/test_image_chat.py` | 图像意图兜底用例 | 覆盖"模型未触发 generate_image"路径 | 回归防护 |

- **待办 / 残留风险**：未统计不同模型下的协议触发率；兜底 prompt 未做质量对比（见"验证与数据"）。
- **验证与数据**：未测（应对不同模型的触发率做统计，这是待补的实验）。
- **踩坑与改进**：现象 → 偶发无图；根因 → 模型对自定义 JSON 动作协议的遵循率不稳定；修法 → 会话层兜底；残留风险 → 兜底会用原始 goal 作为 prompt，画面质量低于模型优化过的英文 prompt。
- **⭐ 面试可用点**：
  - "模型不遵守自定义动作协议是概率问题，靠改 prompt 无法归零。我在会话层加了确定性兜底：检测到'有图像意图但没出图'就强制生成一次，把偶发失败变成必然成功。代价是兜底走的是原始用户描述，画面质量不如模型改写过的 prompt——这是我明确接受的取舍。"
  - 能延伸出"LLM 系统的确定性设计"和"fail-safe vs fail-fast"。
- **相关文件**：`backend/app/services/agent_service.py`、`backend/tests/test_image_chat.py`

---

## （新记录从这里开始，最新日期在最上）

## 2026-11-11

### [主题 8 · 评测] AgentBench：论文口径指标 + 单/多 Agent 消融（实测挖出 2 个产品缺陷）

- **变更类型**：评测体系建设（口径 + 任务集 + 消融）+ 2 个缺陷修复
- **背景与问题**：上一版评测（主题 5）只有 8 条用例、单次运行、4 条是 smoke，
  指标只有"通过率 + 工具 p/r + 平均 token"。它**回答不了**三个关键问题：
  1. 结果可信吗？（LLM 有随机性，单次 100% 可能只是运气）
  2. 多智能体到底值不值？（没有 off/force 对照，也没有"真正需要分解"的任务）
  3. 延迟/成本是多少？（`avg_latency_ms` 一直是 0，等于没测）
- **候选方案与取舍**：
  - **① 指标口径**：自定义一套 vs **对齐论文通用口径** → 选后者。
    SR（AgentBench/WebArena）、pass@1、**pass^k（τ-bench）**、Tool P/R/F1（BFCL）、
    **irrelevance detection（BFCL 有独立项）**、step efficiency、cost-per-task、p50/p95。
    名字别人一看就懂，也便于横向比较。
  - **② 重复运行**：跑 1 次 vs **每条跑 k 次**（默认 3）→ 选后者。
    这样才能算 pass^k 与 reliability gap；成本几乎可忽略（约 $0.0002/次）。
  - **③ 延迟怎么测**：复用 trace vs **墙钟** → 选墙钟（从 run 到事件流结束），
    因为 trace 的 latency 聚合长期为 0，不可信。
  - **④ 难度**：同质用例 vs **easy/medium/hard 分档** → 选后者，
    否则 easy 的通过率会掩盖 hard 的失败。
  - **⑤ 可计算性**：只写断言 vs **给每条任务 Oracle 轨迹**
    （`expected_tools` + `optimal_steps`）→ 选后者，否则算不出工具 F1 与步数效率。
- **实现要点**：
  1. `taskset.py`：**21 条 / 8 类 / 3 档**，含跨能力任务（检索+图像）与 4 种故障注入
     （429 / 401 / 流式中断 / 上下文超长）。检索答案**刻意选成不易猜的数字**
     （一线 637 / 二线 418）并互为干扰项。
  2. `paper_metrics.py`：微/宏口径分开（SR=micro，pass@1/pass^k=macro）、
     `reliability_gap = pass@1 − pass^k`、工具 F1、irrelevance、
     步数效率（`optimal/actual`，封顶 1）、cost-per-task / cost-per-success、p50/p95。
  3. `bench.py`：`FaultInjectingClient`（第一次调用注入故障，之后透传）+
     每条任务跑 k 次（每次新建 service 防状态串味）+ 墙钟延迟。
  4. `scripts/run_agent_bench.py`：`--trials` / `--workflow` / `--ablation`，
     先落盘 JSON+MD 再渲染，报告含逐任务明细。
- **改动清单**：

  | 文件 | 改了什么 | 为什么 |
  |---|---|---|
  | `app/evaluator/taskset.py` | 新增：21 条论文口径任务 + 内联语料 | 任务决定能测出什么 |
  | `app/evaluator/paper_metrics.py` | 新增：SR/pass@1/pass^k/F1/效率/成本/分位 | 指标定义必须可单测 |
  | `app/evaluator/bench.py` | 新增：故障注入 + k 次重跑 + 墙钟 | 让 G/F 的能力有证据 |
  | `scripts/run_agent_bench.py` | 新增：CLI + 消融对照 + 报告 | 一键出数字 |
  | `app/evaluator/cases.py` | `EvalCase` 加 `difficulty`/`expected_tools`/`optimal_steps`/`fault` | Oracle 轨迹与分档 |
  | `app/evaluator/judge.py` | 预期失败的任务不再要求答案；输出实际工具列表 | 否则 err 类任务永远判错 |
  | `app/evaluator/offline.py` | 答案覆盖 OR 组；usage 挂到正文片 | 离线自检要真能过 |
  | `app/workflows/agents.py` | **`direct` 节点加只读安全工具** | 见踩坑 1 |
  | `tests/test_paper_metrics.py` | 新增 20 例 | 指标口径可验证 |
  | `tests/test_taskset_discriminates.py` | 新增 129 例（其中 56 条参数化跳过） | 任务集变异自检 |
  | `tests/test_workflow_product.py` | 新增 2 例 | 防 direct 工具集回退 |

- **验证与数据**（`deepseek-chat`，21 任务 × 3 次 = 每配置 63 次运行）：

  | 指标 | 单 Agent (`off`) | 多 Agent (`force`) | Δ |
  |---|---|---|---|
  | SR（micro） | **0.9206** | 0.8571 | −6.4pt |
  | pass@1（macro） | **0.9048** | 0.8571 | −4.8pt |
  | pass^k（macro，τ-bench） | **0.9048** | 0.7619 | −14.3pt |
  | Reliability Gap | **0.0000** | 0.0952 | 更不稳 |
  | Tool P / R / F1 | 0.7895 / 0.9211 / 0.7895 | 0.8182 / 0.8182 / 0.8182 | 略升 |
  | Irrelevance Detection | 1.000 | 1.000 | — |
  | 平均步数 | **1.51** | 2.27 | +50% |
  | Step Efficiency | **0.9474** | 0.7251 | −22.2pt |
  | Prompt / Completion Tokens | 1037.8 / 141.0 | 930.0 / 155.6 | −10.4% / +10.4% |
  | Cost / Task | $0.000185 | **$0.000174** | −6.0% |
  | Cost / Success | **$0.000201** | $0.000203 | +1.0% |
  | Latency p50 | **2280.6 ms** | 2877.1 ms | +26.2% |
  | Latency p95 | **5283.2 ms** | 9063.2 ms | **+71.5%** |

  **按类别（关键）**：

  | 类别 | off | force | 说明 |
  |---|---|---|---|
  | multi_step | 0.444 | **0.667** | ★ 多 Agent 唯一赢的地方（+22.3pt） |
  | retrieval | **1.000** | 0.583 | 规划把检索类任务路由偏了 |
  | tool | **1.000** | 0.833 | 修复前是 **0.000** |
  | qa / irrelevance / multimodal / robustness / control | 1.000 | 1.000 | 打平 |

  报告：[bench-20261111-141242.md](evals/bench-20261111-141242.md)。
  离线自检 14/14（框架正确）；后端测试 `610 → 705 passed`（另 56 条参数化跳过）。

- **踩坑与改进**：
  1. **`force` 下工具类任务 SR=0（产品缺陷，不是架构结论）**：首次消融发现 17 次
     `missing_tool`。查明细："现在几点"被 planner 规划成**空步骤** → 落到 `direct`
     → 而 `direct` 的 `tools=()` → 一个工具都没有。修法：给 `direct` 加只读安全工具
     （`current_time`、`read_workspace_file`），写文件仍需审批故不放。
     修复后 force 的 tool SR `0 → 0.833`，整体 `0.68 → 0.857`。
     **教训：消融前先证明"劣势不是 bug 造成的"**，否则会把缺陷写成架构结论。
  2. **延迟一直是 0**：上一版 `avg_latency_ms=0.0`，因为依赖 trace 聚合。
     改成在 `run_trial` 里用墙钟包住 `run_task + drain`，才有第一组真实 p50/p95。
  3. **离线脚本把 usage 放在末尾空片**：脚本"一次调用消费一片"，模型答完就结束，
     那片永远读不到 → token 恒为 0。改挂到**带正文**的那一片。
  4. **`excess_steps` 出现负数**：说明 Oracle 步数偏保守（实际更少），
     所以 step efficiency 有轻微高估；Oracle 是人工估计，不是理论最优。
  5. **micro 与 macro 不能混用**：SR 按运行算、pass@1/pass^k 按任务算；
     单测里专门钉了"混用会让结论反向"的反例。
- **⭐ 面试可用点**：
  - "评测我不只报通过率。按论文口径报 SR、pass@1、pass^k（τ-bench 的可靠性指标）、
    工具 F1、irrelevance detection（BFCL 有这一项）、步数效率、cost-per-success、p50/p95。
    **pass@1 与 pass^k 的差**单独报，因为它衡量'重复跑还稳不稳'：
    单 Agent 0.90/0.90（gap 0），多 Agent 0.86/0.76（gap 0.095）。"
  - "21 条 × 3 次 × 2 配置的消融，结论反直觉：**多智能体整体更差**（SR 0.86 vs 0.92），
    p95 慢 71%，可靠性也更差；但它在**需要分解**的任务上是赢的
    （multi_step 0.667 vs 0.444，+22 个百分点）。所以问题不是'要不要多智能体'，
    而是'哪些任务值得'——这正是我 auto 选路规则的依据。"
  - "消融第一次跑完，多智能体在工具任务上 SR=0。我差点写成'多智能体不适合工具调用'，
    查明细才发现是 `direct` 节点没注册任何工具——配置缺陷。修完变 0.833。
    **做对照实验，先证明劣势不是 bug 造成的。**"
  - "成本我报两个数：cost-per-task −6%（worker 提示词更窄），
    但 cost-per-success **+1%**（失败更多）。只看前者会得出错误结论。"
  - "任务集做了变异自检：每条任务先构造'应通过'的运行，再逐项破坏
    （少事实/少工具/多调工具/超步数/状态不符），每项都必须能判失败。
    装饰性断言会被这一步直接抓出来。"
- **待办 / 残留风险**：
  1. 仍是**规则判分**，无语义判分（LLM-as-judge）；开放问答只查关键词，区分度有限。
  2. 21 条 × 3 次，**样本仍偏小**；hard 档仅 10 条，置信区间不窄。
  3. `optimal_steps` 是人工估计，非理论最优（负的 excess 即证据）。
  4. 温度未固定，运行间方差被算进 reliability gap，未单独剥离。
  5. 只测 `off` 与 `force` 两个极端，**没有中间档**（+planner / +critic 分层消融）。
  6. 图像只判"有没有产出"，不判"画得对不对"；像素 critic 准确率未单独评估。
  7. 任务与语料内联在代码里，扩到 100+ 条应迁到 YAML/JSON 并带版本号。

## 2026-10-22

### [主题 7 · 内核补齐] Token 预算：按消息组裁剪，绝不切断工具调用

- **变更类型**：内核能力补齐 + 一个保护规则缺陷修复
- **背景与问题**：ReAct 的上下文是**单调增长**的——每轮 assistant 消息、每次工具结果都进历史。
  跑了十几轮、读了几个大文件就会顶到窗口上限，上游返回 400 `context_length_exceeded`，
  **整个任务失败**，前面花掉的 token 全部作废。而"直接丢最老的消息"会踩三个坑：
  1. 把 `assistant(tool_calls)` 和它的 `tool` 结果切开 → 协议不合法，上游直接 400；
  2. 丢掉 system 或最近的问题 → 模型不知道要干什么；
  3. 先丢对话轮次而不是先压工具结果 → 丢失意图。
- **候选方案与取舍**：
  - **① 裁剪单位**：单条消息 vs **消息组** → 选消息组。组 = `assistant(tool_calls)`
    及其后所有 `tool` 消息，这是"不切断工具调用"的实现基础。
  - **② 顺序**：先丢组 vs **先压工具结果** → 选后者。工具结果最长且**可丢弃**
    （模型已从里面读到要点），对话轮次是任务骨架。
  - **③ 保留策略**：保留最近 N 条 vs **保留 system + 最近一轮（从最后一条非空 user 起）** → 选后者。
  - **④ 估算方式**：引入 tiktoken vs **字符数估算 + 保守系数 + 只用 75% 窗口** → 选后者。
    不引依赖；估算误差靠留余量吸收。文档明确写"这是估算"。
  - **⑤ 超长后怎么办**：直接失败 vs **收紧到一半再试一次** → 选后者（只一次，避免死循环）。
- **实现要点**：
  1. `token_budget.py`：`estimate_tokens` / `message_groups` / `TokenBudget.fit(ratio=...)`，
     返回 `TrimResult`（丢了几组、压了几条、前后 token）。
  2. `AgentModel.context_window` + `resolve_model` 的窗口表（deepseek-chat 64K、gpt-4o 128K）。
  3. `Agent._think`：每次尝试前按当前 ratio 重建请求并裁剪；
     裁剪发 `SYSTEM{event: context_trimmed, dropped_groups, compressed, tokens_before/after}`。
  4. 上游报 `context_length_exceeded` → 发 `SYSTEM{event: context_overflow_retry}` →
     把 `fill_ratio` 减半重建请求 → **只重试一次**（`_overflow_retried` 保证）。
- **改动清单**：

  | 文件 | 改了什么 | 为什么 |
  |---|---|---|
  | `app/runtime/memory/token_budget.py` | 新增：估算 / 分组 / 裁剪 | 三条硬约束的落点 |
  | `app/runtime/model/base.py` | `AgentModel.context_window` | 预算要按模型说话 |
  | `app/runtime/model/resolver.py` | 已知模型窗口表 | 避免用一个全局默认值去猜 |
  | `app/runtime/core/agent.py` | 每次尝试重建并裁剪请求 + 超长加严重试 | 生效点 |
  | `scripts/demo_token_budget.py` | 新增：真实 API 三段验证 | 证明裁剪后仍合法 |
  | `tests/test_token_budget.py` | 新增 21 例 | 每条约束都钉住 |

- **验证与数据**（真实 DeepSeek，84 KB 工单文件，三段式逐步收紧窗口）：

  | 阶段 | 窗口 | 裁剪动作 | 实际发送 | 回答 |
  |---|---|---|---|---|
  | 1 | 60000 | 不裁剪 | 6 条 / **24161** token | ✅ |
  | 2 | 3000 | 压缩工具结果 | 9 条 / **394** token（上限 2700） | ✅ |
  | 3 | 300 | 丢组 3 → 丢组 6 | 8 条 / **187 → 342** token（上限 270） | ✅ |

  **每一阶段真实 API 都接受**——这是"工具调用与结果没被切开"的硬证据
  （切开一定 400）。后端测试 `589 → 610 passed`；`ruff` 全过。
- **踩坑与改进**：
  1. **"最后一条 user"可能是个空占位**：运行时会把环境观察（`role=user`、空文本）
     追加在消息末尾。我最初按"最后一条 user"做保护锚点，结果保护到的是空串，
     **真正的问题反而被裁掉**。修法：锚点取"最后一条**非空** user"，
     并保护它之后的整段尾部。测试 `test_empty_observation_does_not_displace_the_real_question` 钉住。
  2. **"跑通了"≠"验证了"**：第一版 demo 直接报"完成、0 次裁剪"——因为历史只有 99 token，
     裁剪根本没触发。真正的验证必须**证明目标行为真的发生**（这次要求：压缩发生、
     丢组发生、且每步 API 都接受）。改成三段式逐步收紧后才有说服力。
  3. **打印"最终历史"会骗人**：从事件流重建的历史永远是**未裁剪**的完整版
     （裁剪只作用于发出去的那一份）。汇报必须用 `token_budget.last_result`，
     否则会得出"历史 24410 token 却发出去了"的荒谬结论。
  4. **保护尾部可能导致仍超目标**：第 3 阶段最后一次裁到 342 token，
     而上限是 270——因为受保护的尾部（system + 最近问题）本身就占这么多。
     这里选择**照发**而不是继续丢受保护内容：宁可超一点让模型回答，
     也不要为了凑数字把用户的问题删掉。这是有意的取舍，写进文档。
- **⭐ 面试可用点**：
  - "上下文溢出不是'慢一点'，是**整个任务失败**，前面花的 token 全废。
    所以必须主动裁。但裁剪最容易踩的坑是协议：`assistant(tool_calls)` 后面必须紧跟
    它的 `tool` 结果，只删一半上游直接 400。所以我的裁剪单位是**消息组**，不是单条消息。"
  - "裁剪顺序我先压工具结果再丢对话轮次。工具结果（检索片段、文件内容）最长，
    而且模型已经从里面读到了要点，丢了损失最小；对话轮次是任务骨架，丢了就丢意图。"
  - "我第一版保护'最后一条 user 消息'，结果保护到的是运行时追加的**空观察占位**，
    真正的问题被裁掉了。是测试抓出来的——锚点必须是最后一条**非空** user。"
  - "真实验证我做了三段：不裁剪、压缩、丢组。每一段都要真实 API 接受，
    这才能证明我没把工具调用组切开。数字是 24161 → 394 → 342 token。"
  - "还有个诚实的边界：当受保护的尾部本身就超过预算时，裁不下去了。
    我选择照发而不是删用户的问题——宁可超一点，也不让模型答非所问。"
- **待办 / 残留风险**：
  1. token 是**字符数估算**（2 字符/token、只用 75% 窗口），不是精确计数；
     换 tiktoken 只需替换 `estimate_tokens`。
  2. 图片按固定 800 字符占位估算，**没有按像素/分块精确算**。
  3. 没有做**摘要式压缩**（把旧轮次总结成一句话），只有"压缩工具结果 + 丢组"；
     对长会话信息损失较大。
  4. 裁剪不感知语义重要性（哪些工具结果更重要），纯按角色与长度。
  5. 受保护尾部超预算时仍会发出去，依赖上游容忍；真正的兜底应该是降级失败。

### [主题 6 · 内核补齐] ErrorHandler + Hook：分类边界比重试次数更重要

- **变更类型**：内核能力补齐 + 边界修复（流式中断不可重试）
- **背景与问题**：原来没有任何重试——一次网络抖动、一个 429 就让整个任务失败。
  但直接加"失败就重试 3 次"会引入三类新问题：
  1. 401/400 这类错误重试只是把同一个错误花 3 倍时间再犯一次；
  2. **流式已经吐出半段正文时重试，用户会看到同一段话两遍**；
  3. 动作（点击/生图/写文件）重试会造成**重复副作用**。
  另外每层各自重试 3 次会叠成 9 次真实请求，没有任何账。
- **候选方案与取舍**：
  - **① 判据**：按异常类型硬编码 vs **按"是否值得等一会儿"分类** → 选后者。
    分类是 ``RETRYABLE / CONTEXT_OVERFLOW / FATAL / ABORTED`` 四种，
    **未知错误默认 FATAL**——猜错重试的代价是重复副作用或白烧额度。
  - **② 流式中断怎么判**：重试整个调用 vs **把"已输出多少"带进异常** → 选后者。
    `StreamAdapter` 捕获异常后包成 `StreamInterrupted(emitted=...)`；
    `emitted=True` 直接判 FATAL。
  - **③ 预算放哪**：每次调用各自限次 vs **单次运行总预算** → 选后者（`total_budget`）。
  - **④ 熔断粒度**：分布式熔断 vs **单进程** → 选单进程（内存态，零依赖），
    文档明确写"多副本各自独立，全局熔断需共享存储"，**不声称分布式熔断**。
  - **⑤ Hook 形态**：抽象基类继承 vs **可选回调 + 组合** → 选后者（消费驱动）。
    只想记一条日志不该被迫实现五个空方法；多个钩子用 `combine()` 组合而非多继承。
- **实现要点**：
  1. `error_handler.py`：`classify()`（状态码/异常类名 MRO/特征串/流式中断/中止）、
     `RetryPolicy`（指数退避 + 总预算）、`CircuitBreaker`（阈值 + 冷却）、
     `ErrorHandler.run(fn, allow_retry=...)`。
  2. `StreamAdapter`：失败时抛 `StreamInterrupted(original, emitted, chunk_count)`，
     让上层能判断"能不能重试"而不是靠猜。
  3. `Agent._think`：重试包住模型调用，且**每次尝试重建生成器**
     （流式生成器是一次性的，重放会拿到空流）。
  4. `Agent.run`：动作调用 `allow_retry=False`（非幂等），仍记录熔断失败。
  5. 重试发 `SYSTEM{event: "retry", label, attempt, kind, retries_used, budget}` 事件；
     流式中断发 `SYSTEM{event: "stream_interrupted", emitted, chunk_count}`。
  6. `hooks.py`：`AgentHooks`（run_start/think/before_action/after_action/finish/error/
     hook_error）+ `combine()` + `call_hook()`；**钩子异常一律吞掉**转交 `on_hook_error`。
- **改动清单**：

  | 文件 | 改了什么 | 为什么 |
  |---|---|---|
  | `app/runtime/core/error_handler.py` | 新增：分类/策略/预算/熔断 | 分类是核心，重试只是结果 |
  | `app/runtime/core/hooks.py` | 新增：`AgentHooks` + `combine` + `call_hook` | 消费驱动、组合 |
  | `app/runtime/core/runner/stream_adapter.py` | 新增 `StreamInterrupted`（带 emitted） | 重试判据需要"已输出" |
  | `app/runtime/core/agent.py` | 接入重试、动作不重试、钩子、重试事件 | 串联 |
  | `scripts/demo_error_handler.py` | 新增：真实网络验证 | 不靠 mock 自证 |
  | `tests/test_error_handler.py` | 新增 33 例 | 每条边界都钉住 |
  | `tests/test_hooks.py` | 新增 13 例 | 钩子不能拖垮任务 |

- **验证与数据**（真实 httpx 客户端打真实错误码，`scripts/demo_error_handler.py`）：

  | 场景 | 实际请求次数 | 重试次数 | 耗时 | 分类 |
  |---|---|---|---|---|
  | 连接被拒（端口关闭） | **3** | **2** | 6240 ms | retryable |
  | 401（无效 api_key） | **1** | **0** | 146 ms | fatal |
  | 熔断后第 3 次调用 | **0**（未发请求） | 0 | — | circuit_open |

  后端测试 `543 → 589 passed`；`ruff` 全过。
- **踩坑与改进**：
  1. **一次性生成器不能重放**：`stream_chat()` 返回的是 async generator，
     被消费过就空了。若在循环外建好再重试，第二次会拿到**空流并静默成功**
     （产出一个空响应，看起来像模型"答了空话"）。修法：把 `client.stream_chat(request)`
     放进每次尝试的闭包里重建。这个坑不测出来极难定位。
  2. **`pytest.raises(Exception)` 是伪测试**：它把"正确的失败"和"意外的崩溃"混在一起。
     ruff 的 B017 直接抓到，改成断言具体的 `StreamInterrupted`。
  3. **连接被拒抛的是 `ConnectTimeout` 而不是 `ConnectError`**
     （取决于平台与目标地址）。所以分类不能只认一个类名，要按 **MRO** 匹配一组
     网络异常名——否则"可重试"会被误判成 FATAL。
  4. **熔断器不能每次任务重置**：预算是"本次运行"的，熔断是"进程"的。
     两者生命周期不同，混在一起会导致熔断永远不生效（每个任务都清零）。
  5. 中止（`CancelledError` / `WorkflowAborted`）**不计入熔断失败**：
     用户主动停止不是下游故障，算进去会让熔断误开。
- **⭐ 面试可用点**：
  - "加错误处理时我先问的不是'重试几次'，而是'哪些错误**不该**重试'。
    401 重试三次只是把同一个错误花三倍时间再犯一次；未知错误我默认按致命处理——
    猜错的代价是重复副作用或白烧额度。"
  - "最容易出事的是流式：已经吐了半段正文再重试，用户会看到同一段话两遍。
    所以我让流式适配器把'已经吐了多少'带进异常（`StreamInterrupted.emitted`），
    上层据此判断能不能重试，而不是靠猜。"
  - "动作（点击、生图、写文件）我**一律不重试**，哪怕错误本身可重试——
    它们不是幂等的，重试就是重复副作用。但它们仍会计入熔断失败，"
    "因为'下游在坏'这个信息仍然有用。"
  - "我加了'单次运行总重试预算'。没有这个预算，每层各重试 3 次会叠成 9 次真实请求，
    故障时正好把下游打得更狠。"
  - "实测数字：连接被拒重试 2 次共 3 个请求、6.2 秒；401 只发 1 个请求、146 毫秒；
    熔断打开后第 3 次调用一个请求都没发出去。这三个数字比'我实现了重试'有说服力。"
  - "Hook 我做的是消费驱动：一组可选回调，只设置你要的那个，多个用组合而不是多继承。
    而且**钩子抛异常不能拖垮任务**——观测代码出错是常态，不该把观测成本转嫁给用户。"
- **待办 / 残留风险**：
  1. 熔断是**进程内**的，多副本部署时各自独立；全局熔断需要共享存储（未做）。
  2. `CONTEXT_OVERFLOW` 只做了归类，**没有真正处理**——裁剪后重试一次要等 F 迭代的
     token 预算模块。目前它按 FATAL 处理（不盲目重试）。
  3. 退避是固定指数，**没有抖动（jitter）**：多副本同时重试会产生同步尖峰。
  4. 重试只覆盖模型调用与动作两层；工具执行（`ToolProcessor`）内部把异常转成了
     `tool_result` 交给模型，**没有接入重试**（这是有意的：工具默认不重试）。
  5. 钩子目前没有用到产品代码里（`AgentService` 还没注入）；接口就绪，属"可扩展点"。

### [主题 5 · 评测] Agent 评测套件：把"假成功率"换成真判分（n=8 实测 8/8）

- **变更类型**：评测建设 + 三个缺陷修复（解析器 / 选路 / 指标聚合）
- **背景与问题**：旧评测的"成功率"定义是 ``trace.success = 存在 final_answer``
  ——只要模型说了句话就算成功，哪怕内容是"我不知道"。这种数字没法用来判断
  "改提示词到底变好还是变坏"，拿去做简历也会被追问穿。
  另外旧 runner 直接 new 一个裸 `Agent`：没有工具注册、没走 workflow 选路、
  没走事件落库——**测的是一条产品里不存在的链路**。
- **候选方案与取舍**：
  - **① 成功怎么判**：继续用 final_answer 存在性 vs **四维判分**
    （状态 + 事实命中 + 工具行为 + 步数上限）→ 选后者。四个维度各自能失败，
    归因才说得清"差在哪"。
  - **② 判分逻辑放哪**：塞进 runner vs **独立 `judge.py` 纯函数** → 选后者。
    纯函数才能对每种失败模式构造数据单测；否则只能靠"跑一次真实模型看看"来验证判分器，
    成本高且不可复现。
  - **③ 期望怎么写**：写期望答案全文 vs **只写关键事实 + OR 组** → 选后者。
    模型措辞会变；要求"必须出现某个特定词"是在测措辞而不是测行为。
  - **④ 离线模式做什么**：跳过 vs **用"完美脚本"跑通除模型外的全部链路** → 选后者。
    它应当接近 100%；不通过就说明框架坏了——这是判分器的回归保护。
- **实现要点**：
  1. `Expectation`：`must_contain` / `must_contain_any`（OR 组）/ `must_not_contain` /
     `must_call_tools` / `must_not_call_tools` / `min_tool_calls` / `max_steps` /
     `require_image` / `expect_status`。
  2. `judge.py`：四维判分 + **失败归因**（`missing_fact` / `forbidden_phrase` /
     `missing_tool` / `unexpected_tool` / `too_many_steps` / `missing_artifact` /
     `runner_error` …）。
  3. 工具 **precision / recall 按去重集合**算：同一工具调两次不算"更准确"，只算更贵；
     次数由 `min_tool_calls` 单独约束。
  4. `agent_runner.py`：走 **`AgentService` 产品链路**，从 durable 事件采集
     答案/工具/步数/产物，token/成本/latency 由 `get_trace` 从同一批事件聚合。
  5. 能力不可用的用例**跳过并记账**（`skipped`），不算失败——否则"没配知识库"
     会被读成"模型很差"。
  6. 脚本 `run_agent_eval.py`：`--offline`（秒级，验框架）/ `--live`（真实模型）；
     **先落盘再渲染**（RAG 评测踩过的坑）；报告带 `run_id`/模型/配置，禁止跨配置比较。
- **改动清单**：

  | 文件 | 改了什么 | 为什么 |
  |---|---|---|
  | `app/evaluator/cases.py` | 重写：`Expectation` + 8 条带断言的用例 | 没有断言就没有判分 |
  | `app/evaluator/judge.py` | 新增：四维判分 + 归因 + 工具 p/r | 可单测的判分器 |
  | `app/evaluator/agent_metrics.py` | 新增：通过率/p/r/步数/成本/归因聚合 | 报告口径 |
  | `app/evaluator/agent_runner.py` | 新增：走产品链路跑用例 | 测真实链路 |
  | `app/evaluator/offline.py` | 新增：脚本化"完美模型" | 框架回归保护 |
  | `app/evaluator/agent_report.py` | 新增：JSON+MD，先落盘 | 结果不能丢 |
  | `scripts/run_agent_eval.py` | 新增：offline/live 一键跑 | 出数字 |
  | `app/runtime/action/parser.py` | 容忍"JSON 夹在正文里" | 见踩坑 2 |
  | `app/services/agent_service.py` | `_RESEARCH_HINTS` 去掉光秃秃的"查/搜"；新增 `capabilities()` | 见踩坑 3 |
  | `tests/test_agent_eval.py` | 新增 27 例 | 每种失败模式都钉住 |

- **验证与数据**（真实 DeepSeek `deepseek-chat` + bge-m3 小知识库，单次运行）：

  | 指标 | 值 |
  |---|---|
  | 通过率 | **8/8（100%）** |
  | 工具 precision / recall | **0.750 / 1.000** |
  | 平均步数 | 1.50 |
  | 平均 token | 1111 |
  | 平均成本 | **$0.000186** |
  | 失败归因 | 无 |

  逐用例：qa-1 ✅ / qa-2 ✅ / kb-1 ✅ / kb-2 ✅ / tool-1 ✅ / img-1 ✅ / ctl-1 ✅ / ctl-2 ✅。
  报告：[agent-20261022-200517.md](evals/agent-20261022-200517.md)、
  [agent-20261022-200517.json](evals/agent-20261022-200517.json)。
  离线自测：**6/6 通过**（框架自检）。
  测试总数 `516 → 540 passed`；`ruff` 全过。

- **踩坑与改进**：
  1. **"通过"是假的（最严重）**：`img-1` 第一次跑显示通过，但答案是模型吐出的
     `{"action_type": "generate_image", ...}` 原文，**一张图都没生成**——
     因为我的断言只查"答案里有'图'字"。修法：新增 `require_image`，
     以**是否真的出现 screenshot 事件**为准。**断言太弱会制造虚假的成功率，
     这比没有评测更危险。**
  2. **动作 JSON 夹在正文里 → 动作根本没执行**：模型回
     `{...动作 JSON...}\n这就是你要的猫…`，严格的 `json.loads(整段)` 失败 →
     整段被当纯文本判 finished → 图没生成、用户还看到一坨 JSON。
     修法：`parse_action` 先严格解析，失败则扫描每个 `{` 用 `raw_decode` 抽第一个
     含 `action_type` 的对象。这是产品问题，不只是评测问题。
  3. **"查一下当前时间"被判成检索任务**：`_RESEARCH_HINTS` 里有光秃秃的"查"，
     于是 `tool-1` 走 research 节点（只有 `knowledge_search`），拿不到 `current_time`。
     修法：只保留比较具体的领域词（政策/规定/制度/文档/报销…）。
  4. **`avg_tokens` / `avg_cost` 恒为 0**：`aggregate()` 忘了算这三项，
     而"成本为 0"看起来完全合理，很难被发现。修法：把 latency/tokens/cost 从
     `CaseRun` 带进 `CaseVerdict`，由 aggregate 统一均值。
  5. **`must_not_contain` 误伤追问**：`kb-2` 里模型正确说"没找到"，但它**追问**时
     提到"（如特等奖名额…）"，被禁止词命中判失败。修法：改用
     `must_contain_any`（未找到/没有找到/未收录…）——测"是否承认没有"，不是测用词。
  6. 判分器/指标聚合的 bug 都在**离线模式**与单测里先暴露；
     真实运行只用了 2 次就收敛，省了大量额度。

- **⭐ 面试可用点**：
  - "我先动手改了评测的'成功'定义。原来只要模型说了一句话就算成功——哪怕它说
    '我不知道'。这种数字没法回答'改了提示词到底有没有变好'。现在是四维判分：
    状态、事实命中、工具行为、步数上限，每维都能独立失败并给出归因。"
  - "评测第一次跑出 100%，我没信。查下来 `img-1` 的答案是模型吐出的动作 JSON 原文，
    **图根本没生成**——因为我的断言只查了'答案里有图字'。加上'必须真的出现
    screenshot 事件'之后，它才暴露出真正的问题：模型把动作 JSON 夹在正文里，
    严格的 json.loads 失败，整段被当成'纯文本回答'。**断言太弱会制造虚假的成功率，
    比没有评测更危险。**"
  - "我把判分器写成纯函数，所以每一种失败模式都能用构造数据单测——不用真跑模型。
    离线模式则是用一个'完美执行期望'的假模型跑通除模型外的全部链路，
    它应当接近 100%；不通过就说明框架坏了。这两个手段让判分器的 bug 在花额度之前
    就被发现了。"
  - "n=8 的 100% 不等于'很强'。这 8 条里只有 kb/tool/image 4 条有实质约束，
    另外 4 条是 smoke（步数、不泄漏协议）。我在报告里写清了这一点，
    并且标注'单次运行、不可跨配置比较'。"
- **待办 / 残留风险**：
  1. **样本太小（n=8）且单次运行**：不足以做统计结论；扩到 30+ 条并跑多次才有意义。
  2. 断言以"关键事实"为主，**没有语义判分**（例如"解释是否准确"仍需人工或 LLM-as-judge）。
  3. 只覆盖单轮任务；多轮会话、HITL 审批路径、中止路径尚未纳入用例集。
  4. `tool precision` 对"额外调用"偏严：有些额外检索其实无害，但会拉低 precision；
     目前靠 threshold 观察而非硬门槛。
  5. 报告没有与历史运行做对比（趋势图/基线差值），下一步才能回答"这版比上版好多少"。

- **相关文件**：`backend/app/evaluator/{cases,judge,agent_metrics,agent_runner,offline,agent_report}.py`、
  `backend/scripts/run_agent_eval.py`、`backend/app/runtime/action/parser.py`、
  `backend/app/services/agent_service.py`、`backend/tests/test_agent_eval.py`、
  `docs/evals/agent-20261022-200517.md`

### [主题 4 · 多智能体] 接进产品链路：共享事件流 + 声明式装配 + 两个烧钱 bug

- **变更类型**：功能新增（产品接线）+ 缺陷修复（×2）+ 设计修正（×3）
- **背景与问题**：`build_orchestrator` 一直只被测试调用；`AgentService` 从不选 workflow；
  `AgentRuntime.create_agent` 对所有节点用同一套通用提示词和同一个 operator。
  更严重的是，接进去会撞上两个**已经在代码里的 bug**（见下），以及三处设计缺陷。
- **候选方案与取舍**：
  - **① 事件怎么共享**：给每个节点新建流 + 往 `global_bus` 转发 vs **注入同一个流** → 选后者。
    产品链路里 `AgentSession` 订阅的是某个具体的流，转发会造成"两套 seq/前端看不到事件"
    （与上次流式丢 `final_answer` 同类）。
  - **② 计划怎么来**：每次路由调一次 LLM vs **planner 一次调用产出步骤** vs 关键词硬编码
    → 选 planner + 关键词兜底。前者省调用；后者能表达多步；兜底应对模型不守 JSON。
  - **③ 无视觉模型时怎么评审**：跳过评审 vs 用像素启发式 vs 强行发图 → 选像素启发式。
    强行发图会被上游 400（纯文本模型不收 image_url）；跳过就没有自检。
  - **④ 何时跳过 planner**：总是调 vs **意图明确时用预设计划** → 选后者。
    纯图像任务的意图关键词已能唯一确定计划，再问一次 planner 只是多一次往返和几百 token。
- **实现要点**：
  1. `AgentSpec`：把"每个 agent 要什么"声明化（提示词/执行环境/工具/结果键/`max_iterations`）。
     节点轮数收紧到 2–8——Agent 默认 1000，编排节点跑飞就是烧钱。
  2. `AgentRuntime`：共享注入的 `event_stream`、按 spec 装配、能力探测（`can_run`）、
     中止穿透（`WorkflowAborted`）、产物入 state。
  3. `graph`：计划驱动路由 + critic 契约修正 + refine 注入 + 关键词兜底 + 按能力裁剪计划。
  4. `TaskRunner` 抽象（`SingleAgentRunner` / `WorkflowRunner`）：`AgentSession` 只依赖
     `event_stream / controller / run / abort`，于是 B 的停止、落库、状态映射两条链路共用。
  5. critic 双实现：能看图 → VLM 评审；看不了 → 像素评审（`evaluate_image`，零 LLM 调用）。
  6. 选路 `AGENTMESH_WORKFLOW=off|auto|force`。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `app/agents/prompts.py` | 新增 | 集中各 agent 提示词 | 单 agent 与编排共用，避免两处漂移 |
  | `app/workflows/agents.py` | 新增 | `AgentSpec` / `OperatorKind` / `default_specs` / `Plan` | 声明式装配，加 agent = 加一条 spec |
  | `app/workflows/runtime.py` | 重写 | 共享流 + spec 装配 + 中止 + 产物 | 三条不变式 |
  | `app/workflows/graph.py` | 重写 | 计划路由 + critic 契约 + refine 注入 + 像素评审 | 见踩坑 1–4 |
  | `app/workflows/state.py` | 扩展 | 计划队列 / critic 结构化字段 / image_bytes | 状态契约 |
  | `app/services/runner.py` | 新增 | `TaskRunner` / `SingleAgentRunner` / `WorkflowRunner` | 两条链路共用会话层 |
  | `app/services/agent_service.py` | 重写会话层 + 选路 | `_build_runner` / `_build_workflow_runner` / `_preset_plan` | 产品接线 |
  | `app/runtime/model/base.py` | 新增 | `VISION_CAPABLE_MODELS` + `model_supports_vision` | 能力矩阵（保守默认） |
  | `app/agents/image_critic.py` | 新增 `defects` / `hard_fail` | 区分客观缺陷与风格问题 | 见踩坑 5 |
  | `tests/test_workflow_{runtime,graph,product}.py` | 重写/新增（18+19+15） | 内核 + 产品链路 | 回归防护 |

- **验证与数据**：后端 `469 → 516 passed`；`ruff check app scripts tests` 全过。
  产品链路测试覆盖：选路（off/auto/force）、预设计划跳过 planner、
  一次任务只有一套单调 seq、停止穿透图（ABORTED 而非 ERROR）、
  `critic_verdict` 事件留痕、图像任务不落到兜底路径。
- **踩坑与改进**：
  1. **critic 契约不一致 → refine 永远命中（真烧钱）**：路由判
     `state["critic_result"] == "pass"`，而 critic agent 的提示词要求输出 JSON。
     `== "pass"` 恒为假 → 每次都 refine 到上限 → **每轮真生一次图**。
     修法：用 `parse_critic_result` 解析、布尔路由；解析失败按未通过（保守）。
     原测试其实也编码了这个错误契约（断言 critic 返回字面量 `"pass"`），一并改掉。
  2. **refine 是无效重试**：`suggestions` 从没传给下一轮 image，
     "refine"等于同一个 prompt 重抽一次卡。修法：建议进 state → 拼进下一轮提示词；
     测试断言第 2 轮 image 的 instructions 里确实带了评审意见。
  3. **LangGraph 会静默丢弃未声明的 state 键**：`direct_result` 没写进 `WorkflowState`，
     节点返回它之后 `final_result` 一直是空——不报错、只丢数据。测试抓到的。
  4. **纯文本模型 + 图像节点 = 400**：图像 agent 生成后，下一轮 `observe()` 会把截图
     作为事件发出（前端要看），但**不能进模型历史**。修法：按模型能力设
     `max_images_count=0`；并让 critic 在无视觉能力时走像素评审。
  5. **像素评审把"风格"当成"缺陷"，白付一次重做**：最初用 `passed` 直接决定是否 refine，
     结果"低饱和/对比度一般"也会触发重做。修法：区分 `defects`（解码失败/尺寸过小/
     近乎全黑全白）与风格问题——**只有客观缺陷才重做**，风格只写进建议。
     （`test_image_chat` 里那个 1×1 PNG 恰好暴露了这点。）
  6. **没有图时不该"评审"**：critic 节点原本无论有没有图都会建 agent 去评审，
     等于让模型凭空编结论。修法：无图直接返回 `evaluator="skipped"`，不发模型调用。
  7. **纯图像任务白付一次 planner 调用**：意图关键词已能唯一确定计划。
     修法：`_preset_plan` 给出预设计划并跳过 planner；歧义目标（"查资料并画图"）才走 planner。
- **⭐ 面试可用点**：
  - "把多智能体接进产品时，我先发现两个**已经在代码里的烧钱 bug**：critic 路由判字面量
    `'pass'`，而 critic 的提示词要求输出 JSON——等于 refine 永远不会通过，每个图像任务都
    多生一次图。第二个是 refine 从不把评审建议传给下一轮，所谓 refine 只是同一个 prompt
    重抽卡。两个都不是新功能的问题，是'看起来能跑'的代码在偷偷花钱。"
  - "事件流我坚持'一个任务只有一条流一套 seq'。原实现每个节点新建流再转发到一个
    global bus，而产品里会话层订阅的是具体某条流——接进去就是前端看不到事件，
    或者两套编号导致重连漏事件。这个坑我在做流式时踩过一次，不想再踩第二次。"
  - "纯文本模型收到 image_url 会 400。所以图像任务的评审我给了两条路：
    有视觉模型就走 VLM 评审，没有就用像素启发式（解码后判尺寸/亮度/对比度），
    **零 LLM 调用**。这比'先发一次试试、失败了再降级'可靠——试错要付一次真实请求的代价。"
  - "像素评审我一开始用总分决定要不要重做，结果'色彩单一'也会触发重做。
    但重做一次是真花钱真等时间，而黑白极简风也是合法作品。所以我把它拆成
    **客观缺陷**（解码失败/尺寸过小/全黑全白）和**风格问题**：只有前者才重做。"
  - "LangGraph 有个静默行为：节点返回的 state 键如果没在 TypedDict 里声明，会被直接丢弃，
    不报错。我加了个 `direct` 节点之后 `final_result` 一直是空，最后是测试把它逼出来的。"
- **待办 / 残留风险**：
  1. checkpointer 仍是 `MemorySaver`（进程内），**断点恢复没有做**——HITL 走的是协程挂起，
     不是 LangGraph interrupt。文档不声称支持重启恢复。
  2. `vision` 步骤保留但**默认不可用**：`Task` 没有附件字段，上传链路（`/api/files`）未实现，
     所以"看图"这类任务仍走不了编排。
  3. 计划最多 3 步、只支持 research/vision/image 三类；没有并行分支（research 与 vision 串行）。
  4. 选路是启发式（关键词 + 能力），没有用模型判断"这个任务值不值得多智能体"。
  5. 每个节点独立 LLM 调用，多步任务的 token 成本明显高于单 agent——尚无预算上限（F 迭代解决）。

- **相关文件**：`backend/app/workflows/{agents,runtime,graph,state}.py`、
  `backend/app/services/{runner,agent_service}.py`、`backend/app/agents/{prompts,image_critic}.py`、
  `backend/app/runtime/model/base.py`、`backend/tests/test_workflow_{runtime,graph,product}.py`

## 2026-10-21

### [主题 3 · HITL] 生产级审批闭环：让 Agent **真的挂起**再**从原地恢复**

- **变更类型**：功能新增（HITL 闭环）+ 缺陷修复（一个会"说谎"的 demo）
- **背景与问题**：`requires_approval` / `approval_gate` / `ApprovalService` 三件套都在，
  但**从未连起来**：没有任何工具标高危、`_build_agent` 不注入审批门、
  `ApprovalService` 与运行中的 Agent 没有任何连接。旧实现即使接上，语义也只是
  "工具调用直接失败"，模型要重新推理，且没有"批准后继续同一次调用"的能力。
- **候选方案与取舍**：
  - **① 挂起方式**：让工具直接失败并提示"需审批" vs **在 Agent 协程里 `await` 决策**
    → 选后者。前者丢掉上下文（模型重新推理一遍）、也做不到"批准后从原地继续"；
    后者是真正的 suspend/resume，正好利用"任务本来就跑在后台协程里"这个既有结构。
  - **② 拒绝的语义**：`controller.reject()`（→ 整任务 ABORTED）vs **只拦这一个工具**
    → 选后者。用户拒绝一次写盘不该等于把整个任务判失败；模型应收到工具错误并改道。
  - **③ 超时策略**：无限等待 vs **超时按拒绝处理（fail-safe）** → 选后者。
    没人点按钮的高危操作必须收敛，否则任务永久挂住。
  - **④ 审批服务实例**：`AgentService` 自建一个 vs **与 `/api/approvals` 共用单例**
    → 选后者。否则前端批准了、运行中的 Agent 收不到——这是 HITL 最容易接错的一处。
- **实现要点**：
  1. `ApprovalService` 增加 `wait_for_decision`：用 `asyncio.Event` 唤醒等待中的协程，
     并与**超时**、**任务中止信号**（`controller.abort_event`）三者竞速，
     任一先到即收敛；状态新增 `EXPIRED` 以区分"人工拒绝"和"超时/被中止"。
  2. 已决审批不可改判（审计必须保留第一次决定）。
  3. `ApprovalGate`（`auth/gate.py`）：建请求 → 发 `approval_required` 事件 →
     切 `APPROVAL_PENDING` → 等决策 → 恢复 `EXECUTING` → 发 `approval_decided`（含决策人与延迟）。
     拒绝时**只拦工具**，不 abort 任务。
  4. `ToolProcessor` 的审批门契约从 `Callable[[str], ...]` 改为
     `Callable[[ToolCall], ...]`——**审批必须看到参数**，否则人根本不知道自己批的是什么。
     拒绝时把明确原因写进工具结果回喂模型（避免它反复重试同一个高危调用）。
  5. 新增 `app/tools/builtin.py`：`current_time` / `read_workspace_file` /
     `write_workspace_file`，最后一条标 `requires_approval=True`；
     文件操作限制在工作区内（路径穿越直接拒绝），写入上限 256KB。
  6. 审批门在 Agent 构造后挂载（`_attach_approval_gate`）——它需要**该 Agent 自己的**
     `event_stream` 与 `controller`（写事件、切状态、传中止信号）。
  7. API：`GET /api/approvals?status=`（默认 pending，`all` 查审计历史）、
     approve/deny 支持 `decided_by` 与拒绝原因。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `app/auth/approvals.py` | 重写 | 等待决策 + 超时/中止收敛 + `EXPIRED` + 审计字段 | 让"挂起-恢复"成立 |
  | `app/auth/gate.py` | 新增 | `ApprovalGate` + 参数摘要 | 把服务、事件流、状态机接起来 |
  | `app/tools/builtin.py` | 新增 | 3 个内置工具（1 个高危） | HITL 需要真实的高危动作 |
  | `app/runtime/tool/processor.py` | 审批门契约 | `Callable[[ToolCall], ...]` + 更明确的拒绝文案 | 审批要看到参数；模型要知道原因 |
  | `app/services/agent_service.py` | `_build_tool_manager` / `_attach_approval_gate` | 注册内置工具 + 挂审批门 | 产品接线 |
  | `app/api/deps.py` | `get_agent_service` | 与审批路由共用 `get_approval_service()` | 否则批准了 Agent 收不到 |
  | `app/api/routes/approvals.py` | 重写 | `status` 过滤 + `decided_by` / `note` | 审计 |
  | `frontend/src/components/ApprovalPanel.tsx` | 重写 | 轮询 + 参数摘要 + 风险标记 | Agent 挂起后不刷新就看不到 |
  | `frontend/src/api.ts` | Approval 类型 / approve / deny | 透传决策人与原因 | 审计 |
  | `scripts/demo_hitl.py` | 重写 | 走真实 `AgentService` 链路 | 见踩坑 1 |
  | `tests/test_approval.py`（11）、`tests/test_hitl.py`（10） | 重写/新增 | 服务 + 门 + 端到端 | 回归防护 |

- **验证与数据**（`python -m scripts.demo_hitl`，脚本化模型，不消耗额度）：
  - **批准路径**：任务启动 → 出现待审批（`write_workspace_file`，
    参数 `{"path": "report.md", ...}`）→ **此刻任务状态仍是 `running`**（证明真的挂起）→
    批准 → 文件写入 27 字节 → 任务 `finished` → 模型收到的工具结果 `{"result": "已写入 report.md（27 字节）"}`
  - **拒绝路径**：同样挂起 → 拒绝 → **`report.md` 不存在**（无副作用）→
    模型收到 `{"error": "高危工具需要人工审批，但未获批准…"}` → 任务仍 `finished`、
    回答改为"已取消写入"
  - **决策延迟**：两次都是约 **22 ms**（从建请求到决策）
  - **审计**：两条路径都落了 `approval_required` + `approval_decided`
    （含 `approval_id` / `tool_name` / `task_id` / `status` / `decided_by` / `decision_latency_ms`），
    且可回放（durable 事件）
  - 测试：`450 → 469 passed`；`ruff check app scripts tests` 全过
- **踩坑与改进**：
  1. **旧 demo 会"说谎"**：`scripts/demo_hitl.py` 里写的是
     `approval_gate=lambda name: service.is_approved(name)`——审批门契约改成收 `ToolCall`
     之后，`is_approved(ToolCall)` 永远为 False，于是脚本会**在工具实际被拦截的情况下
     打印"已批准，放行执行"**。这比直接崩更糟：它演示了一个不存在的行为。
     修法：重写 demo 走真实 `AgentService` 链路，并断言"文件是否真的存在"。
  2. **拒绝 ≠ 任务失败**：最初想让 `controller.reject()` 直接收尾，但那样一次拒绝
     就把整个任务判成 aborted，用户还得重跑。改成只拦该工具、状态回 `EXECUTING`，
     模型拿到错误后自己改道——这也是更符合直觉的交互。
  3. **等待审批必须能被"停止"打断**：`wait_for_decision` 与
     `controller.abort_event` 竞速，否则用户在等待审批时点停止，任务会永久挂住。
     加了 `test_stop_during_pending_approval_does_not_hang` 钉住这个行为。
  4. **超时必须收敛**：`test_timeout_converges_as_denied`（0.05s 超时）验证
     "没人审批 = 不执行"，且审批记录标 `expired` 而不是永远 `pending`。
- **⭐ 面试可用点**：
  - "HITL 我没有做成'工具调用直接失败、提示需要审批'。那种实现里模型要重新推理一遍，
    而且批准之后也回不到原来那次调用。我让 Agent 协程**真的停在原地** `await` 决策，
    批准后从断点继续执行同一个工具调用——这利用的是'任务本来就跑在后台协程'这个结构，
    不需要引入工作流框架的中断机制。"
  - "拒绝的语义我特意区分了：拒绝**一个工具**不等于任务失败。用户拒绝写盘，
    模型应该收到工具错误然后换个办法，而不是把整个任务判成 aborted 让用户重跑。"
  - "等待审批还有两个必须收敛的出口：**超时**和用户点**停止**。我把等待与
    `abort_event` 做了竞速，超时按拒绝处理——**没人审批时宁可什么都不做，
    也不能默认执行高危操作**。这两条都有测试钉住，否则就是一个会永久挂住任务的坑。"
  - "我最开始那个 demo 是**在说谎**：审批门契约改了以后它仍然打印'已批准，放行执行'，
    而工具其实被拦住了。所以我重写 demo 时特意断言'文件到底有没有被写出来'——
    **演示要用副作用证明，不能只看打印**。"
- **待办 / 残留风险**：
  1. 审批历史只在内存（`InMemoryApprovalStore`），重启即丢；生产应落 PostgreSQL（表结构已在 §16 设计）。
  2. `decided_by` 目前来自 query 参数（默认 `admin`），接 RBAC 后应取当前登录用户。
  3. 审批只在**单进程内**唤醒：多 worker/多实例部署需要 Redis pub/sub 或轮询存储，
     否则在 A 实例批准的审批无法唤醒 B 实例上的等待协程。
  4. 内置工具开关默认关（`AGENTMESH_BUILTIN_TOOLS`），打开后模型会看到这些工具。
  5. 没有"一次性授权/批量授权"（每次调用都单独审批），§15 的 `risk` 分级也还是固定 `high`。

- **相关文件**：`backend/app/auth/{approvals,gate}.py`、`backend/app/tools/builtin.py`、
  `backend/app/runtime/tool/processor.py`、`backend/app/services/agent_service.py`、
  `backend/app/api/routes/approvals.py`、`backend/scripts/demo_hitl.py`、
  `backend/tests/test_{approval,hitl}.py`

### [主题 1 · RAG] 接进产品主链路：Agent 自主检索 + 知识库 API + 重排成本实测

- **变更类型**：功能新增（产品接线）+ 性能测量
- **背景与问题**：RAG 的检索链路（结构切块 → bge-m3 → Qdrant → BM25 混合 → RRF → 重排）
  与四臂消融评测早已完成（R@5 0.838 → 0.949），但**产品里一点都没用上**：
  `AgentService._build_agent` 里是空的 `ToolManager()`，`build_knowledge_search_tool`
  全仓库只在 demo 脚本里被调用过。也就是说简历上写"RAG 知识增强"，Agent 却调不到它。
- **候选方案与取舍**：
  - **① 知识库实例放哪**：每个任务新建 vs **进程级单例（`lru_cache`）** → 选后者。
    bge-m3 权重 2.2GB，每任务重建等于每次请求都可能触达模型加载。
  - **② 默认是否启用**：默认开 vs **默认关（`off`），`auto`/`on` 可选** → 选后者。
    重依赖 + 首查询要加载 2.2GB，默认开会把所有普通对话的首次请求拖慢几十秒。
  - **③ 空知识库要不要注册工具**：注册（模型自己发现没内容）vs **有内容才注册** → 选后者。
    空库注册只会让模型白跑一轮工具调用、拿到"未找到相关内容"，既慢又污染对话。
  - **④ 重排默认开关**：默认开 vs **默认关** → 选关，依据是实测数字（见下）。
- **实现要点**：
  1. `app/rag/knowledge_base.py`：`KnowledgeBase` 把"切块 → 稠密编码 → 稠密+稀疏共用同一份
     chunk → RRF → 可选重排"组装起来；`resolve_knowledge_base()` 三态开关
     （`off` / `auto` 依赖可用即启用 / `on` 失败即抛，不静默降级）。
  2. 入库支持两种输入：`text` 直给正文、`path` 给本地文件（PDF 走分页解析保留页边界，
     结构识别才拿得到章节）。
  3. `knowledge_search` 工具输出**带溯源**（`[1] 《文档》 › 章节（p.12-13）` + 正文）。
     只丢正文，模型只能编出处；要它标注引用，就得先让它看到引用。
     工具侧还兜住 `top_k` 上限（模型会传 50），并把"没检索到"显式说清楚。
  4. `AgentService`：`knowledge_base` 注入 + `_build_tool_manager()` + 追加
     `KNOWLEDGE_HINT` 检索指引（用追加而非替换，不覆盖调用方自定义提示词）。
  5. API：`POST /api/knowledge/documents`、`POST /api/knowledge/search`、
     `GET /api/knowledge/stats`；未启用统一 503 并说明怎么启用（不做"能调但永远检索不到"的假成功）。
  6. `app/rag/model_paths.py`：**加载前先把 repo id 解析成本地 snapshot 目录**（见踩坑 1）。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `app/rag/knowledge_base.py` | 新增 | KnowledgeBase + 三态工厂 | 把评测链路组装成产品可用单例 |
  | `app/rag/knowledge.py` | 重写 | 带溯源的输出 + `top_k` 上限 + Protocol 契约 | 让"能引用"成为可能 |
  | `app/rag/model_paths.py` | 新增 | repo id → 本地 snapshot 解析 | 离线/内网可用（踩坑 1） |
  | `app/rag/embedder_bge.py`、`reranker.py` | `_load` | 改用 `load_target(...)` | 同上 |
  | `app/api/routes/knowledge.py` | 新增 | 3 个端点 + 503 语义 | 对外能力 |
  | `app/api/schemas.py` | 追加 | 知识库 6 个 schema | 契约 |
  | `app/api/deps.py` | `get_knowledge_base_service` / `get_agent_service` | 注入知识库 | 依赖注入 |
  | `app/services/agent_service.py` | `_build_tool_manager` / `_agent_instructions` | 注册工具 + 追加指引 | **接进主链路的关键一处** |
  | `app/core/config.py` | `Settings` | `knowledge` / `rerank` / 切块参数 | 配置面 |
  | `scripts/demo_rag_agent.py` | 新增 | 真实端到端验证脚本 | 出数字 |
  | `tests/test_knowledge_base.py`（16）、`tests/test_knowledge_api.py`（12） | 新增 | 单测 + API + 接线 | 回归防护 |

- **验证与数据**（真实 bge-m3 + 真实 DeepSeek，3 篇内部文档）：
  - **链路接通**：Agent **自主调用 `knowledge_search` 2 次**（一次问"墨衡"，一次问差旅标准），
    工具结果带 `《内部平台说明》（p.1）`、`《差旅报销制度》（p.1）`；
    最终答案含「墨衡」与「600 元」，并逐条标注引用章节。
  - **检索延迟（含查询编码）**：

    | 配置 | 单次检索 | 端到端 demo 总耗时 |
    |---|---|---|
    | 混合检索（稠密 + BM25 + RRF） | **231 ms** | 28.3 s |
    | 混合 + cross-encoder 重排（bge-reranker-v2-m3, CPU） | **15 567 ms** | 48.2 s |

    → 重排 **+15.3 秒/查询（67×）**，而两版答案都答对了。因此**重排默认关闭**，
    并新增 `knowledge_rerank_model` 允许换轻量模型（评测里 mmarco-mMiniLMv2 约 0.85s/查询）。
  - 测试：`422 → 450 passed`；`ruff check app scripts tests` 全过。
- **踩坑与改进**：
  1. **离线环境下 bge-m3 加载报了一个完全误导的错误**：真实端到端第一次跑就崩在
     `ValueError: Unrecognized processing class in BAAI/bge-m3. Can't instantiate a
     processor, a tokenizer, ...`——看起来像"模型仓库缺 tokenizer 文件"。
     实测对照才发现：**同一个 snapshot 用本地路径加载完全正常**（中文分词都对），
     只有传 **repo id** 时才会失败，真实原因是 sentence-transformers 的部分子加载路径
     会回连 HuggingFace Hub，而本机连不上（`ConnectTimeout`），最终被 `AutoProcessor`
     包装成那句误导性的"Unrecognized processing class"。
     修法：加载前用 `snapshot_download(..., local_files_only=True)` 把 repo id 解析成
     本地目录。**离线部署本来就不该依赖 hub 可用**，这是产品需求而非权宜之计。
     顺带发现自己的第一版判断逻辑也错了一次：用"含 `/`"判断是否本地路径，而 repo id
     也带 `/`、Windows 的 `altsep` 正是 `/`——等于没修。改用"绝对路径或目录存在"。
  2. **重排的收益在 3 篇文档上根本测不出来**：两版答案都对，但代价是 67 倍延迟。
     结论不是"重排没用"，而是**重排解决的是"召回池大 + 稠密噪声高"的问题**——
     这正是 234 条标注、500+ chunk 的评测设置。小知识库上开重排是纯亏。
  3. **空知识库注册工具是负优化**：模型会先调一次工具、拿到"未找到相关内容"，
     然后才回答，多一轮往返。改成 `has_documents` 为真才注册。
- **⭐ 面试可用点**：
  - "我把 RAG 从'评测能跑'接到'产品能用'。之前它只活在 demo 脚本里，Agent 的空工具表
    根本调不到。接进去之后真实跑了端到端：Agent 自己决定调两次知识库检索，答案里逐条
    标了《差旅报销制度》（p.1）第一章——**引用不是我拼的，是工具返回里带了溯源，
    模型才标得出来**。"
  - "重排我本来想默认开，毕竟消融里它让 Recall@1 涨了 25.6pp。但真实产品测出来：
    **混合检索 231ms，加上 cross-encoder 重排变成 15.5 秒，慢 67 倍**，而 3 篇文档的场景
    答案一模一样。所以我把它默认关了，并把口径写进文档——**离线评测的收益和线上延迟
    是必须一起看的两个数**，只看 Recall 涨了就上，是拿用户体验换指标。"
  - "第一次跑真实链路就崩了，报的是'BAAI/bge-m3 里认不出 processing class'，
    看着像模型仓库缺文件。我没有去重新下载 2.2GB，而是做了个对照：
    同一份本地 snapshot 用路径加载完全正常、用 repo id 就失败——真正原因是
    sentence-transformers 的子加载路径会回连 Hub，而我这里连不上 hub，超时被包装成了
    那句完全不相关的错误。修法是加载前解析成本地目录。**离线部署本来就不该依赖 hub。**"
- **待办 / 残留风险**：
  1. 增量入库用 upsert 语义，**不会删除本次没生成的旧 chunk**；改切块参数重灌前需先清空
     （评测侧有 `recreate()`，产品侧还没做 `DELETE /documents/{id}`）。
  2. 入库是**同步语义**（请求内完成切块 + 编码）：大 PDF 会阻塞该请求（可用，但不适合大文件）。
  3. 知识库默认 `off`，`auto` 只在进程启动时判断一次；装了依赖后需重启才生效。
  4. 检索暂不支持元数据过滤（`HybridRetriever.search` 没有 `filters` 参数），
     多租户/按文档筛选要补。
  5. 重排的轻量替代（mmarco）尚未接入 `knowledge_rerank_model` 的默认值验证。

- **相关文件**：`backend/app/rag/{knowledge,knowledge_base,model_paths}.py`、
  `backend/app/api/routes/knowledge.py`、`backend/app/services/agent_service.py`、
  `backend/scripts/demo_rag_agent.py`、`backend/tests/test_knowledge_{base,api}.py`

## 2026-10-12

### [主题 6 · 流式] token 级流式：一条代码路径 + 一个被流式激活的重连缺陷

- **变更类型**：功能新增（Runtime + 前端流式）+ 缺陷修复（SSE 重连编号）
- **背景与问题**：流式一直停在"接口就绪未接主链路"——`ToolCallEngine` 的三个流式方法
  （`init_stream_state` / `process_stream_chunk` / `finalize_stream`）实现了、也测过了，
  但 `Agent` 主循环走的是非流式 `chat()`，4 类 streaming 事件**全仓库无人发出**
  （只出现在枚举和测试里）。后果：前端只能拿到整段消息，plan §14.1 要求的
  TTFT/TTLT 也没有任何数字。
- **候选方案与取舍**：
  - **① 流式与非流式要不要两条代码路径**：`if streaming:` 分支 vs
    **让 `stream_chat` 默认退化为「一次 `chat()` + 适配成单个 chunk」** → 选后者。
    理由：不支持流式的后端与**全部既有测试替身**都走同一条流式解析链路，
    Agent 里不需要分支，而且单测天然覆盖流式解析（mock 也走 `stream_chat`）。
    代价：非流式后端也会发出流式事件，因此必须显式标 `streamed=False`。
  - **② 流式解析逻辑放哪**：塞进 `Agent._think` vs **独立 `StreamAdapter`** → 选后者。
    它是 §5.2 要求的 runner 四子组件之一，且能用假时钟把延迟指标逐位断言。
  - **③ TTFT 怎么定义**：只报"首个 chunk"（对齐 tarko）vs **两个口径都报** →
    选后者，理由见踩坑 2（实测差 4.1–5.1 倍）。
- **实现要点**：
  1. `ModelClient.stream_chat` 契约 + 默认退化实现；`supports_streaming` 声明是否
     真流式，写进 `assistant_message.streamed` 供报告层判断口径可信度。
  2. `OpenAICompatibleClient.stream_chat`：真实 SSE 解析（`data:` 行、`[DONE]` 终止、
     心跳/坏行跳过）；`stream_options.include_usage` 默认开启——流式下 usage 只在
     最后一个 chunk，不开则 Trace/成本统计归零。
  3. `StreamAdapter.consume`：增量广播 + 收敛响应 + 指标。四条约定对齐 tarko 真实实现：
     增量而非累计（由客户端累加）、`is_complete` 取自当前 chunk 的 `finish_reason`、
     思考结束时补一条**非流式** `assistant_thinking_message`（含完整文本与耗时）、
     TTFT 记在收到第一个 chunk（不要求有内容）。
  4. `StreamChunk.argument_deltas`：流结束前 `ToolCall.arguments` 一直是空的，
     参数**增量**必须单独承载，前端才能显示"正在写参数"。native 引擎填充它；
     prompt/structured 引擎不做逐片解析故不填充（已在注释写明边界）。
  5. **两个延迟口径**：`ttft_ms`（首个 chunk，"流已打开"）+ `first_content_ms`
     （首个**带内容**的 chunk，"用户看到第一个字"）。
  6. 延迟在源头取整——浮点减法会产出 `199.99999999999997`，而它会一路进事件流、
     进 Trace、进评测报告。
  7. 前端：`lib/chatStream.ts` 把"事件 → 聊天消息"做成**纯函数归约**（与 React 无关，
     因此可直接单测）；`extractStreamingUserText` 保证半截动作 JSON 不泄漏到界面。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/runtime/model/client.py` | `stream_chat` / `non_streaming_to_chunk` | 新增流式契约 + 非流式响应适配成单个 chunk | 一条代码路径同时服务流式与非流式后端 |
  | `backend/app/runtime/model/openai.py` | `stream_chat` | 真实 SSE 解析 + usage 开关 + 错误体透传 | 流式主路径，且失败要能看到上游原因 |
  | `backend/app/runtime/core/runner/stream_adapter.py` | 新增 | chunk → 事件 + 指标 | §5.2 的 runner 子组件，可独立测试 |
  | `backend/app/runtime/tool/engine/base.py` | `ToolCallArgDelta` / `StreamChunk` | 新增参数增量字段 | 流结束前拿不到 `arguments` |
  | `backend/app/runtime/tool/engine/native.py` | `process_stream_chunk` | 填充参数增量 | 前端要显示"正在写参数" |
  | `backend/app/runtime/core/agent.py` | `_think` / `_assistant_data` | 走流式主路径；事件加 message_id/ttft/ttlt/first_content/streamed | 把已实现却不可达的流式接上 |
  | `backend/app/dao/repositories.py`、`backend/app/dao/sqlite.py` | `EventStore.append` | 返回落库后的那条（带权威 seq） | 见踩坑 1 |
  | `backend/app/services/agent_service.py` | `AgentSession._drain` | 只对 durable 事件推进游标 | 见踩坑 1 |
  | `frontend/src/lib/chatStream.ts` | 新增 | 事件 → 消息纯函数归约 | 流式 UI 逻辑可单测 |
  | `frontend/src/lib/sse.ts` | `extractStreamingUserText` | 流式版协议剥离 | 半截 JSON 不泄漏 |
  | `frontend/src/App.tsx`、`api.ts` | 主流程 | 用归约器 + 断线重连补放 | 打字机 + 重连 |
  | `backend/scripts/demo_stream.py` | 新增 | 真实流式验证脚本 | 产出可核对的数字 |

- **验证与数据**（真实 DeepSeek `deepseek-chat`，同一提问，4 次独立运行）：

  | 运行 | chunk 数 | TTFT（首个 chunk） | 首个带内容 | TTLT（流式整段） | 非流式整段 |
  |---|---|---|---|---|---|
  | 1 | 87 | 186 ms | 624 ms | 1363 ms | 1289 ms |
  | 2 | 93 | 138 ms | 697 ms | 1583 ms | 1492 ms |
  | 3 | 100 | 160 ms | 801 ms | 1659 ms | 1442 ms |
  | 4 | 93 | 165 ms | 677 ms | 1408 ms | 1485 ms |

  - **用户看到第一个字**：流式 **624–801 ms** vs 非流式 **1289–1492 ms**
    → 提前约 **0.6–0.8 秒**，仅为非流式的 **46–56%**
  - **TTFT 口径差**：首个 chunk 138–186 ms，首个带内容 624–801 ms，
    相差 **438–641 ms**——只报前者会把用户等待**虚低 4.1–5.1 倍**
  - **全部到齐**：流式 1363–1659 ms vs 非流式 1289–1492 ms → 流式**略慢**，
    这是 SSE 往返开销换首字延迟的取舍，如实记录
  - **一致性**：4 次运行"流式增量拼接 == 落定正文"均为 **True**
    （不等就说明前端会打完字又被替换成另一段话）
  - **口径说明**：流式与非流式是两次独立采样，输出长度不同（85 vs 96 tokens），
    因此这不是严格的控制变量对照；但 2× 的效果量级远超 ±10% 的采样噪声
  - 测试：后端 `372 → 403 passed`；前端 vitest `5 → 33 passed`；
    `ruff check app scripts tests` 全过；`tsc` + `vite build` 通过
- **踩坑与改进**：
  1. **重连会跳过 `final_answer`（最严重，且是流式才激活的）**：`AgentSession` 原来
     自己按**所有事件**编 seq（流式事件也占号），而 `EventStore` 按**只落库的事件**
     编 seq——两套编号。客户端拿"流式编号"里的 last_seq 去请求 `events?after=`，
     服务端按"落库编号"过滤，于是**跳过** durable 事件；在 `environment_input`
     之后断开时，跳过的正好是 `final_answer`，用户永远看不到结果。
     修法：`EventStore.append` 返回落库后的那条（带权威 seq），推流端只对 durable
     事件推进游标、流式事件复用当前游标，全链路收敛到**一套编号**。
     回归测试对**每一条** durable 事件都用它自己的 seq 重连，断言恰好拿到其后的那些。
     **这个缺陷在只有 durable 事件时是休眠的**（两个计数器同步前进），是流式把它激活的。
  2. **TTFT 口径虚低 4.1–5.1 倍**：按 tarko 口径只记"首个 chunk"时，我看到
     TTFT 186 ms 但订阅者记录首个**内容**事件在 1052 ms，差了 840 ms。没有猜，
     写了一次性探针脚本打印真实 chunk 形状，看到 DeepSeek 的第 1 个 chunk 是
     `delta={'content': '', 'role': 'assistant'}`（**content 是空串**），
     真正的第一个 token 在第 2 个 chunk。于是新增 `first_content_ms`，
     并保留 `ttft_ms`（语义明确为"流已打开"）。
  3. **`raise_for_status()` 不带响应体**：我本意是"出错时把上游 error JSON 带进异常"，
     结果 `httpx` 的 `HTTPStatusError` 消息只有状态码 + "For more information check"
     链接——是我自己的测试断言把它抓出来的。改为读完 body 后显式构造异常消息。
  4. **两个既有测试红了，而它们红得有道理**：`test_agent_service` / `test_api`
     原来断言"SSE 事件数 == 回放事件数"，这在只有 durable 事件时成立；
     流式事件只推流不落库后就不成立了。**改的是测试的假设，不是产品行为**——
     并把断言改成"过滤掉流式类型后逐一对齐"，同时补上重连回归用例。
  5. **`is_complete` 的语义坑**：它取自当前 chunk 的 `finish_reason`，不是"这是最后
     一个 chunk"。因此正文增量通常都是 `is_complete=false`，客户端要靠随后到来的
     durable `assistant_message` 落定整条消息（两者用 `message_id` 关联）。
  6. 我自己写的流式断言里放了一个"还没闭合的转义序列"用例，暴露出 `\u` 未收全时
     会显示乱码，已在 `unescapeJsonFragment` 里改为等后续分片。
- **⭐ 面试可用点**：
  - "我把流式接上后，原本 372 个测试红了 2 个，断言是'SSE 事件数 == 回放事件数'。
    一查发现是**真的数据丢失**：我的推流端按所有事件编号、落库端按只落库的事件编号，
    两套 seq。客户端拿推流的 last_seq 去重连，服务端按落库编号过滤，
    在特定位置**正好跳过 `final_answer`**——用户重连后永远看不到结果。
    这个 bug 在只有 durable 事件时是休眠的，是流式把它激活的。
    我改成 `append` 返回落库后的那条、推流端只对 durable 事件推进游标，
    并加了回归测试：**对每一条 durable 事件都用它自己的 seq 重连，断言恰好拿到其后的那些**。"
  - "我一开始按 tarko 的口径只记'首个 chunk'当首字延迟，**结果它报 186ms、
    而用户实际等了 624–801ms**。我没有直接改口径，而是写了个探针脚本把真实
    chunk 打出来：DeepSeek 的第一个 chunk 是 `content: ''` 只带 role 的空包，
    真正的 token 在后面。所以我**两个口径都留着**——`ttft_ms` 语义是'流已打开'、
    `first_content_ms` 是'用户看到第一个字'——并在文档里写清差 4.1–5.1 倍。
    **报延迟必须说清包含什么，否则就是在用数字误导人。**"
  - "流式实测：用户看到第一个字从 1.3–1.5 秒提前到 0.62–0.80 秒（约 2 倍），
    但**整段到齐反而略慢**（SSE 往返开销）。这是个真实取舍，我把它一起写进文档，
    而不是只报好消息。"
  - "ReAct 文本协议下助手消息的正文就是动作 JSON，流式一开就会看着
    `{"action_type":"generate_i` 一个字一个字打出来。我的处理是**宁可暂时不显示
    也不泄漏协议**：完整 JSON 就取 answer，半截 JSON 就只显示已到达的 answer 片段，
    拿不到就空着。测试里我把动作 JSON 的**每一个前缀**都跑了一遍断言不泄漏。"
- **待办 / 残留风险**：
  1. 流式工具调用参数事件（`assistant_streaming_tool_call`）默认关闭（同 tarko），
     只在 native 引擎下有增量数据；prompt/structured 引擎不填充 `argument_deltas`。
  2. `is_complete` 永远取自 `finish_reason`，因此 UI 靠 durable `assistant_message`
     落定；若将来要"纯流式客户端"，需要额外发一条终止事件。
  3. `first_content_ms` 目前只进事件与报告，`Trace`/`/api/usage` 尚未聚合它。
  4. TTLT/首个 chunk 的指标在非流式后端下是"整段耗时"，靠 `streamed=False` 区分，
     报告层必须读这个标记，否则会误读。
  5. 前端断线重连只在异常路径触发，未做"心跳超时"判定；也没有对 `events?after=`
     做幂等去重（靠 id 相同自然覆盖，未显式验证）。

- **相关文件**：`backend/app/runtime/model/{client,openai}.py`、
  `backend/app/runtime/core/runner/stream_adapter.py`、`backend/app/runtime/core/agent.py`、
  `backend/app/runtime/tool/engine/{base,native}.py`、`backend/app/dao/{repositories,sqlite}.py`、
  `backend/app/services/agent_service.py`、`backend/scripts/demo_stream.py`、
  `frontend/src/lib/{chatStream,sse}.ts`、`frontend/src/App.tsx`

## 2026-10-08

## 2026-10-09

### [主题 1 · RAG] 混合检索（BM25+稠密 RRF）+ cross-encoder 重排，四臂消融

- **变更类型**：功能新增（检索模块）+ 消融实验
- **背景与问题**：基线 Recall@1 只有 0.5171——32pp 的正确内容排在第 2~5 位、16% 连前 5 都没进。
  前者是排序问题（重排可解），后者是召回问题（需稀疏检索补稠密弱项）。
- **候选方案与取舍**：
  - **稀疏实现**：`rank_bm25` 库 vs 自研字符二元组 BM25 → 选自研。中文不引入 jieba
    等分词依赖，字符二元组对"型号/编号/数字串"足够好，且几十行便于控制与测试。
  - **融合方式**：分数加权 vs **RRF** → 选 RRF。BM25 分数无上界、余弦在 [-1,1]，
    量纲不可比；做归一化会引入"候选集大小决定权重"的副作用。RRF 只用排名，无需调参。
  - **重排模型**：`BAAI/bge-reranker-v2-m3` vs `cross-encoder/mmarco-mMiniLMv2` →
    **被迫选后者**：前者在本机网络反复中途断流（停在 1,628MB），后者 448MB 且推理快约 4 倍。
    这是一次由环境决定的妥协，已如实记录（换回 v2-m3 数字应更高）。
- **实现要点**：
  1. `app/rag/sparse.py`：字符二元组 BM25（k1=1.5, b=0.75），按 id 幂等覆盖。
  2. `app/rag/reranker.py`：`Reranker` 抽象 + `BgeReranker`（懒加载、类级缓存、`asyncio.to_thread`），
     输出经 sigmoid 归一到 (0,1)。
  3. `app/rag/hybrid.py`：`reciprocal_rank_fusion` + `HybridRetriever`，
     接口与 `Retriever` 一致，可直接替换进既有评测流程。
  4. `retrieval_runner` 拆出 `evaluate_indexed`（**只测量、不索引**）：消融四条臂共用同一份
     chunk 与向量，否则效果差异里会混入切块/编码差异，且 4 次重编码要多花约 30 分钟。
  5. `scripts/run_ablation.py`：四臂 runner，支持 `--only/--merge/--rerender`；
     **测量结果先落盘再渲染**（因为出图代码崩过一次，3 分钟测量全丢）。
- **消融对比表**（234 条真实标注，k=5，召回池 20）：
  | 实验臂 | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | 未完全命中 |
  |---|---|---|---|---|---|---|
  | 基线（仅稠密） | 0.5171 | 0.7393 | 0.8376 | 0.6376 | 0.7358 | 38 |
  | + 重排 | 0.7735 | 0.8974 | 0.9188 | 0.8370 | 0.9091 | 19 |
  | + 混合 | 0.6239 | 0.8675 | 0.9316 | 0.7488 | 0.8427 | 16 |
  | + 混合 + 重排 | **0.7778** | **0.9145** | **0.9487** | **0.8489** | **0.9335** | **12** |
  增量：重排 R@1 **+25.64pp**；混合 R@5 **+9.40pp**；两者都加 R@5 **+11.11pp**。
- **交互效应为负（关键发现）**：R@1 −10.26pp、R@5 −6.41pp、nDCG −8.25pp
  → 两个模块**重叠**而非互补，救的是同一批失败用例；单看各自增益会高估组合收益 6~11pp。
  工程含义：**只做一个就优先做重排**（收益更大，且不用维护稀疏索引）。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/rag/sparse.py` | 新增 | 字符二元组 BM25 索引 | 补稠密向量对数字/型号不敏感的弱项 |
  | `backend/app/rag/reranker.py` | 新增 | cross-encoder 重排器抽象与实现 | 双塔无法表达 query-doc 交互，需精排 |
  | `backend/app/rag/hybrid.py` | 新增 | RRF 融合 + `HybridRetriever` | 两路召回融合，接口与 `Retriever` 一致 |
  | `backend/app/evaluator/retrieval_runner.py` | 新增 `evaluate_indexed` | 把"索引"与"测量"拆开 | 消融四臂共用同一份 chunk/向量 |
  | `backend/scripts/run_ablation.py` | 新增 | 四臂 runner + 对照表 + 性能图 | 支撑本主题的实验 |
  | `backend/app/evaluator/chart.py` | 新增 `save_ablation_chart` | 分组柱状图 + 增益归因 + 交互差标注 | 性能图用图呈现 |
- **验证与数据**：测试 `331 → 372 passed`；`ruff` 全过；基线**两次独立运行逐位复现**
  （0.5171/0.8376），证明测量链路可靠。
- **踩坑与改进**：
  1. **静默停流不会抛异常**：网速问题表现为下载"卡住"而非报错，重试循环永远触发不了。
     修法：`socket.setdefaulttimeout(30)` 让停流变成可捕获异常，再靠 `.incomplete` 续传。
     实测端点差异巨大：**hf-mirror 8 MB/分钟 vs 官方 101 MB/分钟**——别用镜像。
  2. **出图代码崩溃导致测量数据全丢**：`KeyError: 'R@1'`（把显示标签当字段名索引），
     3 分钟的测量白跑。修法：① 修正字段名/标签混用；② **测量结果先落盘再渲染**。
  3. **我把自己的预测写进了文档，然后被数据推翻**：原写"重排只改顺序、Recall@k 不该变"，
     实测 +8.12pp。原因是**召回池 20 > k 5**，重排是"从池里重挑 k 条"。
     已改正代码注释、表格说明、测试断言（原测试断言的正是错误说法）与文档。
- **⭐ 面试可用点**：
  - "四臂消融：重排让 Recall@1 **+25.6pp**、混合让 Recall@5 **+9.4pp（未命中 38→16）**、
    两个都加到 **94.9%**。但**交互差是 −6~−11pp**——两个模块救的是同一批用例，
    单看各自增益会把组合收益高估近一倍。所以只做一个就优先做重排。"
  - "我把'重排只改顺序、Recall@k 不该变'写进了文档，然后被自己的数据推翻：
    召回池 20 > k 5 时，重排是从池里重挑 k 条，Recall 当然会涨。
    **我把文档、注释和那条测试断言一起改了**——测试里编码的是我的错误认知，该改的是测试。"
  - "出图代码崩了一次，3 分钟测量全丢，所以我把'测量结果先落盘'写成了硬性顺序。"
- **待办 / 残留风险**：
  1. 重排模型因网络被迫降级（mmarco-mMiniLMv2 而非 bge-reranker-v2-m3），换回后应重测；
  2. 重排 CPU 延迟 ≈0.85 秒/查询，生产需 GPU 或缩小召回池；
  3. 召回池大小（20）未做扫描，是下一个可消融的维度；
  4. 标注缺陷（14%）仍在污染指标，多 quote 标注尚未做。

- **相关文件**：`backend/app/rag/{sparse,reranker,hybrid}.py`、`backend/scripts/run_ablation.py`、
  `docs/evals/ablation-final.{md,json}`、`docs/evals/charts/ablation-final.png`、
  `docs/RAG_TECH_STACK_AND_PERFORMANCE.md`（第五、六节）

### [基线冻结] RAG 检索链路 v1 定为本轮基线

- **变更类型**：基线冻结（不改代码，只固定口径与数字）
- **一句话流程**：pypdf 逐页抽取 + 质量门禁清洗 → 自研结构解析识别章节 → 定长 500/50 切块 →
  bge-m3 编码 1024 维入向量库 → 查询编码后稠密 top-k 余弦检索 → quote 级标注算
  Recall@k / MRR / nDCG 并附随机基线护栏。
- **基线数字**（234 条真实标注 / k=5 / 内存精确检索）：
  | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 | 随机基线@5 |
  |---|---|---|---|---|---|
  | 0.5171 | 0.7393 | **0.8376** | 0.6376 | 0.7358 | 0.0105 |
- **为什么冻结**：后续要依次上重排、混合检索、查询改写，没有固定基线就无法判断某项改动到底
  贡献了多少；而且**排序类指标与召回类指标必须分开看**（重排只应改善前者），不先约好口径，
  很容易把"排序变好"误读成"召回变好"。
- **对照规则**：① 必须用同一套 234 条标注重跑；② 排序类（@1/MRR/nDCG）与召回类（@5）分开记录；
  ③ 召回类改进只看 38 条 badcase 是否被救回，不看总体均值。
- **38 条 badcase 归因**：语义距离 61% / 数字枚举 26% / 标注缺陷 14%
  → 因此"修标注"排在"混合检索"之前；真实检索失败率约 14%（非 16.24%）。
- **⭐ 面试可用点**：见 `docs/RAG_TECH_STACK_AND_PERFORMANCE.md` 第五节。
- **相关文件**：`docs/RAG_TECH_STACK_AND_PERFORMANCE.md`、`docs/evals/charts/rag-stack-flow.png`、
  `backend/docs/evals/nio-esg-bge-fixed-detail.md`

### [评测工程] 一键评测矩阵 + 复现性排查（并如实登记一个未解释的不一致）

> 本次只做"让人能自己跑出可复现数字"这件事：一键脚本、前置检查、运行文档，
> 以及沿途抓到的三个真实缺陷。

- **变更类型**：评测建设 + 缺陷修复
- **背景与问题**：此前评测靠临时脚本跑，跑完即删——**数字只存在于日志里，用户无法自己复现**。而且缺一个"开跑前告诉你要准备什么"的入口，失败时报的是栈而不是"缺什么、怎么补"。
- **候选方案与取舍**：
  - **① 一键脚本 vs 让人手动跑三次**：选一键矩阵。理由：**语料只解析一次**（含一份 40MB/175 页 PDF，抽取约 90 秒），分三次跑要重复三次；且配置差异会被显式记录，避免"拿不同配置的数字互相比较"。
  - **② 进程内跑 vs shell 调用单配置脚本**：选进程内。shell 调用会让语料被重复解析，且无法共享已加载的模型。
  - **③ 权威数字用哪个向量库**：见下方"复现性排查"——最终选 **memory**。
- **实现要点**：
  1. 新增 `scripts/run_eval_suite.py`：配置矩阵（baseline / bge-fixed / bge-structure）、前置条件检查（缺什么补什么）、语料单次解析、逐配置落盘报告、打印并写出对照表。
  2. `--list / --fast / --only <key>` 便于分级使用：`--fast` 秒级、不需要模型。
  3. 对照表落盘为 `docs/evals/COMPARISON-<时间戳>.md`，含"读法"段落（自动指出最高 Recall 与最高 MRR 是否同一个配置）。
  4. 新增 `docs/evals/HOWTO.md`：从零开始（环境 → 放文档 → 生成标注 → 模型下载 → 跑评测 → 读结果 → 常见问题）。
  5. `docs/evals/README.md` 改为报告索引：权威报告表、历史报告、复现命令、**已知问题**。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/scripts/run_eval_suite.py` | 新增文件 | 评测矩阵 + 前置检查 + 对照表 | 一条命令跑出可复现数字 |
  | `backend/scripts/run_eval.py` | `_run` / `build_vector_store` | 拆分 `_run_with`，跑完**显式关闭** Qdrant client | 见踩坑 1 |
  | `backend/app/rag/vector_store_qdrant.py` | `__init__` / `search` | 新增 `exact` 开关（服务端生效） | 评测需要精确检索 |
  | `backend/tests/test_vector_store.py` | 新增用例 | 精确模式下与内存实现逐条排序一致 | 锁住一致性 |
  | `docs/evals/HOWTO.md` | 新增文件 | 从零到跑出数字的完整步骤 | 让用户能自己跑 |
  | `docs/evals/README.md` | 重写主体 | 权威报告表 + 已知问题 + 复现命令 | "测评结果在哪"一眼可答 |
- **验证与数据**（真实语料 5 篇 / 213,690 字 / 24 条标注 / k=5 / 内存向量库）：
  | 配置 | chunk | R@1 | R@3 | R@5 | MRR | nDCG@5 | 未命中 |
  |---|---|---|---|---|---|---|---|
  | baseline（hashing + 定长） | 476 | 0.1250 | 0.2083 | 0.2917 | 0.1806 | 0.2080 | 17 |
  | **bge-fixed（bge-m3 + 定长）** | 476 | **0.4167** | **0.6667** | **0.7917** | 0.5590 | 0.6173 | 5 |
  | bge-structure（bge-m3 + 章节切块） | 543 | 0.2917 | 0.5417 | 0.6667 | 0.4319 | 0.4905 | 8 |
  - **复现性**：memory 路径下 `bge-fixed` 连续 3 次跑出**完全相同**的 0.7917 / 0.5590 / 0.6173
  - 测试：`300 → 301 passed`；`ruff check app scripts tests` 全过
- **踩坑与改进**：
  1. **Qdrant 本地模式会锁定存储目录**：一键矩阵跑到第三个配置时崩了，报
     `Storage folder ... is already accessed by another instance`——上一个配置的 client 没关。
     修法：每个配置跑完在 `finally` 里 `close()`；单配置 CLI 也一并加上。
     **这个 bug 只有"真的把整套跑一遍"才会暴露。**
  2. **`--overlap` 在结构切块下被静默忽略**：命令行给了参数却不生效。已修（透传为 `overlap_tokens`），
     默认重叠量统一为 50。
  3. **同一配置两次跑出不同指标（0.7917 vs 0.7083），而且我第一个假设是错的**：
     我以为是 Qdrant 的 ANN 近似检索 → **被客户端告警当场推翻**：本地模式本身就是精确暴力检索
     （`Local mode performs exact (brute-force) search, so search_params has no effect`）。
     继续排查：同进程内给定**相同向量**时两个实现的逐条命中 **0/6 不一致**、点数都是 476
     → **差异不在存储层，在向量层**。成因**至今未定位**。
     当前处理：**权威评测改用内存向量库**（精确、已验证稳定），Qdrant 继续用于持久化/过滤/服务端；
     该问题如实登记在 `docs/evals/README.md` 的「已知问题」段落，不掩盖、不猜测。
- **⭐ 面试可用点**：
  - "我发现同一个配置两次跑出不同指标（0.7917 与 0.7083）。我的第一个假设是 Qdrant 用了 ANN 近似检索，**结果被客户端的一句告警当场推翻**——本地模式本来就是精确暴力检索。于是我换了个判据：同进程内给两个实现喂**相同的向量**，逐条命中完全一致、点数也一样，所以差异不在存储层。**结论是：指标不可复现，而且我还没找到原因**——我把这条如实写进了评测文档的'已知问题'，并把权威数字切到可复现的实现上。**不知道就说不知道，比编一个解释安全。**"
  - "我坚持让评测脚本自带前置检查。之前失败时报的是一串栈，现在直接告诉你'缺少标注集，请先跑 `python -m scripts.build_evalset`'。**工具给人用，就要在出错的地方替人想一步。**"
  - "一键矩阵里我发现 Qdrant 本地模式会锁定存储目录，上个配置的 client 不关下一个就打不开——**这个 bug 只在'把整套真的跑一遍'时才会出现**，单测和单配置运行都发现不了。"
- **待办 / 残留风险**：
  1. **Qdrant 评测路径的不一致未定位**（最高优先）：已知同向量下两实现一致，故怀疑与索引写入路径有关；下一步打算固定 `torch` 线程数与随机种子、并对比两条路径实际写入的向量哈希。
  2. **结构切块落后定长 12.5pp 仍未解释**：建议用 small-to-big 检索验证（小块检索 + 返回父章节）。
  3. 产品链路仍未接线（`AgentService` 不注册 `knowledge_search`、无知识库 API）。
  4. 混合检索 / 重排序未做；表格未解析；`estimate_tokens` 仍是启发式。
  5. 标注 24 条全部未经人工审核，分数偏乐观。

- **相关文件**：`backend/scripts/{run_eval_suite,run_eval}.py`、`backend/app/rag/vector_store_qdrant.py`、`backend/tests/test_vector_store.py`、`docs/evals/{README,HOWTO,COMPARISON-*}.md`

### [向量库] 接入 Qdrant：语义一致 + 检索延迟减半 + 元数据过滤

> 本次只做向量库替换（内存 → Qdrant）。产品链路接线（知识库 API / 启动建索引）、
> 混合检索、重排序仍属后续。

- **变更类型**：新增能力（真实向量库）
- **背景与问题**：`InMemoryVectorStore` 是"Python list + 全量余弦"，没有 ANN 索引、没有持久化、没有元数据过滤、不支持按文档删除。语料从 80 块涨到 500+ 块后，这既是性能问题也是能力缺口（引用溯源需要按 `doc_id`/`lang` 过滤）。
- **候选方案与取舍**：
  - **① 部署形态**：Docker 服务端 vs **本地进程内模式**（`QdrantClient(path=...)`）。选后者作默认：它是**真实的 Qdrant 引擎**（Rust 实现），开发/评测/单测都不需要先起容器；服务端用 `url=` 切换，`docker-compose` 里也补了 qdrant 服务。两者共用同一份实现。
  - **② 接口是否扩展**：只实现已有的 `add`/`search` vs **增加 `add_many` 与 `filters`**。选后者：批量写入是真实向量库的核心收益（一次往返 vs 546 次）；元数据过滤是 Qdrant 的招牌能力，且本项目已有 `doc_id`/`lang`/`section_path` 可用。
  - **③ 语义对齐**：让两个实现"差不多就行" vs **契约测试逐条对齐**。选后者——**语义不一致会让所有对照实验失真**。因此把内存实现也改成 upsert 覆盖语义，并抽出共用的 `matches_filters`。
- **实现要点**：
  1. `VectorStore` 增加 `add_many`（默认逐条，真实库覆写）、`search(..., filters=...)`；新增共用判定 `matches_filters`（`doc_id` 特指 `document_id`）。
  2. `InMemoryVectorStore` 补 `id → 位置` 索引做 O(1) upsert（原先逐条线性查找，上千 chunk 会退化成 O(n²)）。
  3. 新增 `QdrantVectorStore`：集合按首次写入的向量长度**惰性创建**、payload 存正文与全部结构元数据、`query_points` 带回 payload、可传 `Filter`、`count` / `delete_document` / `recreate`。
  4. 同步客户端调用一律包 `asyncio.to_thread`，避免阻塞事件循环。
  5. 评测 CLI 增加 `--vector-store memory|qdrant`、`--qdrant-path/--qdrant-url/--qdrant-reuse`；报告配置表显示向量库。
  6. **评测默认先清空集合**：本地持久化模式下集合会留存上一次的点，不清会**静默污染指标**。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/rag/vector_store.py` | `VectorStore` / `InMemoryVectorStore` | 新增 `add_many`、`filters`、`matches_filters`；内存实现改 upsert + id 索引 | 两个实现语义必须一致 |
  | `backend/app/rag/vector_store_qdrant.py` | 新增文件 | Qdrant 实现（惰性建集合、payload 元数据、过滤、批量、持久化、按文档删除） | 真实 ANN + 持久化 + 过滤 |
  | `backend/app/rag/retriever.py` | `add_document` / `add_chunks` / `search` | 改批写入；`search` 透传 `filters` | 一次往返 vs 上百次 |
  | `backend/scripts/run_eval.py` | `build_vector_store` / CLI 参数 | `--vector-store` 等四个参数，非复用模式先清集合 | 可复现的对照 |
  | `backend/app/evaluator/retrieval_runner.py` | 报告配置表 | 显示向量库 | 报告要说明用了什么 |
  | `backend/app/core/config.py` | `Settings` | 新增 `vector_store`/`qdrant_url`/`qdrant_path`/`qdrant_collection` | 部署配置面 |
  | `docker-compose.yml` | services / volumes | 新增 `qdrant` 服务与 `qdrant_data` 卷 | 服务端模式一键起 |
  | `backend/tests/test_vector_store.py` | 新增 21 用例 | 契约测试（同一批用例跑两个实现）+ Qdrant 专有 | 一致性靠测试锁住 |
- **验证与数据**（真实语料 5 篇 / 24 条标注 / structure / bge-m3）：
  | 向量库 | chunk 数 | R@5 | MRR | nDCG@5 | 单次检索延迟 |
  |---|---|---|---|---|---|
  | memory | 546 | 0.6667 | 0.4299 | 0.4887 | **151.0 ms** |
  | qdrant（本地持久化） | 546 | 0.6667 | 0.4299 | 0.4887 | **68.4 ms** |
  - **语义一致性 ✅ 指标逐位相同** → Qdrant 实现正确，不是"能跑就行"
  - 检索延迟 151.0 → 68.4 ms（**2.2×**）；该数字**含查询编码**（bge-m3 CPU 约 60ms），因此纯向量检索部分的提速更大
  - Qdrant 点数 546，与 chunk 数一致（校验写入完整）
  - 测试：`279 → 300 passed`；`ruff check app scripts tests` 全过
- **踩坑与改进**：
  1. **Qdrant 的 point id 只接受无符号整数或合法 UUID**，而本项目 `chunk_id` 是可读字符串（`LIMS实验室资质使用手册-0001`）——11 个契约测试一次性全红。修法：**确定性 UUIDv5 映射**（固定命名空间），同一 `chunk_id` 永远得到同一 point id，因此 upsert 与"重新灌库覆盖"都成立；原始可读 id 存 payload 的 `chunk_id` 并在读取时还原。
  2. **同一 id 覆盖语义原先两边不一致**：Qdrant 天然 upsert，而内存实现是 append（会重复）。契约测试把它暴露出来，已统一为覆盖语义。
  3. **持久化模式会静默污染评测**：集合留存上一次的点，第二次跑评测就等于"旧语料 + 新语料"混检。修法：评测默认 `recreate()`，只显式传 `--qdrant-reuse` 才复用。
  4. 内存实现在小语料下**更慢**（151ms vs 68ms）——因为它是 Python 层全量余弦。这条数据说明"Qdrant 的价值在索引与持久化，不在'换个库就更快'的直觉"。
- **⭐ 面试可用点**：
  - "接 Qdrant 时 11 个契约测试一下全红，原因很具体：**Qdrant 的 point id 只接受整数或合法 UUID**，而我的 chunk id 是可读字符串。我没有改成 UUID 了事，而是做了**确定性 UUIDv5 映射**——这样同一个 chunk id 永远映射到同一个点，重新灌库是覆盖而不是堆积，同时可读 id 仍能从 payload 还原。"
  - "我把同一批用例跑在两个向量库实现上，**要求指标逐位相同**。这不是较真：只要两个实现语义有偏差，我前面所有'切片策略 A vs B'的对照实验就全部失真。事实上这个契约测试当场就抓出一个不一致——内存实现是 append、Qdrant 是 upsert，同 id 会重复。"
  - "换 Qdrant 后单次检索从 151ms 降到 68ms，但这个数字**包含查询编码**（bge-m3 在 CPU 上约 60ms），所以纯向量检索那部分提升更大。我特意把这个口径写清楚——**报延迟必须说清包含什么**，否则就是在用数字误导人。"
- **待办 / 残留风险**：
  1. **产品链路尚未接线**：`AgentService` 仍不注册 `knowledge_search` 工具，知识库也没有 API；Qdrant 目前只在评测链路里用。这是主题 1 的下一步（离线建索引 + 启动加载 + 知识库 API）。
  2. 混合检索（BM25 + 稠密）与重排序未做；bge-m3 的 `sparse_linear.pt` / `colbert_linear.pt` 已随模型下载、尚未使用。
  3. 结构切块落后定长 12.5pp 的结论仍未解决（建议用 small-to-big 验证）。
  4. 表格未解析；`estimate_tokens` 仍是启发式。
  5. `docker-compose.yml` 与 `backend/app/core/config.py` 本次改动与会话前的既有未提交改动**混在一起提交**，如需拆分请 `git reset --soft HEAD~1` 后重新分组。

- **相关文件**：`backend/app/rag/{vector_store,vector_store_qdrant,retriever}.py`、`backend/scripts/run_eval.py`、`backend/app/core/config.py`、`docker-compose.yml`、`backend/tests/test_vector_store.py`

### [真实 Embedding] 接入 bge-m3：Recall@5 从 0.29 跳到 0.79，但结构切块仍未胜出

> 本次只做 embedding 替换（bge-m3 本地推理 + 批量编码）。Qdrant、表格解析、
> small-to-big 检索均属后续。

- **变更类型**：新增能力（真实语义 embedding）
- **背景与问题**：此前所有对照都建立在"字符频率哈希"这个**无语义的占位模型**上。它测不出结构切块的价值（见上一条记录），也让人无法判断检索链路的真实水平——**尺子本身是失真的**。
- **候选方案与取舍**：
  - **① 本地模型 vs API**：选**本地 bge-m3**。理由：评测语料含企业内部文档，走第三方 API 有合规风险；本地可离线复现、免 key。代价：依赖重（torch）、首次下载 2.2GB。
  - **② 模型放哪**：系统缓存 vs **项目内 `data/models`**（gitignore）。选后者：可复现、可整体删除、不污染用户目录。
  - **③ 是否加 instruction 前缀**：不加。bge-m3 的稠密检索是 query/passage 同分布用法；`为这个句子生成表示：` 那套是 bge-v1.5 中文模型的用法，套到 m3 上会掉点。
  - **④ 批量 vs 逐条**：新增 `Embedder.embed_batch`（默认退化为逐条），真实实现覆写。**逐条编码 500+ chunk 在 CPU 上慢到不可用**，实测批编码 476 chunk 约 130s。
- **实现要点**：
  1. `Embedder` 增加 `embed_batch` 抽象（带默认实现，避免破坏既有实现类）。
  2. 新增 `app/rag/embedder_bge.py`：**懒加载 + 进程级单例**（评测会构造多个 Retriever，反复加载模型会慢到不可用）、向量归一化、批编码放入 `asyncio.to_thread` 避免阻塞事件循环、依赖懒导入（未安装时仍可 import 模块并可单测）。
  3. `Retriever.add_document` / `add_chunks` 改走批编码。
  4. CLI 增加 `--embedder hashing|bge-m3`；报告配置表显示 embedding 名称。
  5. `sentence-transformers` 单独放 `[project.optional-dependencies].rag`——引入 torch、体积大，纯跑单测的 CI 可以不装。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/rag/embedder.py` | `Embedder` | 新增 `embed_batch`（默认逐条） | 批编码是真实模型的可用性前提 |
  | `backend/app/rag/embedder_bge.py` | 新增文件 | bge-m3 本地 embedding（懒加载单例、归一化、批推理、`HF_HUB_DISABLE_XET` 兜底） | 真实语义向量 |
  | `backend/app/rag/retriever.py` | `add_document` / `add_chunks` | 改为批编码后再入库 | 逐条编码慢到不可用 |
  | `backend/app/evaluator/retrieval_runner.py` | `index_corpus` / `run_retrieval_eval` | 新增 `prepend_breadcrumb` 开关并写入报告配置 | 面包屑是否进嵌入文本是影响效果的开关 |
  | `backend/scripts/run_eval.py` | `build_embedder` / `--embedder` | 支持 hashing 与 bge-m3 切换 | 一条命令复现对照 |
  | `backend/pyproject.toml` | `[project.optional-dependencies].rag` | 登记 `sentence-transformers>=6.0` | 重依赖单独成组 |
  | `backend/tests/test_embedder_bge.py` | 新增 10 用例 | 归一化、批编码契约、Retriever 走批编码、依赖缺失报错可执行 | **不加载真实模型**，单测不触发 2GB 下载 |
- **验证与数据**（真实语料 5 篇 / 24 条标注 / k=5）：
  | 配置 | chunk 数 | R@1 | R@3 | R@5 | MRR | nDCG@5 | 耗时 |
  |---|---|---|---|---|---|---|---|
  | hashing + 定长（旧基线） | 476 | 0.1250 | 0.2083 | **0.2917** | 0.1806 | 0.2080 | <1s |
  | hashing + 结构 | 546 | 0.1250 | 0.2500 | 0.2500 | 0.1806 | 0.1984 | <1s |
  | **bge-m3 + 定长** | 476 | **0.4167** | **0.6667** | **0.7917** | **0.5590** | **0.6173** | 180s |
  | bge-m3 + 结构（面包屑开） | 546 | 0.2917 | 0.5417 | 0.6667 | 0.4299 | 0.4887 | 171s |
  | bge-m3 + 结构（面包屑关） | 546 | 0.3333 | 0.5833 | 0.5833 | 0.4375 | 0.4747 | 170s |
  | bge-m3 + 结构（面包屑关，mt=300） | 876 | 0.3333 | 0.5833 | 0.6667 | 0.4562 | 0.5351 | 180s |
  - **换模型带来的提升**：Recall@5 `0.2917 → 0.7917`（**+50.0pp**）、Recall@1 `0.1250 → 0.4167`（**3.3×**）、MRR `0.1806 → 0.5590`（**3.1×**）
  - 接入自检：1024 维、`‖q‖=1.000000`、语义有效（查询↔相关 0.8591 vs 查询↔不相关 0.4481）
  - 测试：`269 → 279 passed`；`ruff check app scripts tests` 全过
- **踩坑与改进**：
  1. **`snapshot_download` 显示"下载完成"但只有 42MB**：`allow_patterns=["*.safetensors"]` 把权重整个跳过了——**bge-m3 的权重是 `pytorch_model.bin`（2166MB），不是 `model.safetensors`**。这也是 transformers 报"目录里缺少 pytorch_model.bin"的真正原因。教训：**过滤模式要按仓库真实文件列表写**，别按惯例猜。
  2. **镜像站不支持 HF 的 Xet 存储后端**：`hf-xet` 已安装的情况下走 hf-mirror 会失败。修法：`HF_HUB_DISABLE_XET=1`（已写进 `BgeM3Embedder._load()` 与下载脚本）；另外上一次失败会留下 `.no_exist` 标记，必须清掉否则 hub 会跳过该文件。
  3. **用 PowerShell 的 `Get-Content/Set-Content` 改 UTF-8 源码，把中文双重编码搞坏了**（`"""评测入口` 变成 `"""璇勬祴鍏ュ彛`）。修法：`git checkout` 恢复后用编辑工具重做。**教训：这个仓库的 UTF-8 文件不要用 PowerShell 文本管道改。**
  4. **面包屑不是结构切块落后的主因**：关掉它 R@1 与 MRR 略升（0.2917→0.3333、0.4299→0.4375），R@5 反而略降。原先的假设被数据否定。
- **⭐ 面试可用点**：
  - "我把占位 embedding 换成 bge-m3，**Recall@5 从 0.29 直接跳到 0.79，MRR 翻了 3 倍**。这之前我做过很多切块策略的对照，但都在一把失真的尺子上量——**先换掉测量工具，再谈优化**，这是我这次最大的收获。"
  - "接 bge-m3 时踩了两个坑：一是下载显示成功但只有 42MB，因为我按惯例过滤 `*.safetensors`，而 bge-m3 的权重其实是 `pytorch_model.bin`；二是国内镜像不支持 HF 的 Xet 存储后端，要显式禁用。两件事都不是模型的问题，是**环境与约定**的问题——所以我给 `_load()` 里加了兜底，并在单测里断言依赖缺失时报出可执行的安装提示。"
  - "换到真实语义模型后，结构切块**仍然**落后定长滑动窗口 12.5pp。我没有硬凑结论说'结构切块更好'，而是给了可证的判断：**这次评测只量了检索命中，而结构切块的真正价值是引用溯源、章节上下文和 small-to-big——这些定长切块根本给不了**。要验证它的价值，得换评测目标（端到端答案质量 / 引用正确率），而不是继续调 chunk 参数。"
- **待办 / 残留风险**：
  1. **结构切块为何落后仍未定论**：已排除面包屑（关了无改善）、尺寸（mt=300 只改善 MRR）。剩余假设：结构 chunk 平均更短、且**同一 section 内的 chunk 语义高度相似**导致 top-5 被同章节内容挤占。下一步用 small-to-big（小块检索 + 返回父章节）验证——它本就能同时拿到两边的收益。
  2. **评测目标需要升级**：当前只测 chunk 命中，测不出引用溯源与上下文完整性；应增加"引用正确率 / 端到端答案质量"。
  3. Qdrant 未接（仍是内存全量余弦）；表格未解析；`estimate_tokens` 仍是启发式。
  4. bge-m3 的 sparse / colbert 头（`sparse_linear.pt` / `colbert_linear.pt` 已随模型下载）未使用——它们是混合检索与重排序的现成材料。
  5. 模型体积 2.2GB 位于 `backend/data/models`（gitignore）；换机器需重新下载。

- **相关文件**：`backend/app/rag/{embedder,embedder_bge,retriever}.py`、`backend/app/evaluator/retrieval_runner.py`、`backend/scripts/run_eval.py`、`backend/tests/test_embedder_bge.py`、`backend/pyproject.toml`

### [检索效果对照] 结构切块接入评测：一次被"控制变量"救回来的结论

> 本次只做两件事：① 把结构切块接入检索评测，产出"结构 vs 定长"对照；② 层级一致性校验 + 语言分轨。表格解析与 bge-m3/Qdrant 仍属后续。

- **变更类型**：评测建设 + 缺陷修复
- **背景与问题**：结构切块已经产出带 `section_path/page/tokens` 的 chunk，但 `run_eval` 仍走定长切块，因此**没有"结构感知到底有没有用"的数字**。同时上一轮抽检发现 NIO 报告的章节层级错乱（`循环经济 > 1.4 重要性议题分析`）、中英对照文档英文小节挂到中文章节下。
- **候选方案与取舍**：
  - **① 结构切块如何入库**：改 `Retriever` 的既有接口 vs 新增 `add_chunks` 路径 → 选新增。两条路径（定长/结构）**并存**，共用同一套检索与评测口径，才能直接对照；直接改原接口会让基线消失。
  - **② 向量库要不要存元数据**：只存正文 vs `Chunk` 增加 `metadata` + `embed_text` → 选后者。**嵌入文本与原文分离**：`embed_text` 带章节面包屑（让向量有上下文），`text` 保持纯净（供展示与引用）。
  - **③ 层级错乱怎么修**：靠 level 排序硬套 vs **编号命名空间 + 脚本一致性校验** → 选后者。`1.1` 可以挂在 `1` 下，但 `1.4` 不能挂在没有编号的 `循环经济` 下；中英不互相嵌套。
  - **④ 语言怎么处理**：整体判文档主语言 vs **逐行判脚本**并阻止跨语言嵌套 → 选后者，因为中英对照文档是逐段交替的。
- **实现要点**：
  1. `Chunk` 增加 `metadata` / `embed_text`；`Retriever.add_chunks()` 走"嵌入 embed_text、存 text"。
  2. `index_corpus(..., chunking="fixed"|"structure")` 与 CLI `--chunking`，报告配置表显示切块策略与 `max_tokens`。
  3. `structure._compatible()` 引入两条新约束：**编号命名空间**与**脚本一致**。
  4. `detect_script()` 逐行分类 `cjk`/`latin`/`neutral`，`Heading`/`Section`/`Chunk` 全线带 `lang`。
  5. `chunker` 新增 **chunk 间重叠**（`overlap_tokens`，默认 60），按文本尾部取并以句子边界对齐；重叠**不得突破尺寸上限**，放不下就放弃重叠。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/rag/vector_store.py` | `Chunk` | 新增 `metadata` / `embed_text` | 结构元数据要有地方存；嵌入文本与原文分离 |
  | `backend/app/rag/retriever.py` | 新增 `add_chunks`；`add_document` 保留 | 结构切块入库路径 | 两条路径并存才能对照 |
  | `backend/app/rag/structure.py` | `Heading`/`Section`/`_compatible`/`detect_script` | 编号命名空间、脚本一致性、`lang` 字段 | 修层级错乱与中英混挂 |
  | `backend/app/rag/chunker.py` | `overlap_tokens` / `_tail_by_tokens` / `_buffer_tokens` | chunk 间重叠（句子边界对齐、不破尺寸上限） | 无重叠会让结构切块在对照中吃亏 |
  | `backend/app/evaluator/retrieval_runner.py` | `SupportsRetrieval` / `index_corpus` / `run_retrieval_eval` / 报告配置 | 支持 `chunking` 与 `max_tokens`，报告显示策略 | 产出可对照的数字 |
  | `backend/scripts/run_eval.py` | 新增 `--chunking` / `--max-tokens` | CLI 支持切换 | 一条命令复现对照 |
  | `backend/tests/test_structure_chunker.py` | 新增 12 用例 | 命名空间、跨语言不嵌套、脚本分类、重叠（含 `_pack` 直测与总长度单调性） | 每条规则都有回归 |
  | `backend/data/_attic/retrieval_cases_1.py` | 从 `app/evaluator/` 移出 | 零引用且导致 44 个 lint 错误的并行产物，移出代码包（保留可恢复） | 清理无用代码，但不销毁他人产出 |
- **验证与数据**：
  - 测试：`259 → 269 passed`；`ruff check app scripts tests` 全过
  - **对照组（真实语料 5 篇 / 24 条标注，占位 hash embedding）**：

    | 配置 | chunk 数 | Recall@1 | Recall@3 | Recall@5 | MRR | nDCG@5 |
    |---|---|---|---|---|---|---|
    | 定长 500 / 重叠 50（基线） | 476 | 0.1250 | 0.2083 | **0.2917** | 0.1806 | 0.2080 |
    | 定长 500 / 重叠 0 | 431 | — | — | 0.2083 | 0.1667 | 0.1776 |
    | 定长 300 / 重叠 0 | 715 | — | — | 0.1667 | 0.1125 | 0.1257 |
    | 结构 400 / 重叠 0 | 623 | 0.1250 | 0.1667 | 0.1667 | 0.1458 | 0.1513 |
    | 结构 400 / 重叠 60 | 664 | 0.1250 | 0.1667 | 0.2083 | 0.1562 | 0.1692 |
    | 结构 500 / 重叠 120 | 546 | 0.1250 | — | 0.2500 | **0.1806** | 0.1984 |

  - 跨节违规在全部配置下恒为 **0**；100% chunk 带章节路径
- **踩坑与改进**：
  1. **第一版对照得出"结构切块更差"（0.2917 → 0.1667），差点据此写下错误结论。** 靠控制变量救回来：单独去掉定长切块的重叠，Recall@5 就从 0.2917 掉到 0.2083（-8.3pp）——**滑动窗口那 50 字重叠，让每个标注 quote 有约两次被召回的机会**，而结构 chunk 当时完全没有重叠。补齐重叠后，结构在同等条件下与定长打平（0.2083 = 0.2083），尺寸对齐后 R@5 0.2500、**MRR 0.1806 与定长持平**。
  2. **重叠实现错了两次**：先按"整段"携带，长文档段落本身超过重叠预算 → 重叠永不生效；改为按文本尾部携带并以句子边界对齐。随后又发现重叠会突破 `max_tokens` 上限（60+300=360），加"放不下就放弃重叠"的守卫。
  3. **测试用例自身误导过我**：用 30 个**完全相同**的句子测重叠，断言恒真；改用互不相同的句子后才暴露"按整段携带失效"。**重复文本会让重叠断言失去意义**。
  4. 脚本分类时明确"逐行"而非"整篇"：中英对照文档是逐段交替的，整篇判主语言会把其中一种语言整段判错。
  5. 清理无用代码时发现 `app/evaluator/retrieval_cases_1.py` 零引用且让 `ruff` 报 44 个错——已移出代码包（未硬删，非本会话产出）。
- **⭐ 面试可用点**：
  - "我第一次跑对照，结构切块比定长**差 12.5 个百分点**。这个结论很反直觉，所以我没急着接受，而是做控制变量：单独把定长切块的 50 字重叠去掉，它的 Recall@5 立刻从 0.2917 掉到 0.2083。**原来差距全部来自重叠，不是来自结构。** 补上重叠后两者在同等条件下打平。这件事让我记住：**A/B 有差异时，第一件事是找混杂变量，而不是接受结论。**"
  - "结构切块的价值在于语义上下文——章节层级、边界完整。但我当前的 embedding 是字符频率词袋模型，**它根本用不了语义信息**；而滑动窗口那种均匀重叠，对词袋匹配恰恰是最优的。所以现在的结论是：**在换成真实语义 embedding 之前，测不出结构切块的价值**。这也是我下一步最优先做的事。"
  - "我用重叠时踩了两次坑：先按整段携带，结果长文档的段落本身就超过重叠预算，重叠永远不生效；改成按文本尾部携带后，又发现它会把 chunk 撑过尺寸上限。最后的规则是——重叠可以要，但**不能以突破尺寸上限为代价，放不下就放弃重叠**。"
- **待办 / 残留风险**：
  1. **结构切块尚未在真实语义 embedding 下评估**：当前结论（打平）只对占位 hash 模型成立；接 bge-m3 后需重跑本对照。
  2. **NIO 的编号噪声仍在**（221 个标题里约 182 个来自编号正则）；命名空间校验修掉了"错挂父级"，但没减少标题数量本身。
  3. 表格未解析；`estimate_tokens` 仍是启发式。
  4. 端到端 Agent 评测（5b）未做。
  5. 本次清理了 `%TEMP%` 下的诊断脚本（含另一会话遗留的若干），均为可复现的临时文件。

- **相关文件**：`backend/app/rag/{structure,chunker,retriever,vector_store}.py`、`backend/app/evaluator/retrieval_runner.py`、`backend/scripts/run_eval.py`、`backend/tests/test_structure_chunker.py`

### [文档解析与切块] 从定长字符窗口到结构感知切块（版面 → 章节 → 标题 → 语义 Chunk）

> 本次只做解析与切块这条链路。表格解析（pdfplumber）、bge-m3 + Qdrant、检索评测接入
> 均属后续步骤，本次不碰。

- **变更类型**：新增能力（结构感知解析与切块）
- **背景与问题**：现有 `splitter.py` 是**定长字符窗口 500/50**，会把"3.2 延迟交付"的正文从中间截断，产出的 chunk 既丢标题又跨节混内容——检索命中后模型根本不知道这段属于哪一节。目标是把"PDF → 版面解析 → 章节识别 → 标题识别 → 表格解析 → 段落解析 → 语义 Chunk"做成流水线，每个 chunk 带 `doc_id / section / parent_section / content` 等结构化元数据。
- **候选方案与取舍**：
  - **① 标题靠什么识别**：字号 vs 目录锚定 vs 编号正则 vs 版式 → **实测否决字号**：pypdf 的 `font_size` 参数恒为 **1.0**（不可用）；有效的 `tm[0]` 缩放只有 8.0/9.0 两档，区分度不足；字体名（`Blue-Sky-Text-SC-Med` vs `-Lig`）虽有字重差异，但实测 Medium 也用在**表格行标签**上，精度不够。改为**三信号融合**：目录锚定（最强）+ 编号正则 + 版式兜底。
  - **② 目录页怎么判定**：全页搜索"目录"二字 vs 只看页首 → 选只看页首。NIO 每页页脚都含"目录"二字，全页搜索会把正文页全判成目录页，进而把正文短行污染进标题词典。
  - **③ 结构识别不出来时**：硬凑标题 vs 降级并如实标注 → 选降级。返回 `strategy="fallback"` + `confidence=0`，chunk 元数据标 `section_source="fallback"`——"知道自己没识别出来"是可度量的。
  - **④ 页脚过滤由谁负责**：cleaner 与 structure 都做 vs 只在 cleaner 做 → 选只在 cleaner。**这一条是踩坑换来的**，见下。
  - **⑤ 检索文本与原文分离**：`embed_text`（面包屑 + 正文，用于 embedding）与 `content`（纯净原文，用于展示与引用）分开存储，支持 small-to-big 检索。
- **实现要点**：
  1. `structure.py` 三信号融合：目录页建**标题词典**（同时支持点线目录与"标题/页码分块"的目录）、`parse_numbering` 收紧编号正则、版式信号要求**页面第一行**。
  2. 目录页本身**不参与**标题检测（否则目录行会把正文标题挤掉，产出大量空 section）。
  3. `_build_sections` 用层级栈维护 `section_path`（支持三级以上），并丢弃只有标题没有正文的空章节。
  4. `chunker.py` 段落重建：中文 PDF 抽取是硬换行，按"行尾是否句末标点"合并；列表项独立成段。
  5. 按 `section_path` 打包，**跨节违规恒为 0**；单段超预算先按句末标点切，仍超则按字符硬切。
  6. `clean_pages` 新增逐页返回（`CleanResult.pages`）并在 `CorpusDoc` 上透出，避免清洗阶段丢掉页码——`page_start/page_end` 是引用溯源的前提。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/rag/structure.py` | 新增文件（整模块） | 目录页判定 / 标题词典 / 编号解析 / 三信号标题识别 / 章节树 | 定长切块丢标题跨节的根因在解析层 |
  | `backend/app/rag/chunker.py` | 新增文件（整模块） | 段落重建 + 结构感知打包 + `Chunk` 元数据 + token 估算 | 输出可溯源、可做 small-to-big 的 chunk |
  | `backend/app/rag/cleaner.py` | `CleanResult` / `_remove_lines` | 新增逐页文本 `pages`（与输入页一一对应） | 清洗不得丢掉页码信息 |
  | `backend/app/evaluator/retrieval_cases.py` | `CorpusDoc` | 新增 `pages` 字段 | 把逐页文本透出给切块层 |
  | `backend/app/evaluator/corpus_loader.py` | `evaluate_document` | 写入 `pages=cleaned.pages` | 同上 |
  | `backend/app/evaluator/evalset_gen.py` | `is_page_query` / `GenStats` | 新增"页数类问题"过滤 + `rejected_page_query` 统计 | 按要求减少页数查询类标注 |
  | `backend/app/evaluator/evalset.py` | 新增 `filter_page_queries` | 清理既有标注集 | 生成时已过滤，历史集也需可清理 |
  | `backend/tests/test_structure_chunker.py` | 新增文件（29 用例） | 目录/编号/版式/降级/段落合并/不变式/页数过滤 | 含 3 条踩坑回归测试 |
  | `backend/tests/test_cleaner.py` | 新增用例 | 逐页输出对齐 | 保住页码信息 |

- **验证与数据**（真实文档，4 篇）：
  | 文档 | 页数 | 结构策略 | 标题数 | chunk 数 | token P50/P95/MAX | 跨节违规 | 带章节路径 |
  |---|---|---|---|---|---|---|---|
  | LIMS 实验室资质手册 | 19 | toc (0.9) | 24 | 23 | 163/378/388 | **0** | 100% |
  | LIMS 系统操作手册 | 15 | numbering (0.6) | 18 | 14 | 99/363/363 | **0** | 100% |
  | 吉利供应商行为准则 | 16 | numbering (0.6) | 13 | 29 | 296/395/395 | **0** | 100% |
  | NIO 2025 ESG 报告 | 175 | toc (0.9) | 221 | 544 | 296/393/**400** | **0** | 100% |
  - 三级路径实例：`1. 供应商申请 > 1.2 实验室地址创建 > 1.2.2 点击图 2 中的【创建】按钮`
  - **修复前后对比**：LIMS 资质标题 36→24；吉利准则 21→13；NIO 标题 **470→221**、chunk 675→544、最大 token **1002→400**
  - 测试：`230 → 259 passed`；涉及文件 `ruff` 全过
- **踩坑与改进**：
  1. **目录页被当成正文**：目录行的标题把正文标题"挤掉"，6 个标题只切出 2 个 section。根因：目录页参与标题检测 + 相邻标题互相吞掉正文区间。修法：目录页只用于建词典，不参与检测；空章节丢弃。
  2. **目录页判定不能全页搜索**：NIO 每页页脚含"目录"二字，全页搜索会把第 3–12 页都判成目录页，把正文短行收进标题词典。修法：只看**页首 3 行**或"点线条目 ≥3"。
  3. **自己在结构层做页脚过滤，把中文正文整段吃掉了**：那个启发式是"长行 + 空格少 → 页脚"，而中文本来就不用空格——实测 65 字的正文行完全命中，导致 6 个标题只剩 2 个 section 有内容。修法：**删掉重复职责**，页脚只由 cleaner 按跨页频率处理（实测某手册移除 21.2%）。教训：同一个问题在两处解决，只会互相伤害。
  4. **版式信号误报**：把页面中部的人名（`沈峰 曲玉`）、图表标题（`图 1`）、页脚残留都当成了标题。修法：版式信号要求"**页面第一行**"——实测 NIO 的正文标题全是页面首行，而误报都在中段。数据：NIO 标题 470→221。
  5. **无标点长块产出 1002 token 的 chunk**（上限 400）：只按句末标点切分不够。修法：加字符硬切分，保住 `token ≤ max_tokens` 不变式。
- **⭐ 面试可用点**：
  - "我想用字号识别标题，先做了验证——结果 pypdf 给的 `font_size` 恒等于 1.0，完全不可用；有效的 `tm` 缩放只有 8 和 9 两档；字体字重虽然能区分 Medium/Light，但 Medium 也用在表格行标签上。**所以我放弃了单一信号，改成目录锚定 + 编号正则 + 版式三信号融合**，并且给识别结果输出置信度，识别不出来就降级。"
  - "我在结构解析层又写了一遍页脚过滤，结果把中文正文整段吃掉了——因为我的规则是'长行且空格少'，而中文本来就不用空格。后来我把它删了：页脚是清洗层的职责，按跨页频率识别才可靠。**同一个问题在两处解决，只会互相伤害**，这是我这次最实在的一条教训。"
  - "切块我保证了一条可测的不变式：**任何 chunk 不跨越两个章节**。四份真实文档跑下来跨节违规都是 0，100% 的 chunk 带三级章节路径，token P95 控制在 393 以内。这样检索命中后模型能知道这段属于'1.2 实验室地址创建'，也为后面 small-to-big 检索打了底。"
- **待办 / 残留风险**（本次故意没改的）：
  1. **NIO 的 221 个标题里仍有噪声**（约 182 个来自编号正则）：设计稿型文档的列表编号（"1.4 重要性议题分析"）会被当成章节标题，且与目录标题的层级关系会错乱（出现 `循环经济 > 1.4 重要性议题分析` 这种父子不匹配）。需要的是**层级一致性校验**（子编号必须落在父编号命名空间内）。
  2. **中英对照文档（吉利准则）层级错乱**：中文与英文各自编号，被当成同一套层级（`6. Working Hours > ⚫ Health and Safety`）。应按语言分轨处理。
  3. **表格仍未解析**（已定 pdfplumber 方案，未实施）；表格区域目前被当普通段落切。
  4. **结构切块尚未接入检索评测**：`run_eval` 仍走 `Retriever + split_text`，因此**还没有"结构感知 vs 定长"的 Recall 对照曲线**——这是下一步最有价值的一步。
  5. bge-m3 / Qdrant 未接入；`estimate_tokens` 仍是启发式而非真实 tokenizer。
  6. 仓库仍有并行工作产物 `retrieval_cases_1.py` 与大量会话前未提交改动，本次均未纳入提交。

- **相关文件**：`backend/app/rag/{structure,chunker,cleaner,loader}.py`、`backend/app/evaluator/{corpus_loader,retrieval_cases,evalset,evalset_gen}.py`、`backend/tests/test_structure_chunker.py`

### [评测体系] 从"只有 6 条 mock 用例"到可复现的检索评测链路

> 本次只改评测模块的**检索侧**。RAG 实现本身（真实 embedding / 向量库 / 重排序）与
> agent 侧指标（`metrics.py` / `runner.py` / `report.py`）**本次一律不碰**。

- **变更类型**：评测建设（新增能力）
- **背景与问题**：原有 [cases.py](backend/app/evaluator/cases.py) 只有 6 条端到端用例且依赖 mock 模型，[metrics.py](backend/app/evaluator/metrics.py) 只有成功率/均值延迟/token/成本四个粗指标，`report.py` 只输出 JSON。**结论：这套评测只能证明"代码没崩"，产不出任何可用于对比的数字。** 而"改进前后差多少"恰恰是面试深挖时最需要的证据。
- **候选方案与取舍**：
  - **① 先做哪一侧**：端到端 Agent 评测（需要真实模型、有随机性、要花钱）vs **检索评测**（只需 embedding + 向量库，成本为零、可反复跑、数字稳定）。选检索侧先做——它是 RAG 主题的**主要数字来源**，且能立刻产出"优化前 → 优化后"曲线。端到端侧登记为待办。
  - **② 相关性怎么标注**：按 chunk id 标注（实现简单）vs **按原文片段 quote 标注**。选 quote：chunk id 依赖 `chunk_size/overlap`，主题 1 一旦改分块策略，按 chunk id 标注的数据集**整体失效**；按 quote 标注则与分块策略解耦，检索结果只要"覆盖"该 quote 即算命中。复评条件：语料规模上万、需要精确到 span 边界时再引入字符级 offset 标注。
  - **③ 指标口径**：全部按 chunk 计（标准 IR）vs **Recall 按 quote 计、排序指标按 chunk 计**。选后者：Recall 的分母若按 chunk 计会随分块策略漂移（切得越碎相关 chunk 越多，同一检索质量算出来的 Recall 越难看），无法跨策略对比；MRR/nDCG 关心排序质量，必须按 chunk 计。**这个不对称是刻意的**，已在 `retrieval_metrics.py` 里写明。
  - ④ **nDCG 的 IDCG 取法**：真实相关 chunk 数未知且依赖分块策略，取 `min(标注 quote 数, k)` 作为相关条目数上界，保证跨分块策略口径一致。
  - ⑤ **语料规模**：见"踩坑与改进"——第一版语料太小导致指标失真，已修正。
- **实现要点**：
  1. 数据集与运行解耦：`retrieval_cases.py` 只放语料 + 标注 + `validate_dataset()`，不含检索逻辑。
  2. **数据集自洽校验前置**：标注 quote 在语料中找不到、用例缺标注、id 重复 → 运行前直接抛错，绝不产出"看起来正常但无意义"的数字。
  3. 一次检索、多 k 口径：按 k=1/3/5 分别计分，避免重复检索。
  4. **随机基线下沉到报告**：每个 k 都给出随机抽取的期望 Recall，用来判断指标是否被过小的语料稀释；超过阈值自动告警。
  5. 报告落盘到 `docs/evals/`（带时间戳），天然留历史，可做版本间对比。
  6. 逐查询明细保留 top-1 与未覆盖标注，失败明细即 badcase 台账的原始素材。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/app/evaluator/retrieval_cases.py` | 新增文件（整模块） | 16 篇汽车供应链合成语料 + 34 条标注查询 + `validate_dataset()` | 评测需要与分块解耦的相关性真值 |
  | `backend/app/evaluator/retrieval_metrics.py` | 新增文件（整模块） | `score_query` / `compute_retrieval_metrics` / `ndcg_at_k` / `random_recall_baseline` | 口径必须显式定义、可单测，否则数字无法辩护 |
  | `backend/app/evaluator/retrieval_runner.py` | 新增文件（整模块） | 语料入库 → 多 k 计分 → 指标聚合 → Markdown 报告（k 扫描 + 区分度告警） | 把"跑评测"变成一条命令 |
  | `backend/scripts/run_eval.py` | 新增文件（整模块） | CLI 入口 + 占位 `HashingEmbedder` + 报告落盘 | 一键复现；报告进 git 才可追溯 |
  | `backend/tests/test_retrieval_metrics.py` | 新增文件（12 个用例） | 用**手算值**断言 Recall/MRR/nDCG/随机基线/数据集校验 | 指标算错会污染所有结论 |
  | `backend/tests/test_retrieval_eval.py` | 新增文件（8 个用例） | 桩检索器锁口径 + 真实检索器冒烟 + k 扫描 + 告警断言 | 口径回归防护 |
  | `docs/evals/retrieval-*.md` | 新增产物 ×2 | run#1（8 块语料）与 run#2（16 块语料）的跑分报告 | 保留"发现问题 → 修正"的完整证据链 |
  | `backend/app/evaluator/{cases,metrics,runner,report}.py` | — | **刻意未改动** | agent 侧评测属另一套口径（5b），改动会波及既有断言 |

- **验证与数据**：
  - 测试：`175 passed`（基线 150 → 本次 +25），`ruff check` 全过
  - 数据集自洽：`validate_dataset()` 返回空，34 条标注全部能精确命中语料
  - **run#1**（8 篇 / 8 块，20 用例）：Recall@5 `0.9250`、MRR `0.7458`、nDCG@5 `0.7687`、HitRate@5 `0.9500`
  - **run#2**（16 篇 / 16 块，34 用例）：Recall@1 `0.5882`、Recall@3 `0.8235`、Recall@5 `0.9265`、MRR `0.7289`、nDCG@5 `0.7546`、HitRate@5 `0.9412`
  - 随机基线：@1 `0.0625`、@3 `0.1875`、@5 `0.3125` → Recall@1 相对随机基线高 **9.4 倍**，是本次最有区分度的口径
  - badcase 3 条：sc-11（PPV 构成）、sc-19（跨文档 PPV/OTD）、sc-30（原产地证）
- **踩坑与改进**：
  - **现象**：run#1 的 Recall@5 高达 0.9250，看起来"检索效果很好"。
  - **根因**：语料只有 8 块而 k=5 —— 随机抽取的期望覆盖率就是 5/8 = **62.5%**。指标被"语料太小"稀释，几乎没有区分度；真正有区分度的是 MRR（0.7458）。
  - **修法（三处）**：① 语料从 8 篇扩到 16 篇、用例从 20 条扩到 34 条；② 报告新增 **k 扫描**（k=1/3/5），用 k=1 这种高区分度口径交叉验证；③ 报告新增**随机基线列 + 区分度告警**（基线 ≥0.3 时显式警告）。
  - **回归测试**：`test_report_warns_when_corpus_too_small_for_discrimination`、`test_random_baseline_matches_k_over_n_for_single_relevant`、`test_eval_produces_multi_k_sweep`。
  - **残留**：16 块语料对 k=5 仍然偏小（告警仍在），主题 1 应把语料扩到 ≥50 块。
  - 另一个可复现的失败模式：占位 embedding 是**字符频率哈希、无语义**，导致多条查询 top-1 完全跑偏（如"原产地证什么时候申请"召回到成本文档）。这正是主题 1 要解决的问题，也是本次基线的价值所在。
- **⭐ 面试可用点**：
  - "我搭评测时先跑了一版，Recall@5 有 0.925，看着挺好。但我算了一下随机基线——语料只有 8 块、k=5，**随便抽都有 62.5%**，这个数字说明不了任何事。于是我扩了语料、加了 k 扫描和随机基线列，让报告自己暴露区分度不足。**这件事让我意识到：没有基线的指标等于没有指标。**"
  - "我把相关性标注在**原文片段**上而不是 chunk id 上。因为 chunk id 依赖分块参数，我一改分块策略整个数据集就失效了；标片段则与分块解耦——检索结果只要覆盖那段话就算命中。代价是没有字符级精度，但对'分块策略对比'这个目标够用了。"
  - "我的 Recall 按标注片段计、MRR/nDCG 按 chunk 计，这不是笔误：Recall 的分母如果按 chunk 算，切得越碎分母越大，同一套检索质量会算出不同的 Recall，就没法跨分块策略比了。"
- **待办 / 残留风险**（本次故意没改的）：
  1. **端到端 Agent 评测套件（5b）**未做：需要真实模型，须配套固定 seed/`temperature=0`、每条用例重复 3 次取均值、成本上限熔断。
  2. 语料 16 块偏小，k=5 触发区分度告警；主题 1 扩到 ≥50 块并把默认 chunking 改为结构感知。
  3. `scripts/run_eval.py` 的 embedder 是**占位基线**，报告已标注，但不可当作最终效果。
  4. 脚本中文输出在 GBK 控制台会乱码（报告文件本身为 UTF-8，正常）。
  5. 仓库存在**大量与本主题无关的既有未提交改动**（README/docker-compose/前端/多个未追踪文件），本次刻意未一并提交。
- **相关文件**：`backend/app/evaluator/retrieval_{cases,metrics,runner}.py`、`backend/scripts/run_eval.py`、`backend/tests/test_retrieval_{metrics,eval}.py`、`docs/evals/`

### [真实语料接入] 从合成语料到真实企业 PDF：解析、清洗、自动标注与首次真实评测

> 本次只做"真实语料接入 + 评测"这一条链路。RAG 检索质量本身（真实 embedding / 向量库 /
> 重排序）仍属主题 1，本次一律不碰。

- **变更类型**：新增能力（真实语料链路）
- **背景与问题**：合成语料只有 16 块，指标区分度受限（见上一条记录的"区分度告警"）。真实企业文档才是目标场景，但**格式与质量完全未知**：可能是扫描件、可能是"有字体表但正文全是截图"、可能是中英对照。在未知前提下直接写解析代码，很可能整批作废。
- **候选方案与取舍**：
  - **① 先 spike 再写代码**：用 pypdf 抽 3 页人工核对 vs 直接写解析层。选 spike——**它推翻了我的先验判断**（详见"踩坑"）。
  - **② PDF 库**：`pypdf`（MIT、纯 Python）vs `PyMuPDF`（更快更好，但 **AGPL-3.0**）。选 pypdf：实测中文零乱码，够用；简历项目不应引入 AGPL 依赖。
  - **③ 扫描件**：走 OCR（tesseract/paddleocr，重依赖）vs 排除。选排除，并**用文字覆盖率把排除理由量化**而不是"感觉不行"。
  - **④ 标注方式**：人工全写 vs 启发式模板出题 vs LLM 出题 + 自动校验。选 LLM 出题。**明确否决启发式模板**：模板必然照抄原文措辞，会被泄漏过滤器全数剔除，等于白做。
  - **⑤ 清洗策略**：固定黑名单 vs 按跨页频率动态识别。选频率——黑名单会随文档集变化失效；"同一行在多数页面重复"才是页眉/页脚/水印的通用特征。
  - **⑥ 标注存储**：写进 `.py` vs 外置 JSONL。选 JSONL：可独立评审、能带溯源字段、且合规上可放进被 git 忽略的 `data/`。
- **实现要点**：
  1. **先 spike 再写代码**：抽 6 篇 90 页，量出字符数/中文占比/空页/跨页重复行，用数据决定哪些文档可用。
  2. `loader.load_pdf_pages` **按页返回并保留页码**（引用溯源的前提）；单页抽取失败降级为空文本，不整篇报废。
  3. `cleaner` **分级清洗 + 非对称移除预算**：第 1 级只删"逐字相同"的重复行（预算 80%），第 2 级才做数字归一化（预算 30%）；超预算就回退一级，绝不静默毁语料。
  4. 语料准入用**可度量的文字覆盖率**（文字页占比 ≥60% 且页均 ≥200 字），每个文档的纳入/排除理由都进报告。
  5. 标注生成三道自动校验：**原文可定位**（quote 必须在片段中原样找到）、**泄漏过滤**（问题与片段最长公共子串 < 8 字）、**去重**；并强制记录 `generated_by` / `leak_chars` / `reviewed`。
  6. 报告新增**语料构成**（含被排除文档与原因）与**标注来源**（含"未审核"可信度提示）两段。
- **改动清单**：

  | 文件 | 位置 | 改了什么 | 为什么 |
  |---|---|---|---|
  | `backend/pyproject.toml` | `[project].dependencies` | 加 `pypdf>=6.0` | PDF 解析依赖（选 MIT 而非 AGPL） |
  | `backend/app/rag/loader.py` | 整模块重写 | 新增 `PdfPage` / `load_pdf_pages`（按页、保留页码、单页失败降级）；`load_text` 保留 | 原实现只有 `read_text`，PDF 根本读不了 |
  | `backend/app/rag/cleaner.py` | 新增文件 | 跨页频率噪声识别 + 分级清洗 + 非对称预算 + `degraded` 标记 | 实测某手册水印出现在 73% 的页面，不剥离会污染每个 chunk |
  | `backend/app/evaluator/corpus_loader.py` | 新增文件 | 目录→抽取→清洗→覆盖率筛选→`CorpusDoc`，产出 `DocReport` | 把"脏"隔离在一层；筛选理由可追溯 |
  | `backend/app/evaluator/retrieval_cases.py` | `CorpusDoc` | 加 `source` / `page_count` 两个可选字段 | 真实语料需要知道内容来自哪个文件、几页 |
  | `backend/app/evaluator/evalset.py` | 新增文件 | `EvalItem` + JSONL 读写 + `provenance_summary` | 标注要外置、要带来源，否则数字无法辩护 |
  | `backend/app/evaluator/evalset_gen.py` | 新增文件 | 片段切分 + 最长公共子串泄漏检测 + LLM 并发出题 + 三校验 | 自动标注必须自带质检，否则是噪声源 |
  | `backend/app/evaluator/retrieval_runner.py` | `run_retrieval_eval` 加 `extra_config`；新增 `_corpus_section` / `_provenance_section` | 报告渲染语料构成与标注来源 | 不交代"用了什么语料、标注谁标的"，分数不可信 |
  | `backend/scripts/build_evalset.py` | 新增文件 | 生成脚本（语料报告 + 出题统计 + JSONL 落盘） | 一条命令复现标注集 |
  | `backend/scripts/run_eval.py` | 加 `--corpus real/--docs-dir/--evalset` | 支持真实语料套件，报告按套件命名 | 合成与真实两套并存，互不干扰 |
  | `backend/tests/test_pdf_loader.py` | 新增（7 用例）+ `tests/fixtures/mini_manual.pdf` | 按页抽取、页码保留、单页失败降级、缺失文件 | 解析层是所有下游结论的地基 |
  | `backend/tests/test_cleaner.py` | 新增（13 用例） | 噪声识别、预算回退、过短文档不误判 | 含"洗成空字符串"的回归防护 |
  | `backend/tests/test_corpus_loader.py` | 新增（11 用例） | 准入/排除分支、降级上报、doc_id 稳定 | 筛选逻辑必须有确定性测试 |
  | `backend/tests/test_evalset.py` | 新增（16 用例） | JSONL 往返、泄漏/去重/坏 JSON 拒绝、并发出题 | 用**桩客户端**，不触网 |
  | `docs/evals/retrieval-real-*.md` | 新增产物 | 真实语料评测报告 | 数字与语料构成可追溯 |

- **验证与数据**：
  - 测试：`175 → 230 passed`；本次涉及文件 `ruff` 全过
  - **spike 结论（推翻了先验判断）**：中文抽取**零乱码**（我原以为 ToUnicode 覆盖低会导致乱码，实测未发生）；但"有字体表 ≠ 有可用文字"——某指南 36 页仅 1643 字、19 页空白
  - 语料筛选：6 篇中纳入 4 篇（35454 字），排除 2 篇（1 篇文字页占比 47%、1 篇无文字层）
  - 清洗：`LIMS系统使用操作手册`移除 **21.2%**（正是 73% 页面重复的页眉），**未触发降级**；其余文档移除 0~1.9%，无过度清洗
  - 标注生成：32 个片段 → 采纳 **26** 条；丢弃 **6** 条全部因"照抄原文"（泄漏过滤器实际拦下 **18.8%**）
  - **真实语料基线（占位 embedding）**：Recall@1 `0.2308`、Recall@3 `0.3462`、**Recall@5 `0.3846`**、MRR `0.2853`、nDCG@5 `0.3101`；随机基线 @1 `0.0125` / @3 `0.0375` / @5 `0.0625`
  - 与合成语料对比：合成 Recall@5 `0.9265`（随机基线 0.3125，虚高）；真实 Recall@5 `0.3846`（随机基线 0.0625，**有区分度**）
  - 分类指标暴露问题域：`系统操作 0.6667` vs `供应商管理 0.1429`（最差，原因见"踩坑"）
- **踩坑与改进**：
  1. **清洗器把整篇文档删成了空字符串**，而且是静默的。现象：测试断言正文存在，实际 `text == ''`，移除占比 97%~100%。根因：把数字统一归一化后，"第 1 节…"与"第 2 节…"变成同一模式，整篇被判为噪声。修法：**分级清洗 + 移除预算**，并加 `degraded` 标记让降级可见。回归：`test_clean_gives_up_when_identical_lines_dominate`。
  2. **两级套用同一个 30% 预算**，导致正文较短、页脚占比偏高的文档直接放弃清洗。根因：安全层（只删逐字相同的行）几乎不可能误删正文，不需要那么紧的闸门。修法：**非对称预算**（安全层 80%、激进层 30%）。
  3. **`split_passages` 尾部合并突破 `max_chars`**（112+32=145 > 120）。修法：合并前检查长度，并给超长无标点文本加硬切分，保住 `len(p) ≤ max_chars` 的不变式。
  4. **抽检 26 条标注，发现三类缺陷（已量化，尚未修）**：
     - **目录页被当成正文**：3 条问题在问"某节在目录里对应第几页"，标注是带点线的目录行 → 对 RAG 评测无价值。修法：片段级过滤 TOC（点线/省略号占比高、行尾是页码）。
     - **中英对照文档导致"中文问题配英文答案"**：5 条问题的 quote 是英文原句（如"供应商在童工问题上需要尊重和支持什么？"↔ `Suppliers shall respect and support children's rights`）。修法：校验问题语言与 quote 语言一致，或在入库时按语言切分。
     - **泄漏过滤器存在跨语言盲区**：上述 5 条的 `leak_chars` 全是 **0**（中英无共享字符，天然通过泄漏检查）。这说明"最长公共子串"只对同语言有效。修法：语言不匹配时改用语义/翻译后比对，或直接按语言配对拒绝。
     - 这条线索在报告里得到了量化印证：`供应商管理`（即那份中英对照准则）Recall@5 仅 **0.1429**，为全组最低。
  5. **仓库中出现非本会话创建的重复文件** `backend/app/evaluator/retrieval_cases_1.py`（24 篇语料/76 条用例，按 5 个难度层级设计）。判断为并行工作产物，**本次刻意未修改、未提交**，仅记录在此，待人工确认后合并或更名。
- **⭐ 面试可用点**：
  - "我先花十分钟做 spike，用真实文档验证抽取质量，而不是直接写解析代码。结果它推翻了我的判断：我原以为中文 PDF 的 `/ToUnicode` 覆盖低会导致乱码，实测零乱码；反倒发现'有字体表'不等于'有文字'——有份 36 页的指南只有 1643 字，因为正文其实是界面截图。**于是我把'能否入语料'做成了可度量的文字覆盖率门槛，而不是靠文件格式猜。**"
  - "我的清洗器一开始把整篇文档删成了空字符串，而且是静默的：因为我把数字统一归一化后，'第 1 节'和'第 2 节'变成了同一个模式。修法是**分级清洗加移除预算**——安全的规则放宽预算、激进的规则收紧预算，超预算就回退一级。这件事让我形成一个原则：**清洗宁可不做，也不能把语料洗没。**"
  - "标注我让模型自动出题，但配了三道自动校验：引用必须能在原文定位、问题与原文的最长公共子串不能超过 8 字、问题不能重复。实测 32 条里拦掉了 6 条照抄原文的。**然后我人工抽检了 26 条，又发现三类自动校验抓不到的问题**：目录页被当成正文、中英对照文档出现'中文问题配英文答案'、以及泄漏校验对跨语言配对完全失效——因为中英文没有共享字符，最长公共子串恒为 0。这三条我都在报告里如实标注了，并说明分数偏乐观、只适合做版本对比。"
- **待办 / 残留风险**（本次故意没改的）：
  1. 上述三类标注缺陷的过滤规则（TOC 过滤、语言一致校验）尚未实现 → 下一轮优先。
  2. 真实语料的 embedding 仍是**字符哈希占位实现**，`Recall@5 0.3846` 只作基线；主题 1 用真实 embedding + 重排序后应显著提升。
  3. 语料规模 4 篇/80 块，仍偏小；源文档目录被 git 忽略，他人无法直接复现（标注含原文片段，合规上也不宜提交）。
  4. 端到端 Agent 评测套件（5b）仍未做。
  5. 仓库存在并行工作产物 `retrieval_cases_1.py` 与大量会话前的未提交改动，本次均未纳入提交。

- **相关文件**：`backend/app/rag/{loader,cleaner}.py`、`backend/app/evaluator/{corpus_loader,evalset,evalset_gen}.py`、`backend/scripts/{build_evalset,run_eval}.py`、`backend/tests/test_{pdf_loader,cleaner,corpus_loader,evalset}.py`、`backend/tests/fixtures/mini_manual.pdf`、`docs/evals/retrieval-real-*.md`

