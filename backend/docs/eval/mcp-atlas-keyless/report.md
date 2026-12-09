# MCP-Atlas 评测报告

- run_id: `b0d4388bf035`
- model: `deepseek-chat` · judge: `deepseek-chat`
- trials: 1 · tasks: 500 · runs: 500 · completed: 88 · scored: 88 · skipped: 412
- judge_error: 0 · infra_error: 33
- pass 阈值: coverage ≥ 0.75

## 总览

| 指标 | 值 | 说明 |
|---|---|---|
| coverage_score | 0.7327 | 官方口径，claim 平均覆盖 |
| pass_rate | 0.6364 | coverage ≥ 阈值的任务比例 |
| coverage_score (clean) | 0.7825 | 排除 infra_error 的对照口径（n=55） |
| pass_rate (clean) | 0.6909 | 排除 infra_error 的对照口径 |
| pass@1 | - | 多次 trial 时首次通过率 |
| pass^k | - | k 次全部通过率（可靠性） |
| FirstToolAcc | 0.6136 | 第一次工具 == Oracle 第一次 |
| SequenceF1 | 0.4722 | LCS 工具序列 F1 |
| Tool P / R / F1 | 0.6909 / 0.8496 / 0.7441 | 集合口径 |
| ParamHallucinationRate | 0.0033 | schema 违规调用比例 |
| EnabledViolationRate | 0.0000 | 越界工具调用比例 |
| Avg Tool Calls | 15.55 | 每任务平均 |
| Avg Steps | 11.83 | assistant 轮数 |
| Prompt Tokens / Task | 89834.9 | 被测 Agent |
| Completion Tokens / Task | 2257.9 | 被测 Agent |
| Judge Tokens / Task | 2287.7 / 259.4 | prompt / completion |
| Cost / Task | $0.013209 | trace 汇总 |
| Latency p50 / p95 | 26594 / 483814 ms | 墙钟 |

## 按 server

| server | n | coverage | pass | FirstToolAcc |
|---|---|---|---|---|
| arxiv | 4 | 0.9375 | 1.0000 | 0.5000 |
| calculator | 2 | 1.0000 | 1.0000 | 1.0000 |
| cli-mcp-server | 16 | 0.7552 | 0.7500 | 0.3750 |
| clinicaltrialsgov-mcp-server | 6 | 0.6069 | 0.1667 | 0.8333 |
| ddg-search | 22 | 0.8144 | 0.7273 | 0.5000 |
| desktop-commander | 12 | 0.9003 | 0.9167 | 0.5833 |
| fetch | 7 | 0.4619 | 0.2857 | 0.5714 |
| filesystem | 23 | 0.8351 | 0.7826 | 0.7391 |
| git | 14 | 0.8363 | 0.7857 | 0.4286 |
| mcp-code-executor | 21 | 0.8418 | 0.8095 | 0.6667 |
| mcp-server-code-runner | 1 | 1.0000 | 1.0000 | 1.0000 |
| memory | 7 | 0.6619 | 0.7143 | 0.2857 |
| met-museum | 17 | 0.6608 | 0.4706 | 0.5882 |
| open-library | 12 | 0.6667 | 0.5000 | 0.7500 |
| osm-mcp-server | 11 | 0.4091 | 0.0909 | 0.6364 |
| pubmed | 7 | 0.4643 | 0.2857 | 0.8571 |
| weather | 1 | 0.0000 | 0.0000 | 0.0000 |
| whois | 2 | 0.8333 | 0.5000 | 1.0000 |
| wikipedia | 12 | 0.4868 | 0.3333 | 0.5000 |

## 按工具数分档

| 分档 | n | coverage | pass | ParamHallucination |
|---|---|---|---|---|
| 11-20 | 87 | 0.7296 | 0.6322 | 0.0033 |
| 21+ | 1 | 1.0000 | 1.0000 | 0.0000 |

## 失败归因

| 原因 | 次数 |
|---|---|
| skipped | 412 |
| tool_error | 36 |
| wrong_first_tool | 34 |
| infra_error | 33 |
| claim_not_covered | 32 |
| no_answer | 6 |
| run_error | 4 |
| timeout | 4 |
| param_hallucination | 3 |
| max_steps_hit | 2 |

## 参数违规分类

| 类型 | 次数 |
|---|---|
| missing_required | 1 |
| type_mismatch | 1 |
| unknown_param | 1 |

## 跳过 / 裁剪 / 上限

- skipped: 412 条（689f4d693e212e8ef3390731, 688a441c1a0d2e5c93853e76, 68925f01db31fe35560e3e97, 689bd255c0422b257e7dfcf4, 68925f01db31fe35560e3e9f, 68993ef3cf3e953b8ab83fa3, 689cd6f8522029b7ad7b200a, 6896416f7b30e5d8ccd7c901, 689bd255c0422b257e7dfcc1, 6887c6d4614f06dc73af243e, 689bd255c0422b257e7dfcbb, 689bd255c0422b257e7dfcc4, 689e0b1d9c8e2ac413c1f211, 689a373e148a49f91233dfe4, 6886306b5ed4da6b2c381189, 6896416f7b30e5d8ccd7c8f0, 689cd6f8522029b7ad7b1fe7, 689cd6f8522029b7ad7b1fe5, 689a373e148a49f91233e021, 689af4e653c3905e7b5b258e）
- partial_tools（缺非 Oracle 工具）: 58 条
- context_truncated: 0 条
- max_tool_calls_hit: 0 条
- max_steps_hit: 2 条

## 判分 / 基础设施错误

- judge_error: 0 条（-）
- infra_error: 33 条（6897a6002b64a8c831efa2f6, 68993ef3cf3e953b8ab83fd5, 689f4d693e212e8ef339071f, 688ba1b3e95696e72dd93e8d, 6896416f7b30e5d8ccd7c8c2, 688fb11183792b921381bd14, 6897a6002b64a8c831efa32f, 6896416f7b30e5d8ccd7c8e2, 6896416f7b30e5d8ccd7c8bf, 68993ef3cf3e953b8ab83fdb, 6896416f7b30e5d8ccd7c8be, 6897a6002b64a8c831efa301, 68a398aa2f58036e8d45ee28, 68993ef3cf3e953b8ab83fa0, 68993ef3cf3e953b8ab83fdf, 68993ef3cf3e953b8ab83fbb, 68993ef3cf3e953b8ab83fd8, 6896416f7b30e5d8ccd7c909, 68a398aa2f58036e8d45ede3, 6890e7fd2516f66b0a628e68）
- environment_error: 19 条（6897a6002b64a8c831efa2f6, 68993ef3cf3e953b8ab83fd5, 689f4d693e212e8ef339071f, 6896416f7b30e5d8ccd7c8c2, 6897a6002b64a8c831efa32f, 6896416f7b30e5d8ccd7c8bf, 68993ef3cf3e953b8ab83fdb, 6896416f7b30e5d8ccd7c8be, 68993ef3cf3e953b8ab83fa0, 68993ef3cf3e953b8ab83fdf, 68993ef3cf3e953b8ab83fbb, 68993ef3cf3e953b8ab83fd8, 6896416f7b30e5d8ccd7c909, 6897a6002b64a8c831efa338, 68993ef3cf3e953b8ab83fcd, 6896416f7b30e5d8ccd7c8d6, 689a373e148a49f91233dfca, 68993ef3cf3e953b8ab83fc4, 6863f438a500a4b36aab0f24）

judge_error 不进入 coverage/pass 分母；infra_error 仍判分，但另给 clean 口径
排除它们。infra_error 是 MCP server 传输层错误，environment_error 是外部
服务限流/反爬/临时不可用，都不是模型失败，单独记账。

## 口径说明

- `coverage_score` 是官方 claim 口径：每条 claim 0/0.5/1，取平均。
- `pass_rate` 是 coverage ≥ 阈值的任务比例，不是“所有 claim 全命中”。
- `ParamHallucinationRate` 只统计 schema 能确定的违规；
  参数值与 Oracle 不同不算幻觉，另有 `arg_value_divergence` 诊断。
- `skipped` 不计入失败，也不进入 pass 分母。
