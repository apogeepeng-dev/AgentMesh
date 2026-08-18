# Phase 10 总结

> Auth / RBAC / Security：给系统上锁——JWT 认证 + 角色权限 + 高危审批 + 限流。

## 与前一阶段的承接（承上）

- Phase 9 让系统"可观测"（Trace/cost），但 API **全程裸奔**：无认证（谁都能建/跑/查任务）、无权限（无 admin 区分）、高危工具（Phase 5 的 `requires_approval` 标记）直接执行、无限流。
- **本阶段**加上安全四件套：① `AuthService`（bcrypt 密码哈希 + JWT access/refresh + 注册/登录）；② RBAC（`get_current_user` + `require_role`，user/admin 两级）；③ HITL 审批（`ApprovalService` + `ToolProcessor` 审批门，高危工具未批准即阻止）；④ 限流（内存令牌桶 + 429）。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `auth/security.py` | bcrypt hash/verify + JWT access/refresh/decode |
| `auth/users.py` | `User`/`UserRole` + `UserStore` 抽象 + 内存实现 |
| `auth/service.py` | `AuthService`（register/login/get_user/issue_tokens/decode） |
| `auth/deps.py` | `get_current_user` + `require_role` + 各单例依赖 |
| `auth/approvals.py` | `ApprovalRequest`/`ApprovalStore`/`ApprovalService`（HITL） |
| `auth/ratelimit.py` | `TokenBucket` + `RateLimiter`（限流） |
| `api/routes/auth.py` | register/login/me/admin 路由 |
| `api/routes/approvals.py` | list/approve/deny 路由 |

### 修改文件

- `runtime/tool/processor.py`：加 `approval_gate`（高危工具未批准则返回"需要人工审批"）
- `core/config.py`：加 `secret_key`（32+ 字节默认值）
- `api/schemas.py` / `main.py` / `api/routes/__init__.py`：注册认证/审批路由
- `pyproject.toml` / `environment.yml`：加 `pyjwt` / `bcrypt`

### 关键接口 / 类

- `AuthService.register/login/get_user/issue_tokens/decode`
- `get_current_user`（Bearer 解析 → decode → load）+ `require_role(role)`
- `ApprovalService.request/approve/deny/list_pending/is_approved`
- `ToolProcessor(approval_gate=...)`：`requires_approval` 工具默认拒绝，gate 放行
- `TokenBucket(capacity, refill_per_second)` + `RateLimiter.check(key) -> 429`
- 路由：`POST /api/auth/register|login`、`GET /api/auth/me|admin`、`GET/POST /api/approvals`

### 关键设计决策

1. **JWT 无状态认证**：access（短）+ refresh（长）双 token；secret 从 Settings 注入（env 覆盖）。
2. **bcrypt 加盐哈希**：密码不存明文、不存可逆哈希；`verify_password` 捕获 `ValueError`（坏哈希不崩）。
3. **RBAC 用依赖注入**：`get_current_user` 从 `Authorization: Bearer` 解析出用户，`require_role(ADMIN)` 是工厂函数——权限检查是**可组合的 FastAPI 依赖**，不散落在每个 handler。
4. **审批门是通用回调（不耦合 auth）**：`ToolProcessor.approval_gate: Callable[[str], Awaitable[bool]]`，runtime 层**不 import auth**——审批逻辑由 server 层注入，保持 Runtime 内核解耦。
5. **`/me` 不暴露密码哈希**：用 `UserPublic` schema 而非直接返回 `User`（防信息泄露）。
6. **令牌桶按 key 分桶**：容量 + 匀速补充，key（user/api_key/IP）隔离，超限抛 429。

### 说明（诚实记录的范围取舍）

- **存储全是内存**：UserStore/ApprovalStore/TokenBucket 都是内存实现，Redis/PG 后置（Phase 12）。
- **限流未接进具体路由**：只做了 `RateLimiter` 类 + 单测，挂到哪些端点（login/全局）是配置决策，未硬编码。
- **审批"暂停→恢复"未完全接入 Agent 主循环**：`ExecutionController`（Phase 2.7）已有 `APPROVAL_PENDING` 状态，但审批门当前是"阻止单次执行"，非"挂起整个 Agent 循环"（后者 Phase 11+ 或 Demo 阶段接线）。
- OAuth2 / 多级 RBAC（role→permissions）/ API Key 后置。

## 验证结果

- pytest：`127 passed` ✅（新增 11：auth 4 + auth_api 2 + approval 2 + ratelimit 3）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 78 source files` ✅
- git：P10.1–P10.4 共 4 个 commit（`cbf3904`→`1be3cd7`）✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  C[请求] --> A[JWT 认证]
  A -->|401 未认证| C
  A --> R[RBAC 角色检查]
  R -->|403 权限不足| C
  R --> L[限流令牌桶]
  L -->|429 超限| C
  L --> H[高危工具审批门]
  H -->|需审批| AP[人工 approve/deny]
  H -->|放行| E[执行]
```

## 当前不足（启下）

1. **没有前端**：这么多 API（认证/任务/SSE/Trace/审批）只能 curl 测，用户看不到。→ **Phase 11 Frontend**。
2. **存储是内存**：User/Approval/TokenBucket 重启即丢。→ Phase 12。
3. **限流未挂路由**、审批未挂起 Agent 循环、OAuth2/多级 RBAC 后置。
4. **整体还没有可视化 Demo**：三大 Demo（§21）尚未组装展示。→ Phase 11/14。

## 下一步

- Phase 11：Frontend（React + TS + Vite；参考 UI-TARS Desktop 风格 + `ui-ux-pro-max` 设计技能；Chat/Trace/Workflow/审批/图预览页面）。
- 前置依赖：✅ Phase 10 已就绪（REST + SSE + Trace + 认证/审批 API 齐全，前端可直接对接）。
