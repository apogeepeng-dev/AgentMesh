# MCP-Atlas 工具调用评测设计

- 日期：2026-11-16
- 状态：待确认
- 目标读者：实现这个评测的人（不需要再回来问设计者）

## 1. 要做什么，为什么

用 ScaleAI/MCP-Atlas 的 500 条公开任务，评测 AgentMesh 的 **MCP 工具调用能力**。
现有 `AgentBench` 测的是内置工具（`current_time`、`knowledge_search` 等），
没有覆盖“真实 MCP server + 每题工具子集 + 多步工具链”的场景。MCP-Atlas 补的正是这一段：

- 每题只暴露 `ENABLED_TOOLS` 里的 7–37 个工具，工具不是全量塞给模型；
- 工具来自 36 个真实 MCP server，返回真实数据，不是 mock；
- 判分用 `GTFA_CLAIMS`（原子事实声明）+ LLM judge，允许多条合法轨迹；
- `TRAJECTORY` 提供 Oracle 工具序列与参数，可用于诊断“选错工具/编造参数”。

**为什么用官方 Docker 沙箱而不是把 parquet 变成 mcp.json**：
parquet 只有工具**名字**，没有 server 实现，也没有 495/500 条任务的工具 schema。
官方沙箱 `ghcr.io/scaleapi/mcp-atlas:1.2.7` 提供 `/enabled-servers`、`/list-tools`、
`/call-tool` 三个 HTTP 端点，工具 schema 由 `/list-tools` 实时返回。
mcp.json 是“怎么连 server”的配置，不是“考什么题”的数据；本题不需要把 36 个 server
逐个用 stdio 起起来。

## 2. 目标 / 非目标 / 反目标

### 目标

1. 一条命令跑完一个可配置子集，输出 `results.jsonl`、`metrics.json`、`report.md`、`charts/*.png`。
2. 端到端指标严格按官方口径：per-claim 0/0.5/1，`coverage_score`，`pass_rate = coverage ≥ 0.75`。
3. 额外产出工具调用诊断：工具选对率、参数幻觉率、越界调用率。
4. 所有参数在 `--help` 与本文档里写清楚；默认值可直接跑免 key 子集。
5. 评测过程可复现、可中断续跑、可单独重跑某条任务。

### 非目标

- 不追官方排行榜等价性：只有 20 个免 key server，约 18% 任务可跑；要全量需配 11 个 key-gated server 和 5 个数据上传。
- 不训练/微调模型，不改 AgentMesh 的产品行为。
- 不做多模型横评（同一入口可换 `--model`，但不内建批量扫模型）。

### 反目标（出现即视为这次评测失败）

- 把 `TRAJECTORY` 或 `GTFA_CLAIMS` 放进 Agent 上下文（答案泄漏）。
- 把 220 个工具全暴露给模型，而不是每题只给 `ENABLED_TOOLS`（工具选对率失真）。
- 把“缺 API key 的 server”算成失败（应记 `skipped`，单独记账）。
- 用“所有 claim 全命中”当成功率（会系统性低估，官方是 0.75 阈值）。
- 用字符串包含判 claim（自然语言 claim 不能靠关键词匹配）。

## 3. 数据清洗结论（已完成）

脚本：`backend/scripts/prepare_mcp_atlas.py`
输出：`backend/data/mcp_atlas/taskset.jsonl`（500 条，2.4 MB）
报告：`docs/evals/mcp-atlas-cleaning.md`

| 项目 | 结果 |
|---|---|
| 输入 / 输出 | 500 → 500（0 条整行删除） |
| `GTFA_CLAIMS` 修复 | 1 条（字符串字面量里有裸换行，已转义后解析） |
| `ENABLED_TOOLS` 归一化 | 5 条（从 `{name, requiredParams, optionalParams}` 归一为名字 + 参数提示） |
| Oracle 越界调用 | 4 次（保留题目，从 Oracle 工具序列剔除，记录在 `oracle.anomalies`） |
| 重复 TASK / 空 prompt / 空 claims / 空轨迹 | 0 |
| 工具/server | 220 个工具、40 个前缀（官方口径 36 个 server，差异来自命名） |

沙箱预检（`backend/scripts/check_mcp_atlas_sandbox.py`，2026-11-16）：

| 项目 | 结果 |
|---|---|
| 在线 server | 20 / 20（默认免 key 集） |
| `/list-tools` | 138 个工具（缺的主要是 key-gated server） |
| 官方口径可运行 | **89 / 500**（Oracle 轨迹需要的 server 全在线） |
| 严格口径可运行 | 30 / 500（题目 `ENABLED_TOOLS` 全部存在） |
| 可运行但缺非 Oracle 工具 | 59 条（会记录 `missing_enabled_tools`，不跳过） |

**清洗纪律**：可确定性修复的不删；不可运行（缺 key）的不删，运行时记 `skipped`。
**可运行口径**：以 Oracle 轨迹实际用到的 server 为准（与官方 `filter_enabled_servers` 一致）；
题目允许但 Oracle 没用到的工具缺失不阻塞任务，但必须记录，不能静默。

## 4. 评测架构

```
MCP-Atlas.parquet
   │  prepare_mcp_atlas.py（已跑）
   ▼
taskset.jsonl ──────────────┐
                             │  每条 task：
                             │  prompt / enabled_tools / claims / oracle
                             ▼
                    ┌──────────────────────┐
                    │ MCPAtlasSandboxClient│  GET  /enabled-servers
                    │  （HTTP，仅评测用）   │  POST /list-tools
                    └──────────┬───────────┘  POST /call-tool
                               │
                    按 enabled_tools 构造 Tool
                               │
                    ┌──────────▼───────────┐
                    │ AgentService（单 Agent）│  enable_builtin_tools=False
                    │ 每 task/trial 新建     │  workflow=off
                    └──────────┬───────────┘
                               │ 事件流：final_answer / tool_call(arguments) / tool_result
                               ▼
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
        ClaimsJudge      ToolMetrics      资源指标
        (LLM, 0/0.5/1)   (选对率/参数)     (tokens/latency)
              └────────────────┼────────────────┘
                               ▼
                results.jsonl / metrics.json / report.md / charts
```

### 4.1 工具暴露

- 每条 task 只构造 `ENABLED_TOOLS` 中**沙箱里确实存在**的 `Tool`，名字与数据集名一致；
  `/call-tool` 时再映射到沙箱名。
- 缺失的 `ENABLED_TOOLS`：
  - 如果 Oracle 轨迹**没用到**：不阻塞任务，结果里记录 `missing_enabled_tools`，
    报告单列 `partial_tools`；这是官方 `filter_enabled_servers` 的口径。
  - 如果 Oracle 轨迹**用到了**：任务记 `skipped`（`missing_oracle_tools`），
    因为工具选对率的分母不完整。
  - `--strict`：任何 enabled 工具缺失都直接失败。
- 不启用内置工具、Skill、长期记忆、子 Agent、动态编排；工作流固定 `off`。
- **关闭 AgentService 的图像意图分支**（`is_image_goal`）：38/500 条 prompt 会命中，
  否则会走 `IMAGE_AGENT_INSTRUCTIONS` + 空 ToolManager，测到的不是工具调用。
  评测侧 monkeypatch，不改产品行为；`--allow-image-routing` 可显式打开。
- 工具调用参数从运行时 `tool_call` 事件读取（事件里已有 `arguments`），不从日志反解析。
- 每个 task 新建 `AgentService`，避免状态串味；`trials > 1` 时每次新建。

### 4.2 沙箱客户端

- `GET /enabled-servers`：返回 `{"servers": {name: "OK"|...}}` 或 `{"enabled_servers": [...]}`。
  启动时缓存；用于 `filter_enabled_servers` 与 `skipped` 记账。
- `POST /list-tools`：无 body，返回 MCP 原始工具列表（`name`、`description`、`inputSchema`）。
  启动时缓存全量 schema；这是参数校验的唯一可信来源。
- `POST /call-tool`：`{"tool_name": ..., "tool_args": {...}}`，返回 JSON/文本。
- 传输层错误与业务错误分开：
  - 传输层（连接拒绝/超时/`Connection closed`/`server unavailable`）：
    返回 `server unavailable` 文本；结果记 `server_unavailable_count`、
    `infra_error=true`；主口径仍判分，另给 `coverage_score_clean` /
    `pass_rate_clean`（排除 infra_error）做对照，报告单列；
  - 业务错误（沙箱返回 HTTP 500 + `detail`，但不是传输层标记）：
    作为工具错误结果回喂模型，记 `tool_error`，进入失败归因。
    坏参数导致 500 是模型行为，不能当成“server 挂了”放过。
- 工具名映射：数据集名与沙箱名可能不一致（如 `MongoDB_*` / `brave_*`）。
  启动时做“数据集名 → sandbox 工具名”的解析；无法匹配的 Oracle 工具记 `skipped`，
  Oracle 没用到的 enabled 工具记 warning，不允许静默少工具。

### 4.3 判分

- **Claims Judge**（端到端）：
  - 对每条 claim 单独调用 judge，输出 `fulfilled` / `partially_fulfilled` / `not_fulfilled`；
  - 映射 1 / 0.5 / 0；`coverage_score = mean`；
  - `pass = coverage_score >= --pass-threshold`（默认 0.75）；
  - judge prompt 明确“claim 是权威，不要用外部知识反驳”；
  - 按 `(claim, answer)` 缓存，避免重跑重复花钱；记录 judge 的 token 与模型名；
  - judge 调用失败或输出不可解析：该 run 的 `claims=None`，记 `judge_error`，
    **不计入 coverage/pass 分母**（不能当 0 分，否则判分基础设施故障会伪装成模型失败）。
- **工具选对率**（诊断）：
  - `FirstToolAcc`：实际第一次工具 == Oracle 清洗后第一次工具；
  - `SequenceF1`：`2·LCS(actual, oracle)/(len(actual)+len(oracle))`，按 task 平均；
  - `EnabledViolationRate`：调用不在 `ENABLED_TOOLS` 里的次数 / 总调用次数；
  - 现有 `tool_precision/recall/F1` 保留为辅助（按去重集合）。
- **参数幻觉率**（诊断）：
  - 每次调用对照 `/list-tools` 的 `inputSchema` 校验：
    - `unknown_param`：参数名不在 schema；
    - `missing_required`：必填缺失；
    - `type_mismatch`：JSON 类型不符；
    - `enum_mismatch`：枚举/格式不符（能校验时）；
  - `ParamHallucinationRate = 有任一违规的调用数 / 总调用数`；
  - 另报 `ArgValueDivergence`：参数值与 Oracle 参数不一致的比例（仅诊断，**不叫幻觉**，
    因为合法值不止一个）。
- **资源指标**：prompt/completion tokens、cost、latency p50/p95、步数、工具调用次数。
- **可靠性（可选）**：`--trials >= 3` 时复用 `paper_metrics.py` 的 `pass@1` / `pass^k`。

### 4.4 报告

- `results.jsonl`：每 task/trial 一行，含 prompt、答案、工具调用（名字+参数+结果摘要）、
  claim 判定、指标、tokens、latency、错误/跳过原因。
- `metrics.json`：总览 + 按 server + 按工具数分档 + 失败归因。
- `report.md`：Markdown 表格，字段与 `metrics.json` 对齐。
- `charts/*.png`：
  - 总览三指标（coverage / pass / FirstToolAcc / ParamHallucinationRate）柱状图；
  - 按 server 的 pass_rate 横向柱状图；
  - 参数违规分类堆叠柱状图；
  - 失败归因饼图/柱状图。
- 复用 `backend/app/evaluator/chart.py` 的 CJK 字体解析与 `Agg` 后端；新增函数不重复造字体逻辑。

## 5. 命令行与参数

入口：`backend/scripts/run_mcp_atlas_eval.py`

```bash
# 1) 先跑 5 条 smoke（免 key server 自动过滤）
python -m scripts.run_mcp_atlas_eval \
  --limit 5 --mode sandbox \
  --model deepseek-chat \
  --judge-model deepseek-chat \
  --out docs/evals/mcp-atlas-smoke

# 2) 免 key 子集（约 90 条）
python -m scripts.run_mcp_atlas_eval \
  --mode sandbox --only-runnable \
  --model deepseek-chat \
  --judge-model deepseek-chat \
  --trials 1 --concurrency 2 \
  --out docs/evals/mcp-atlas-keyless

# 3) 指定任务/服务器
python -m scripts.run_mcp_atlas_eval \
  --mode sandbox --servers github,wikipedia,filesystem \
  --task-ids 689f4d693e212e8ef3390731,689f4d693e212e8ef3390732 \
  --out docs/evals/mcp-atlas-subset
```

| 参数 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `--dataset` | 否 | 仓库根 `MCP-Atlas.parquet` | 原始 parquet |
| `--taskset` | 否 | `backend/data/mcp_atlas/taskset.jsonl` | 清洗后的任务集；不存在则提示先跑清洗脚本 |
| `--mode` | 否 | `sandbox` | `sandbox` 真实执行；`replay` 离线回放（仅用于基线自检） |
| `--sandbox-url` | 否 | `http://localhost:1984` | Docker 沙箱地址 |
| `--model` | 是 | - | 被测模型 id（OpenAI 兼容） |
| `--base-url` | 否 | 供应商默认 | 被测模型 base URL |
| `--api-key-env` | 否 | `DEEPSEEK_API_KEY` | 从哪个环境变量读被测模型 key |
| `--judge-model` | 是 | - | 判分模型 id |
| `--judge-base-url` | 否 | 同被测模型 | 判分模型 base URL |
| `--judge-api-key-env` | 否 | 同被测模型 | 判分模型 key 的环境变量名 |
| `--limit` | 否 | 0（全量） | 最多跑多少条**可运行**任务；skipped 不占名额 |
| `--task-ids` | 否 | 空 | 逗号分隔，指定任务 |
| `--servers` | 否 | 空 | 逗号分隔，只跑 Oracle 轨迹用到的 server 全在其中的任务 |
| `--only-runnable` | 否 | `true` | 记 skipped；`--no-only-runnable` 则从输出中省略不可运行任务 |
| `--allow-image-routing` | 否 | `false` | 允许 AgentService 图像意图分支；默认关闭，只测 MCP 工具 |
| `--model-timeout` / `--judge-timeout` | 否 | 120 | 模型调用超时（秒） |
| `--trials` | 否 | 1 | 每条任务重复次数；≥3 才报 pass@k |
| `--temperature` | 否 | 0 | 被测模型温度 |
| `--max-tool-calls` | 否 | 100 | 单 task 工具调用上限（官方口径；事后记账） |
| `--max-steps` | 否 | 40 | assistant 轮数硬上限；0 = Agent 默认 1000（不建议） |
| `--task-timeout` | 否 | 600 | 单 task 墙钟超时（秒）；网络工具慢，300 不够 |
| `--tool-timeout` | 否 | 60 | 单次 `/call-tool` 超时（秒） |
| `--concurrency` | 否 | 2 | 并发 task 数 |
| `--pass-threshold` | 否 | 0.75 | 官方 pass 阈值 |
| `--judge-temperature` | 否 | 0 | judge 温度 |
| `--out` | 否 | `docs/evals/mcp-atlas-<stamp>` | 输出目录 |
| `--resume` | 否 | `false` | 跳过 `results.jsonl` 里已完成的 task/trial |
| `--no-charts` | 否 | `false` | 只出表格，不出图 |
| `--strict` | 否 | `false` | 工具名/schema 对不上时直接失败，不静默跳过 |

## 6. 一次评测要花多少 token

基于 Oracle 轨迹的字符数估算（schema 按每题 15 个工具 × 250 tokens，system prompt 按 1k tokens）：

| 指标 | 值 |
|---|---|
| 单 task 估算 prompt tokens | 中位数 **33.6k**，均值 **71.5k**，p95 **235k** |
| 单 task Oracle 工具调用 | 中位数 5，均值 4.84，p95 7 |
| 预估 >64k 的 task | 96 条（deepseek-chat 的 64k 上下文会触发裁剪） |
| 20 条 smoke | 中位数 0.67M / 均值 1.43M prompt tokens |
| 89 条免 key（官方口径） | 中位数 3.0M / 均值 6.4M prompt tokens |
| 500 条全量 | 中位数 16.8M / 均值 35.8M prompt tokens |

> 估算按 system prompt 1k tokens 计算；实际 AgentMesh 默认 instructions 约 100 tokens，
> 所以上表是**偏保守**的上界。真实值以 smoke 的 `results.jsonl` 为准。

**实测（2026-11-16，deepseek-chat）**：

| 运行 | steps | tool calls | prompt tokens | 延迟 | 结果 |
|---|---|---|---|---|---|
| storyteller 任务，不限制 | 48 | 51 | **436k** | 112s | 通过（coverage 1.0） |
| 同一任务，`--max-steps 15` | 15 | 18 | **77k** | 31s | 超步数、无答案 |
| 5 条混合任务，`--max-steps 30` | — | — | 平均 **133k** | p50 240s（3 条超时） | coverage 0.067（网络噪声） |
| **10 条本地工具任务，`--max-steps 40`** | 平均 10.1 | 平均 10.4 | 平均 **63k**（中位数约 48k） | p50 14s / p95 53s | **pass 1.0 / coverage 0.980** |

结论：**单条任务可能烧 20 万–40 万 prompt tokens**，远高于 Oracle 5 次调用的估算；
但本地工具任务的高效路径只有 1 万–9 万。10 条本地任务实测总成本约 **$0.094**
（DeepSeek，平均 $0.0094/条），按这个量级 89 条约 **$0.8–2**。
`--max-steps` 是成本闸门（默认 40；本地任务实测 30 步左右能过，但 30 会误杀一部分
32–40 步的合法长路径）。首轮建议只跑 10–20 条本地工具任务
（`--servers filesystem,git,cli-mcp-server,memory,desktop-commander,mcp-code-executor,calculator`），
不要直接跑 89 条；网络工具（ddg-search 反爬、pubmed 慢、wikipedia 偶发传输错误）
会显著推高延迟和噪声。

按 DeepSeek 量级（约 $0.27/M input）估算：90 条约 **$1–2**，500 条约 **$5–10**；
换 frontier 模型（约 $3/M input）则约为 **$10–20 / $50–110**。output tokens 相对很小。
`--trials 3` 直接 ×3。judge 约每 task 4 条 claim × ~1k tokens，90 条约 0.4M，可忽略。

**先跑 5 条 smoke，再用 `results.jsonl` 里的真实 token 数外推**，不要用上表拍脑袋。
长尾 task（最大单条 Oracle 工具输出 4.1M 字符）会触发上下文裁剪；评测时必须记录
`context_truncated` 事件，并在报告里单列“被裁剪的 task”，否则成功率会被静默改变。

## 7. 验证计划（实现顺序）

1. **沙箱 preflight**：`/enabled-servers` 有 20 个 OK；`/list-tools` 返回 220 个工具；
   数据集工具名与 sandbox 名对齐率 100%（否则先补 alias 映射，`--strict` 下失败）。
2. **判分器自检**（不要依赖 Oracle final_answer——500 条里只有 7 条非空）：
   - 把 `claims` 原文拼成答案，judge 应给 coverage ≈ 1.0（校验 JSON 解析与 fulfilled 分支）；
   - 空答案应给 0（校验 not_fulfilled 分支）；
   - 手写 5 条 partial/not 变体（例如只答对一半 claim），检查 0.5 分支；
   - 7 条有 Oracle final_answer 的任务作为额外 sanity，不作主依据。
3. **无工具基线**：同一批 task 禁用所有工具跑一遍，coverage 应显著低；
   用来确认“工具确实带来了增益”，也确认任务不是纯知识题。
4. **5 条 smoke**：检查 `results.jsonl` 里工具名、参数、claim 判定是否合理。
5. **10–20 条本地工具任务**（filesystem / git / cli / memory / desktop-commander /
   code-executor / calculator）：先排除网络噪声（ddg 反爬、pubmed 慢、wikipedia 偶发传输错误）。
6. **89 条免 key → 按 key 扩量**；每一步都记录 token/延迟/环境错误。
7. 每次跑完把 `metrics.json`、`report.md`、`charts/` 落到 `docs/evals/`，不要覆盖历史。

## 8. 风险与处理

| 风险 | 处理 |
|---|---|
| 数据集工具名与 sandbox `/list-tools` 不一致 | 启动时建立 alias 表；`--strict` 下失败并打印差集 |
| 免 key 只有约 90 条 | `--only-runnable` + `skipped` 记账；报告写明覆盖率，不混淆分母 |
| 沙箱 server 超时/挂 | 单 server 短路，记 `infra_error`；不把传输错误算成模型失败 |
| 外部服务反爬/限流（ddg 等） | 识别 `bot detection` / `rate limit`，记 `environment_error`，单列 |
| Agent 绕圈烧 token | `--max-steps` 硬上限（默认 30）；命中记 `max_steps_hit` |
| judge 方差 | temperature 0 + 缓存；关键结论跑 2 个 judge 模型复核（可选） |
| 上下文裁剪改变行为 | 记录 `context_truncated`；报告单列；必要时对长尾 task 单独分析 |
| 实况数据与 Oracle 不一致 | 工具选对率仍有效；`ArgValueDivergence` 只作诊断，不作 headline |
| Agent 走合法但不同的轨迹 | 端到端用 claims judge（answer-centric）；工具指标用 LCS，不要求逐字一致 |

## 9. 实现决定（builder-check 后定稿）

- **沙箱客户端用 `httpx`**：项目已有，异步与 AgentService 同栈。
- **工具注入用 `StaticToolManager(MCPManager)` 子类**：不改 AgentService 的产品签名；
  评测结束后特殊逻辑留在评测侧。
- **可运行口径用官方规则**（Oracle 轨迹需要的 server 在线，89/500），
  缺非 Oracle 工具记录 `missing_enabled_tools`；`--strict` 才要求全量工具。
- **图像意图在评测侧 monkeypatch 关闭**：不改产品代码，`--allow-image-routing` 可打开。
- **被测 Agent 用 AgentMesh 默认 instructions**（约 100 tokens），不注入 MCP-Atlas
  的 system prompt：测的是“AgentMesh 出厂状态”，不是“AgentMesh + 外部提示词”。
  代价是与其他 harness 的数字不能直接横比，报告里会写明。
- **replay 模式 v1 不做**：CLI `--mode replay` 显式报“未实现”，
  设计上只用于未来基线自检；当前用 sandbox 真实执行。
- **判分器自检不依赖 Oracle final_answer**（仅 7/500 非空）：
  用 claims-as-gold、空答案、手写 partial 变体做校准。
- **图表**：按 `chart.py` 现有风格新增，复用 `configure_fonts` / `_import_pyplot`。
- **judge 缓存**：落盘到输出目录 `judge_cache.json`，支持 resume 不重复花钱。
