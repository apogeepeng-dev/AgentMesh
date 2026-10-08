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
| 1 | RAG 知识增强链路（骨架 → 可用） | 未开始 | — | 第 5 条 |
| 2 | 上下文窗口与 Token 预算管理 | 未开始 | — | 第 3 条 |
| 3 | 生产级 HITL（挂起-恢复-单次授权-审计） | 未开始 | — | 第 3/8 条 |
| 4 | 多智能体编排接入产品主链路 | 未开始 | — | 第 4 条 |
| 5 | 评测体系（横向支撑） | 🟡 检索侧已完成（指标/数据集/运行器/报告/CLI）；端到端 Agent 套件待做 | Recall@1 0.588（随机基线 0.063）、MRR 0.729 | 通用（L3 证据来源） |
| 6 | 流式体验与可观测性升级 | 未开始 | — | 第 3 条 |
| 7 | 供应链垂直场景（集大成） | 未开始 | — | 第 6/8 条 |

## 面试素材索引

| 主题 | 一句话卖点 | 关键数字 | 日期 |
|---|---|---|---|
| 纯文本模型多模态兼容 | 发现纯文本模型收到 `image_url` 会 400，用 `max_images_count=0` 隔离截图 | 未测 | （回溯补录） |
| ReAct 文本协议的历史消息陷阱 | ReAct 助手消息缺 `tool_calls` 字段会导致 OpenAI 兼容接口 400，改用 THINKING 事件承载动作状态 | 未测 | （回溯补录） |
| 图像意图兜底 | 纯文本模型对 JSON 动作协议遵循率不稳定，加兜底强制生成保证"必然出图" | 未测 | （回溯补录） |
| 事件流单一事实源 | 前端渲染/记忆重建/持久化/成本统计全部从同一事件流派生，无旁路状态 | 17 种事件 | （回溯补录） |
| 检索评测体系 | 自建评测时发现 Recall@5 虚高（随机基线 62.5%），扩语料 + 加随机基线列与 k 扫描修正 | Recall@1 0.588 vs 随机 0.063 | 2026-10-08 |
| 标注与分块解耦 | 相关性按原文片段标注而非 chunk id，使分块策略可变而数据集不失效 | — | 2026-10-08 |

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

## 2026-10-08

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

