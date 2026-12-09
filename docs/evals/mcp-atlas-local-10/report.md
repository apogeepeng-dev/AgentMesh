# MCP-Atlas 评测报告

- run_id: `b8fb05f370b4`
- model: `deepseek-chat` · judge: `deepseek-chat`
- trials: 1 · tasks: 10 · runs: 10 · completed: 10 · scored: 10 · skipped: 0
- judge_error: 0 · infra_error: 1
- pass 阈值: coverage ≥ 0.75

## 总览

| 指标 | 值 | 说明 |
|---|---|---|
| coverage_score | 0.9804 | 官方口径，claim 平均覆盖 |
| pass_rate | 1.0000 | coverage ≥ 阈值的任务比例 |
| coverage_score (clean) | 0.9782 | 排除 infra_error 的对照口径（n=9） |
| pass_rate (clean) | 1.0000 | 排除 infra_error 的对照口径 |
| pass@1 | - | 多次 trial 时首次通过率 |
| pass^k | - | k 次全部通过率（可靠性） |
| FirstToolAcc | 0.6000 | 第一次工具 == Oracle 第一次 |
| SequenceF1 | 0.6960 | LCS 工具序列 F1 |
| Tool P / R / F1 | 0.8121 / 0.9100 / 0.8429 | 集合口径 |
| ParamHallucinationRate | 0.0000 | schema 违规调用比例 |
| EnabledViolationRate | 0.0000 | 越界工具调用比例 |
| Avg Tool Calls | 10.40 | 每任务平均 |
| Avg Steps | 10.10 | assistant 轮数 |
| Prompt Tokens / Task | 63335.8 | 被测 Agent |
| Completion Tokens / Task | 1902.1 | 被测 Agent |
| Judge Tokens / Task | 3008.1 / 317.5 | prompt / completion |
| Cost / Task | $0.009400 | trace 汇总 |
| Latency p50 / p95 | 13993 / 53176 ms | 墙钟 |

## 按 server

| server | n | coverage | pass | FirstToolAcc |
|---|---|---|---|---|
| calculator | 1 | 1.0000 | 1.0000 | 1.0000 |
| cli-mcp-server | 3 | 1.0000 | 1.0000 | 0.3333 |
| desktop-commander | 5 | 0.9607 | 1.0000 | 0.6000 |
| filesystem | 4 | 0.9688 | 1.0000 | 0.7500 |
| git | 5 | 0.9750 | 1.0000 | 0.8000 |
| mcp-code-executor | 4 | 0.9821 | 1.0000 | 0.2500 |

## 按工具数分档

| 分档 | n | coverage | pass | ParamHallucination |
|---|---|---|---|---|
| 11-20 | 10 | 0.9804 | 1.0000 | 0.0000 |

## 失败归因

| 原因 | 次数 |
|---|---|
| wrong_first_tool | 4 |
| tool_error | 3 |
| infra_error | 1 |

## 参数违规分类

| 类型 | 次数 |
|---|---|
| - | 0 |

## 跳过 / 裁剪 / 上限

- skipped: 0 条（-）
- partial_tools（缺非 Oracle 工具）: 2 条
- context_truncated: 0 条
- max_tool_calls_hit: 0 条
- max_steps_hit: 0 条

## 判分 / 基础设施错误

- judge_error: 0 条（-）
- infra_error: 1 条（689f4d693e212e8ef339071f）
- environment_error: 1 条（689f4d693e212e8ef339071f）

judge_error 不进入 coverage/pass 分母；infra_error 仍判分，但另给 clean 口径
排除它们。infra_error 是 MCP server 传输层错误，environment_error 是外部
服务限流/反爬/临时不可用，都不是模型失败，单独记账。

## 口径说明

- `coverage_score` 是官方 claim 口径：每条 claim 0/0.5/1，取平均。
- `pass_rate` 是 coverage ≥ 阈值的任务比例，不是“所有 claim 全命中”。
- `ParamHallucinationRate` 只统计 schema 能确定的违规；
  参数值与 Oracle 不同不算幻觉，另有 `arg_value_divergence` 诊断。
- `skipped` 不计入失败，也不进入 pass 分母。
