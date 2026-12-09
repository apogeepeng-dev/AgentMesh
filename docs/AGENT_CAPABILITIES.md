# Agent 能力补齐（Phase 15）

本次按顺序补齐五项能力，设计参照 Claude Code、Qoder、DeepSeek harness 等主流 Agent：

| # | 能力 | 入口 | 默认 |
|---|---|---|---|
| 1 | MCP 产品化 | `AGENTMESH_MCP_ENABLED` / `AGENTMESH_MCP_CONFIG_PATH` | 关闭 |
| 2 | Skill 渐进式装载 | `AGENTMESH_SKILLS` / `backend/skills/` | 关闭 |
| 3 | 长期记忆 | `AGENTMESH_MEMORY` / `backend/data/memory.db` | 关闭 |
| 4 | 上下文摘要压缩 | `AGENTMESH_CONTEXT_COMPACTION` | 关闭 |
| 5 | 动态编排 | `AGENTMESH_WORKFLOW_DYNAMIC=adaptive\|always` | 关闭 |

所有开关默认关闭：原有行为不变，也不会产生额外模型调用。

---

## 1. MCP 产品化

### 设计参照
- Claude Code：`.mcp.json` 的 `mcpServers`、`mcp__<server>__<tool>` 命名、工具权限；
- Qoder：可视化查看 server 状态与工具列表；
- DeepSeek harness：每次工具调用可追踪、失败可解释。

### 配置

支持 Claude Code 风格 JSON：

```json
{
  "mcpServers": {
    "echo": {
      "command": "python",
      "args": ["../mcp-servers/echo_server.py"]
    },
    "remote": {
      "type": "http",
      "url": "https://example.com/mcp",
      "headers": {"Authorization": "Bearer ${MCP_TOKEN}"},
      "require_approval": ["*"]
    }
  }
}
```

```bash
AGENTMESH_MCP_ENABLED=true
AGENTMESH_MCP_CONFIG_PATH=./mcp.json
```

也支持内联 JSON：

```bash
AGENTMESH_MCP_SERVERS='[{"name":"echo","command":"python","args":["../mcp-servers/echo_server.py"]}]'
```

字段：

| 字段 | 说明 |
|---|---|
| `name` | server 名（唯一） |
| `transport` / `type` | `stdio` / `sse` / `http` |
| `command` / `args` / `env` / `cwd` | stdio 配置 |
| `url` / `headers` | 远程配置 |
| `tool_allowlist` / `tool_denylist` | fnmatch 白名单/黑名单 |
| `require_approval` | 需要人工审批的工具 pattern；远程默认全部审批 |
| `timeout_seconds` | 单次工具调用超时 |

### 运行时行为
- 工具发现是异步的，在 `run_task` 前完成；单个 server 失败只记录状态，不阻塞任务；
- 工具名统一 `mcp__<server>__<tool>`，避免与内置工具撞名；
- 远程工具默认 `requires_approval=True`，走现有 HITL 审批门；
- `/api/mcp/servers` 查看连接状态，`/api/mcp/servers/{name}/tools` 查看工具，`POST /api/mcp/refresh` 重连。

代码：`app/runtime/tool/mcp_manager.py`、`mcp_remote.py`、`api/routes/mcp.py`。

---

## 2. Skill 渐进式装载

### 设计参照
Claude Code Skills：`SKILL.md` + frontmatter + 渐进式披露。system prompt 只放目录，完整指令由 `load_skill` 按需取回。

### 目录格式

```
backend/skills/
└── knowledge-research/
    └── SKILL.md
```

```markdown
---
name: knowledge-research
description: 检索企业知识库，给出带出处的回答
allowed-tools:
  - knowledge_search
---

# Knowledge research
1. 先调用 knowledge_search...
2. 只依据检索结果作答...
```

### 运行时行为
- `SkillCatalog` 扫描目录，校验名字、路径穿越、重复；
- `Agent` 的 system prompt 追加目录（name + description）；
- 注册 `list_skills` / `load_skill` 工具；
- `load_skill` 返回完整指令，并把 `allowed-tools` 动态加进当前 Agent 的 `ToolManager`；
- 下一轮 `_think` 重新读取工具表，新工具立即可见。

API：`GET /api/skills`、`GET /api/skills/{name}`。

代码：`app/runtime/skill/loader.py`、`manager.py`。

---

## 3. 长期记忆

### 设计参照
- Claude Code：用户显式“记住”后跨会话保留；
- Qoder：项目/会话事实沉淀；
- DeepSeek harness：记忆是工具可操作的数据。

### 作用域
- 有 `session_id`：`scope=session`，按会话隔离；
- 无 `session_id`：`scope=global`。

### 工具
- `remember(content, tags?, importance?)`：写入；
- `recall(query, limit?)`：召回。

### 自动召回
`AgentService.run_task` 在 build runner 前按 `task.goal` 召回 top-5，渲染成 `## Long-term memory` 注入 system prompt。召回失败只降级为空，不影响任务。

### 打分
`0.55*关键词重合 + 0.2*子串命中 + 0.15*新近度 + 0.1*重要度`；中文按字符 token。

### 持久化
`SQLiteMemoryStore`（标准库 sqlite3 + `asyncio.to_thread`），默认 `backend/data/memory.db`。

API：`GET/POST /api/memories`、`DELETE /api/memories/{id}`。

代码：`app/runtime/memory/long_term.py`、`api/routes/memories.py`。

---

## 4. 上下文摘要压缩

### 设计参照
Claude Code auto-compact：超预算时让模型把早期对话压成工作记忆；DeepSeek harness 的上下文预算管理。

### 流程
1. 每次 `_think` 从事件流重建消息；
2. 超预算且启用压缩 → `SummaryCompactor`：
   - 只摘要**完整的消息组**（不拆 assistant(tool_calls) 与 tool 结果）；
   - 保留 system、最近一轮 user、最近 2 个非保护组；
   - 调模型生成摘要，失败返回 `None`；
3. 摘要结果以 `SYSTEM` 事件（`event=context_compacted`）持久化，事件里带“摘要 + 保留消息”快照；
4. `MessageHistory` 下次重建时看到该事件就重置历史，避免旧消息重新回来；
5. 仍超预算 → `TokenBudget.fit` 确定性裁剪兜底；
6. 冷却按 token 增长（≥10% 预算或 500 token），避免每轮都摘要。

### 协议兼容
`TokenBudget.fit(..., tool_role=...)`：
- native：工具结果是 `role=tool`；
- prompt_engineering / structured_outputs：工具结果是 `role=user` 且以 ``Tool `x` result:`` 开头；
- 消息分组也按协议处理，避免拆散调用与结果。

代码：`app/runtime/memory/compactor.py`、`token_budget.py`、`message_history.py`。

---

## 5. 动态编排

### 设计参照
- Claude Code：主 Agent 根据工具结果决定下一步，todo 可增删；
- Qoder Quest：计划执行中可更新；
- DeepSeek harness：决策结构化、可回放。

### 模式
| 值 | 行为 |
|---|---|
| `off` | 原静态计划图 |
| `adaptive` | 计划走完、上一步结果为空/失败时调 supervisor；否则按计划继续 |
| `always` | 每步之后都调 supervisor |

### supervisor 决策
```json
{"action": "continue | replan | finish", "steps": ["research","image"], "reason": "..."}
```

- `continue`：沿用剩余计划（也可给出新 steps）；
- `replan`：替换剩余计划，受 `max_replans` 限制；
- `finish`：进入 finalize；
- 解析失败：退回原计划/结束，标 `degraded`；
- 能力裁剪：只接受 `available_steps` 中存在的步骤。

### 图结构（动态模式）
```
planner → step → supervisor → step ...
image → critic → (refine → image | supervisor)
supervisor → finalize
```

- image 仍先过 critic，评审通过后再交给 supervisor；
- `max_steps`（默认 8）与 `max_replans`（默认 2）双上限防死循环；
- 决策写入 `PLAN_UPDATE` 事件，可回放/归因。

代码：`app/workflows/supervisor.py`、`graph.py`、`state.py`。

---

## 6. 动态子 Agent（Delegation）

### 设计参照
Claude Code 的 Task/subagent、DeepSeek harness 的 planner/executor、Qoder Quest：
主 Agent 在执行中决定是否拆分任务，而不是启动时靠关键词判断“难不难”。

### 架构
```
Lead Agent
  ├─ delegate_task(role, prompt, tools?)       -> 子 Agent 摘要
  ├─ delegate_parallel(tasks[], depends_on)    -> 并行/DAG 子 Agent 摘要
  └─ 普通工具（MCP / Skill / Memory / 文件 / 检索）
```

### 角色
`general` / `researcher` / `architect` / `coder` / `tester` / `reviewer`。
角色 = 提示词 + 工具白名单 + 模型/轮数（`app/runtime/subagent/specs.py`）。

### 隔离与可观测
- 子 Agent 使用独立 `EventStreamProcessor` 做自己的 `MessageHistory`；
- 子事件通过 `SubagentEventBridge` 转发到父流，包成 `SYSTEM` + `event=subagent_event`，
  带 `span_id` / `role`，不会污染父 Agent 的消息历史；
- Trace 聚合为一张可折叠 `subagent` 卡，展开可见子 Agent 的工具调用/结果。

### 边界
- `delegation_max_subagents`（默认 4）：总子 Agent 数；
- `delegation_max_parallel`（默认 3）：并发上限；
- `delegate_parallel` 支持 `depends_on: [0, 1]`，按 DAG 分波执行；
- 子 Agent 默认不能再 delegation（深度 1），防递归；
- 父任务停止会通过 `Agent.abort()` 回调中止所有正在跑的子 Agent；
- 子 Agent 只返回摘要，不把完整 transcript 塞回父上下文。

### 开启
```env
AGENTMESH_DELEGATION=true
AGENTMESH_DELEGATION_MAX_SUBAGENTS=4
AGENTMESH_DELEGATION_MAX_PARALLEL=3
AGENTMESH_SUBAGENT_MAX_ITERATIONS=8
```

### 适用场景
- 一句话但任务很难：“设计高并发订单系统，给出架构、代码、测试和风险评审”；
- 多个独立工作流可以并行；
- 需要主 Agent 汇总、交叉验证、再继续派发的开放式任务。

简单问答/单步工具调用不应 delegation；主 Agent 的提示词明确要求“不要为单步小事派发”。

---

## 验证

### 自动化（不花模型 token）

```bash
cd backend
pytest -q          # 738 passed, 56 skipped
ruff check app tests

# 只跑本次新增能力的测试
pytest tests/test_mcp_manager.py tests/test_skills.py tests/test_long_term_memory.py \
       tests/test_context_compaction.py tests/test_dynamic_workflow.py \
       tests/test_api_features.py -v
```

### API 冒烟（先启动后端，不花 token）

```bash
# 终端 1
cd backend && python -m uvicorn app.main:app --reload

# 终端 2
cd backend
python -m scripts.verify_new_features --api
```

会检查：`/api/health`、MCP server/工具、Skill 目录/详情、记忆 POST/GET/DELETE。

### 端到端任务（花模型 token）

```bash
# MCP 工具调用：期望事件里出现 tool_call mcp__echo__echo 与 tool_result hello
python -m scripts.verify_new_features --skip-api \
  --task "调用 mcp__echo__echo 工具，把 hello 回显给我" --session verify-mcp

# Skill 装载：期望出现 tool_call load_skill
python -m scripts.verify_new_features --skip-api \
  --task "先调用 load_skill 加载 knowledge-research，然后复述它的第一步要求" \
  --session verify-skill

# 长期记忆：第一次记住，第二次同 session 提问
python -m scripts.verify_new_features --skip-api \
  --task "调用 remember 工具记住：我的项目代号是 Falcon" --session verify-memory
python -m scripts.verify_new_features --skip-api \
  --task "我的项目代号是什么？" --session verify-memory

# 动态编排：图像任务走 workflow，期望 plan_update(action=finish) 与 critic_verdict
python -m scripts.verify_new_features --skip-api \
  --task "画一只赛博朋克猫" --session verify-workflow
```

上下文压缩的实时触发需要历史超过约 `64k × 0.75 ≈ 48k token`；日常短任务不会触发。
用 `pytest tests/test_context_compaction.py -v` 验证摘要、工具组保护、事件快照与失败回退；
真实长会话可在 `/api/tasks/{id}/events` 里找 `system` + `event=context_compacted`。

新增测试：
- `tests/test_mcp_manager.py` / `test_api_features.py`
- `tests/test_skills.py`
- `tests/test_long_term_memory.py`
- `tests/test_context_compaction.py`
- `tests/test_dynamic_workflow.py`
