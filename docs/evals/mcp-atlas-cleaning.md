# MCP-Atlas 数据清洗报告

- 输入: **500** 行
- 输出: **500** 行 → `backend/data/mcp_atlas/taskset.jsonl`
- 丢弃: **0** 行
- 修复 claims: **1** 行
- 归一化工具清单: **5** 行
- Oracle 越界调用: **4** 次
- 重复 TASK id: **0**

## 丢弃明细

无——所有行都能清洗成可评测记录。

## 修复明细

| 行 | TASK | 说明 |
|---|---|---|
| 22 | `689cd6f8522029b7ad7b1fe5` | 字符串字面量里的裸换行已转义 |

## 工具清单归一化

| 行 | TASK | 说明 |
|---|---|---|
| 64 | `68a398aa2f58036e8d45eddf` | 14 个工具带参数提示 |
| 93 | `68a398aa2f58036e8d45ede0` | 14 个工具带参数提示 |
| 251 | `68a398aa2f58036e8d45eddc` | 13 个工具带参数提示 |
| 453 | `68a398aa2f58036e8d45edd4` | 16 个工具带参数提示 |
| 466 | `68a398aa2f58036e8d45ee01` | 14 个工具带参数提示 |

## Oracle 越界调用

| 行 | TASK | 越界工具 |
|---|---|---|
| 62 | `689f4d693e212e8ef339071d` | `github_get_pull_request` |
| 256 | `689cd6f8522029b7ad7b2015` | `filesystem_read_file` |
| 267 | `68a398aa2f58036e8d45edeb` | `mongodb_aggregate` |
| 433 | `6896416f7b30e5d8ccd7c8b9` | `filesystem_list_allowed_directories` |

处理方式：保留题目与工具清单，仅把越界调用从 Oracle 工具序列中剔除；
越界记录保留在任务的 `oracle.anomalies` 里，便于追溯。

## 口径说明

- `ENABLED_TOOLS` 是这道题允许 Agent 看到的工具子集；评测时**只暴露这些工具**。
- `TRAJECTORY` 只用于判分与诊断，**不会进入 Agent 的上下文**。
- 缺 API key 的 server 不在清洗阶段删除，运行时记 `skipped`，不计入失败。
