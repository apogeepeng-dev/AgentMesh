# MCP-Atlas 评测 Runbook

> 目标：用 MCP-Atlas 的 500 条公开任务测 AgentMesh 的 MCP 工具调用能力。
> 设计细节见 `docs/superpowers/specs/2026-11-16-mcp-atlas-eval-design.md`。

## 0. 前置条件

- Docker Desktop 已启动，内存 ≥ 8 GB（推荐 10 GB+）。
- 后端依赖已装：`backend/.venv` 可用；`backend/.env` 里 `DEEPSEEK_API_KEY` 已配置。
- 数据：仓库根目录 `MCP-Atlas.parquet`。
- 磁盘：镜像约 4.84 GB。

## 1. 启动 MCP-Atlas sandbox

```bash
docker pull ghcr.io/scaleapi/mcp-atlas:1.2.7
docker tag ghcr.io/scaleapi/mcp-atlas:1.2.7 agent-environment:latest

# 注意：镜像里的 uvx server 会解析到 mcp 2.x，FastMCP 被改名会起不来；
# 脚本给 uvx 包了一层 --constraint mcp<2。
MSYS_NO_PATHCONV=1 docker run -d --rm --name mcp-atlas-env -p 1984:1984 \
  -v E:/code/AgentMesh/backend/scripts/mcp_atlas_sandbox.sh:/tmp/sandbox.sh:ro \
  --entrypoint /bin/bash agent-environment:latest /tmp/sandbox.sh

# 等待就绪（首次约 3–5 分钟，要下载 uvx/npx 依赖）
curl -s http://localhost:1984/enabled-servers
# 期望：total=20, online=20
```

如果某次启动后 `online` 少于 20，先看日志：

```bash
docker logs --tail 200 mcp-atlas-env
```

## 2. 清洗数据（只需一次）

```bash
cd backend
uv run --no-project --with pyarrow python -I -X utf8 \
  scripts/prepare_mcp_atlas.py \
  --dataset ../MCP-Atlas.parquet \
  --out-dir data/mcp_atlas \
  --report ../docs/evals/mcp-atlas-cleaning.md
```

输出 `backend/data/mcp_atlas/taskset.jsonl`。期望：500 → 500，0 条删除，
1 条 claims 修复，5 条工具清单归一化，4 次 Oracle 越界调用剔除。

## 3. 预检（工具名对齐 + 可运行任务数）

```bash
cd backend
.venv/Scripts/python.exe -m scripts.check_mcp_atlas_sandbox \
  --taskset data/mcp_atlas/taskset.jsonl \
  --out ../docs/evals/mcp-atlas-sandbox-preflight.md
```

期望（2026-11-16 实测）：

- 在线 server：20
- `/list-tools`：138 个工具
- 官方口径可运行：**89 / 500**
- 严格口径（enabled 工具全齐）：30 / 500

`skipped` 不是失败，不计入成功率分母。

## 4. 判分器自检（便宜，先跑）

```bash
cd backend
.venv/Scripts/python.exe -m scripts.check_mcp_atlas_judge --limit 2
```

期望：`gold` coverage ≈ 1.0，`empty` = 0，`partial` ≈ 1/claims 数。

## 5. 跑评测

### 5.1 干跑（不调模型）

```bash
.venv/Scripts/python.exe -m scripts.run_mcp_atlas_eval --limit 5 --dry-run
```

### 5.2 本地工具任务（推荐首轮）

```bash
.venv/Scripts/python.exe -m scripts.run_mcp_atlas_eval \
  --servers filesystem,git,cli-mcp-server,memory,desktop-commander,mcp-code-executor,calculator \
  --limit 10 --max-steps 40 --concurrency 2 \
  --out ../docs/evals/mcp-atlas-local-10
```

### 5.3 免 key 全量（约 89 条）

```bash
.venv/Scripts/python.exe -m scripts.run_mcp_atlas_eval \
  --limit 0 --max-steps 40 --concurrency 2 --task-timeout 600 \
  --out ../docs/evals/mcp-atlas-keyless
```

### 5.4 断点续跑

```bash
.venv/Scripts/python.exe -m scripts.run_mcp_atlas_eval \
  --trials 3 --resume --out ../docs/evals/mcp-atlas-keyless
```

## 6. 输出

- `results.jsonl`：每条 trial 一行，含答案、工具调用（名+参数+结果摘要）、claim 判定、token、延迟。
- `metrics.json`：总览 + 按 server + 按工具数分档 + 失败归因。
- `report.md`：Markdown 表格。
- `charts/*.png`：总览、按 server、参数违规、失败归因。
- `judge_cache.json`：judge 缓存，重跑不重复花钱。

## 7. 成本与时间

- 单条任务实测：高效路径 3 万–9 万 prompt tokens（6–13 步）；
  绕圈路径 20 万–40 万（30–50 步）。
- 2026-11-16 实测 **10 条本地任务总成本 $0.094**（平均 $0.0094/条，DeepSeek）。
- 按这个量级 89 条约 **$0.8–2**；网络工具超时/绕圈会拉高到 **$3–10**。
- `--max-steps 40` 是成本闸门；`--trials 3` ×3。
- 网络工具会显著增加延迟：ddg-search 可能被反爬，pubmed 单次几十秒，wikipedia 偶发传输错误。

## 8. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| sandbox 启动后只有 13 个 server 在线 | 镜像 uvx 解析到 mcp 2.x | 用 `mcp_atlas_sandbox.sh` 启动（已带 `mcp<2` 约束） |
| 大量 `missing_oracle_servers: github/airtable/...` | 缺 API key | 先跑免 key 子集；或在 `.env` 配置对应 key 后重启 sandbox |
| 任务 `max_steps_hit` 且无答案 | Agent 绕圈 | 提高 `--max-steps`，或接受“能力不足”的结论 |
| `environment_error` 增多 | ddg 反爬 / 外部服务限流 | 排除该 server 的任务，或换时间段重跑 |
| `infra_error` 增多 | server 传输层挂了 | 看 `docker logs`；重启 sandbox；不要算模型失败 |
| token 超预期 | 工具输出很长 + 多步 | 降 `--limit`、降 `--max-steps`；先跑本地工具任务 |
