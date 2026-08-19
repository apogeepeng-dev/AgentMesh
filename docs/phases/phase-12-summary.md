# Phase 12 总结

> Docker / Deployment：容器化一键起——前后端 + 数据库 + 反向代理都装进 compose。

## 与前一阶段的承接（承上）

- Phase 3–11 交付了完整后端（REST/SSE/Trace/认证）+ 前端（React），但都只能**本地手动起**：`uvicorn` 跑后端、`npm run dev` 跑前端、数据库/缓存要自己装。
- **本阶段**容器化：`Dockerfile`（前后端）+ `docker-compose.yml`（api/frontend/postgres/redis）+ nginx 反向代理（SSE 特殊处理）+ 健康检查，目标 `docker compose up` 一键起。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `backend/Dockerfile` | python 3.12-slim + 运行时依赖 + uvicorn |
| `backend/.dockerignore` | 排除 `.venv`/tests/缓存 |
| `frontend/Dockerfile` | 多阶段：node build → nginx 托管 |
| `frontend/.dockerignore` | 排除 `node_modules`/`dist` |
| `frontend/nginx.conf` | 静态资源 + `/api` 反代（SSE `proxy_buffering off`） |
| `docker-compose.yml` | api / frontend / postgres / redis + 健康检查 |

### 关键设计决策

1. **多阶段构建（frontend）**：`node:20-alpine` 构建 → `nginx:alpine` 运行，最终镜像不含 node_modules，体积小、无构建依赖。
2. **nginx 反向代理 + SSE**：`/` → 前端静态，`/api/` → `api:8000`；SSE 是长连接，必须 `proxy_buffering off` + `X-Accel-Buffering no` + `proxy_read_timeout 3600s`（否则事件会被 nginx 缓冲，实时性全毁）。
3. **容器间用服务名互通**：nginx 里写 `proxy_pass http://api:8000`（Compose 的 DNS 自动解析 `api`），不写死 IP。
4. **健康检查**：`api` 用 `/api/health`（Phase 1 的端点）探活，Docker 据此判断容器状态。
5. **`postgres`/`redis` 先起好但未接线**：compose 里定义这两个服务，但后端代码仍用内存 DAO/限流/向量存储（各 Phase 埋的"后置"），留给 Phase 13+ 接持久化。

### 说明（诚实记录的范围取舍）

- **`docker build`/`up` 未实际验证**：`docker compose config --quiet` 通过（语法正确），但 `docker build` 因 **Docker Desktop 守护进程未启动**（`dockerDesktopLinuxEngine` pipe 不存在）失败。需用户启动 Docker Desktop 后运行 `docker compose up` 实测。
- **数据库未接线**：compose 里的 postgres/redis 是"占位服务"，后端代码仍内存实现。
- **qdrant/comfyui/mcp-servers 未纳入 compose**（§27 列出但标注"可选"），留 Phase 13/14。

## 验证结果

- `docker compose config --quiet` ✅（compose 语法校验通过）
- `docker build` ⏸️ 未完成（Docker Desktop 未运行）
- git：1 个 commit（`5fc3a92`）✅

## 数据流（本阶段视角）

```
浏览器 → nginx(:80)
         ├─ /        → 前端静态（React build）
         └─ /api/    → api:8000（uvicorn，SSE proxy_buffering off）
api → (将来) postgres / redis
```

## 当前不足（启下）

1. **数据库未接线**：后端仍内存存储，postgres/redis 是空的。→ Phase 13/14 接持久化。
2. **真实模型未接**：Agent 用 mock 模型，Demo 是"假结果"。→ Phase 13/14 接真实模型。
3. **没有评估**：无 benchmark、无成功率/成本/latency 报告。→ **Phase 13 Evaluation**。
4. **build/up 未实测**：需启动 Docker Desktop 验证一键起。

## 下一步

- Phase 13：Evaluation / Benchmark（评估集 + 指标脚本 + JSON/CSV 报告 + 失败样例分析）。
- 前置依赖：✅ Phase 12 已就绪（容器化配置就绪；Trace/成本统计 Phase 9 已备，供评估指标派生）。
