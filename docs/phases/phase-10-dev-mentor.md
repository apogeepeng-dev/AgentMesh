# Phase 10 模块详解（dev-mentor 讲解）

> 带徒弟模式：前面九个阶段把 Agent 系统造得"能用"，但 Phase 9 结尾我说了一句——**API 裸奔**。Phase 10 给它上锁。
> 核心一句话：**安全分四层——你是谁（认证）、你能干什么（授权）、危险动作谁点头（审批）、别把我刷爆（限流）。**

---

## 0. 与前一阶段的承接（承上）

Phase 9 让系统"可观测"，但安全是 0：任何人 `curl` 一下就能建任务、跑 Agent、查 Trace。Phase 5 埋了个伏笔——`Tool.requires_approval` 标记，但没人用它。

Phase 10 补上安全四件套，每件都对应 §15 的一条：
- **认证** → JWT + bcrypt
- **授权** → RBAC（user/admin）
- **审批** → HITL（`requires_approval` 终于派上用场）
- **限流** → 令牌桶

---

## 1. JWT：无状态的身份牌（§15 认证）

### 是什么 / 用来干什么
用户登录后，服务器发一个**签名的令牌**（JWT），之后每次请求带上它，服务器**验签**就知道"你是谁"，不用每次查数据库。

### 类比
JWT = 游乐园的**手环**。进门（登录）时验票、发手环；之后每个项目（请求）只要看手环上的章（验签）就放行，不用每次都回售票处（数据库）查票。手环上有"防伪章"（签名），伪造不了。

### 关键代码：access + refresh 双 token
```python
def create_access_token(subject, secret, expires_minutes=30):  # 短期
    return jwt.encode({"sub": subject, "type": "access", "exp": ...}, secret, algorithm="HS256")

def create_refresh_token(subject, secret, expires_days=7):     # 长期
    return jwt.encode({"sub": subject, "type": "refresh", "exp": ...}, secret, algorithm="HS256")
```

**为什么要两个？** access 短命（30 分钟），丢了损失小；refresh 长命（7 天），用来换新的 access。**短命的常用令牌 + 长命的只用来刷新**——这是"降低令牌泄露风险"的标准做法。

### 技术栈在这里发挥的作用
- **PyJWT**：JWT 的编码/解码/验签。选它是因为它**无状态**（token 自包含，服务器不存会话），水平扩展友好。
- **bcrypt**：密码哈希。**为什么不能明文/简单 hash？** 明文 = 数据库一泄露全裸；简单 hash（如 MD5）= 可被彩虹表秒破。bcrypt **加盐 + 慢哈希**（故意算得慢），让暴力破解成本极高。

---

## 2. RBAC：可组合的权限依赖（§15 授权）

### 关键设计：权限是"依赖"，不散落在每个 handler
```python
async def get_current_user(credentials, auth_service) -> User:
    ...  # 从 Bearer 头解析 token → 查用户

def require_role(role):
    async def dependency(user = Depends(get_current_user)):
        if user.role != role:
            raise HTTPException(403, "权限不足")
        return user
    return dependency
```

用法就一行：`user: Annotated[User, Depends(require_role(UserRole.ADMIN))]`——任何 handler 想"只许 admin 进"，加这一行就行。

**类比**：门禁卡。`get_current_user` = "刷工牌认人"，`require_role` = "这扇门只让经理进"。每个房间（handler）挂不同的门禁（依赖），不用在每个房间里写"检查你是不是经理"。

**这是 FastAPI 依赖注入的威力**：权限检查是**可组合、可复用**的，而不是复制粘贴到每个函数开头。

### 一个体现"细心"的点：`/me` 不泄露密码哈希
```python
@router.get("/me", response_model=UserPublic)  # UserPublic 没有 hashed_password
```
直接返回 `User` 会把 `hashed_password` 也带出去。用 `UserPublic` 这个"脱敏视图"——**安全就是这些细节堆出来的**。

---

## 3. HITL 审批：高危操作要人点头（§15 审批）

### 关键设计：审批门是"通用回调"，不耦合 auth
```python
class ToolProcessor:
    def __init__(self, ..., approval_gate: Callable[[str], Awaitable[bool]] | None = None):
        ...
    async def _execute(self, call):
        if self.tool_manager.requires_approval(call.name):
            allowed = await self.approval_gate(call.name) if self.approval_gate else False
            if not allowed:
                return ToolResult(..., error="需要人工审批")
        ...
```

**为什么审批门是"回调"而不是直接 import auth？** 因为 `ToolProcessor` 在 `runtime/`（引擎层），`auth/` 在 server 层。引擎层 **不该依赖** server 层——否则引擎就没法独立测试/复用了。所以引擎只声明"我有个审批门，你给我一个判断函数"，**审批逻辑由外层注入**。这就是 §3.3 的"引擎与编排/服务解耦"在安全上的延续。

### 完整闭环
```
高危工具 → ToolProcessor 查 gate → 未批准 → 返回"需要人工审批"
→ ApprovalService.request() 创建 pending → 人通过 API approve
→ 再次调用 → gate 返回 True → 执行
```

**类比**：银行大额转账。柜员（ToolProcessor）看到大额（requires_approval），不直接办，先递单子给经理（request pending）；经理签字（approve）后，柜员才办。

---

## 4. 令牌桶限流：别把我刷爆（§15 限流）

### 是什么 / 用来干什么
防止单个用户/客户端用高频请求刷爆服务。令牌桶算法：每个 key 一个"桶"，桶里放令牌，**匀速补充**；每个请求取一个令牌，取不到就拒绝（429）。

### 关键代码
```python
class TokenBucket:
    def allow(self, key) -> bool:
        now = time.monotonic()
        current = min(capacity, self._tokens.get(key, capacity) + (now - last) * refill_rate)  # 匀速补充
        if current >= 1: 
            self._tokens[key] = current - 1
            return True
        return False
```

### 类比
令牌桶 = 水桶下面开个小孔（匀速滴水 = 补充令牌）。请求来舀一瓢（取令牌），桶里有水就放行，舀空了（桶空）就 429。**匀速补充**保证了"允许突发，但长期平均速率有上限"。

### 技术栈在这里发挥的作用
- **`time.monotonic()`**：单调时钟（不受系统时间调整影响），计算补充量用。

---

## 5. 完整安全数据流（端到端）

```mermaid
flowchart LR
  C[请求] --> A[JWT 认证]
  A -->|"401 未认证"| C
  A --> R[RBAC 角色检查]
  R -->|"403 权限不足"| C
  R --> L[限流令牌桶]
  L -->|"429 超限"| C
  L --> H[高危工具审批门]
  H -->|"需审批"| AP[人工 approve/deny]
  H -->|"放行"| E[执行]
```

---

## 6. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| JWT access/refresh | 无状态认证 | Phase 12 生产密钥管理 |
| bcrypt 加盐慢哈希 | 密码学最佳实践 | 全程 |
| 依赖注入做权限 | 组合式中间件 | Phase 11 前端鉴权头 |
| 审批门回调 | 依赖倒置（引擎不依赖 server） | Phase 11 审批页面 |
| 令牌桶 | 流量整形 | Phase 12 Redis 分布式限流 |

---

## 7. 当前不足（启下）

1. **没有前端**：认证/任务/SSE/Trace/审批一大堆 API，用户只能 `curl` 看。→ **Phase 11 Frontend**。
2. **存储是内存**：用户/审批/令牌桶重启即丢。→ Phase 12 Redis/PG。
3. **限流未挂路由**、**审批未挂起 Agent 循环**（只阻止单次执行）、OAuth2/多级 RBAC 后置。
4. **缺可视化 Demo**：三大 Demo（§21）尚未组装。→ Phase 11/14。

## 下一步建议

1. **亲手验一把安全**：启动服务，`curl /api/tasks`（不带 token）看是不是 401；注册 → 拿 token → 再 curl 看是不是 200——体会"锁"从无到有。
2. **读 `test_auth_api.py`**：401/403/200 三种情况全覆盖，是"未授权拒绝"的可执行规格。
3. **进入 Phase 11**：做前端，让这些 API 有脸了（参考 UI-TARS 风格 + `ui-ux-pro-max`）。

有什么不明白的地方吗？
