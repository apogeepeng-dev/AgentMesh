# Phase 03 总结

> FastAPI Backend：把 Phase 2 的 Runtime Agent 接到 HTTP 上——Task/Session、run 端点、SSE 流、事件回放（断线重连）。模型客户端从"抽象契约"落地为真实实现。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `runtime/model/openai.py` | `OpenAICompatibleClient`：填 `ModelClient.chat`（httpx POST `/chat/completions`） |
| `runtime/model/resolver.py` | `resolve_model` / `create_client`：注册表解析 base_url + 环境变量 api_key |
| `dao/entities.py` | `Task`/`TaskStatus`/`Session`/`StoredEvent` 数据实体 |
| `dao/repositories.py` | `TaskRepository`/`SessionRepository`/`EventStore` 抽象 + 内存实现 |
| `dao/factory.py` | `DAOFactory` + `InMemoryDAOFactory` |
| `services/agent_service.py` | `AgentSession`（会话包装器）+ `AgentService`（桥接） |
| `api/schemas.py` | `TaskCreate`/`SessionCreate` 请求 schema |
| `api/deps.py` | `get_dao_factory`/`get_agent_service` 依赖注入单例 |
| `api/routes/tasks.py` | 任务路由：创建/查询/运行/SSE 流/事件回放 |
| `api/routes/sessions.py` | 会话路由：创建/列出 |

### 修改文件

- `runtime/event/bus.py`：新增 `is_streaming_event_type`（streaming 事件不持久化）
- `app/main.py`：注册 tasks/sessions 路由
- `pyproject.toml` / `environment.yml`：httpx 加入运行时依赖

### 关键接口 / 类

- `OpenAICompatibleClient(base_url, api_key, transport=...)`：`chat(request) -> dict`
- `resolve_model(model_id, provider=None) -> AgentModel`、`create_client(model) -> OpenAICompatibleClient`
- `DAOFactory`：`task_repository()` / `session_repository()` / `event_store()`
- `EventStore.append/get_events(after_seq)/latest_seq`（per-task 单调 seq）
- `AgentSession.start()`（后台 run）+ `queue`（SSE 推流）
- `AgentService.create_task/get_task/list_tasks/run_task/get_queue/replay`
- `POST /api/tasks`、`POST /api/tasks/{id}/run`(202)、`GET /api/tasks/{id}/stream`(SSE)、`GET /api/tasks/{id}/events?after=`、`GET/POST /api/sessions`

### 关键设计决策

1. **OpenAI 兼容协议落地**：`OpenAICompatibleClient` 实现 Phase 2 的 `ModelClient` 抽象，换模型 = 换 `base_url` + `model_id` + `api_key`，业务零改动。
2. **Repository 模式 + 工厂**：`DAOFactory` 抽象 + 内存实现，Phase 4+ 换 PostgreSQL 只换工厂，服务层不动。
3. **AgentSession 是"会话包装器"（§8.2）**：放在 server 层，`Agent` 不持有 Session——严格遵循"Runtime 内核与编排/服务解耦"。
4. **同步→异步桥接**：事件订阅回调是同步的，持久化/推流是异步的，用 `asyncio.Queue` + drain 任务解耦。
5. **seq 支撑断线重连**：`AgentSession` 分配 per-task 单调 seq，live 流与回放共用同一 seq，`events?after=` 精准续传。
6. **durable vs streaming**：streaming 事件（4 种）只推流不落库（可丢弃），durable 事件才持久化。
7. **依赖注入**：`client_factory`/`operator_factory` 可注入——测试注入 mock 模型，生产注入真实 client。
8. **`Annotated[.., Depends(..)]`**：FastAPI 现代写法，规避 ruff B008 的 `Depends` 默认值反模式。

### 说明（诚实记录的范围取舍）

- **controllers 层暂并入 routes**：§8.1 的"薄控制"在 MVP 阶段由路由处理器直接承担，后续复杂了再拆。
- **文件上传 `POST /api/files` 未做**：留给 Phase 6（多模态）/Phase 8（RAG）一并处理。
- **PostgreSQL 未接**：内存 DAO 先跑通链路，Phase 4 引 Alembic + asyncpg 替换。
- **WebSocket 未做**：§8.4 明确 MVP 用 SSE + REST 控制端点替代，WS 后置。

## 验证结果

- pytest：`69 passed` ✅（新增 18：模型客户端 8 + DAO 4 + 服务 3 + API 集成 3）
- ruff：`All checks passed!` ✅
- mypy：`Success: no issues found in 43 source files` ✅
- git：P3.1–P3.4 共 4 个 commit（`31a3849`→`fe107f5`）✅

### 遇到并解决的问题

- ruff B008：`Depends(...)` 不能做参数默认值 → 改用 `Annotated[.., Depends(..)]`。
- 参数顺序：无默认值的 `Depends` 参数必须排在带默认值参数前（Python 语法约束）。
- 后台任务生命周期测试：`TestClient` 每个请求独立事件循环，`asyncio.create_task` 不跨请求存活 → 改用 `httpx.AsyncClient + ASGITransport`（共享测试事件循环）验证。

## 数据流（本阶段视角）

```mermaid
sequenceDiagram
    participant C as Client
    participant R as FastAPI Route
    participant S as AgentService
    participant AS as AgentSession
    participant A as Runtime Agent
    participant E as EventStore

    C->>R: POST /api/tasks
    R->>S: create_task
    C->>R: POST /api/tasks/{id}/run
    R->>S: run_task
    S->>AS: start()（asyncio 后台）
    AS->>A: run(goal)
    A->>AS: 事件（同步订阅回调）
    AS->>E: durable 落库（分配 seq）
    AS->>AS: queue 推流
    C->>R: GET /api/tasks/{id}/stream（SSE）
    R->>AS: 读 queue
    AS-->>C: data: {seq,type,data,...}
    C->>R: GET /api/tasks/{id}/events?after=N
    R->>S: replay
    S->>E: get_events(after)
    E-->>C: durable 事件（seq > N）
```

## 下一步

- Phase 4：LangGraph Multi-Agent（WorkflowState + orchestrator 图 + 节点薄壳 + checkpoint）。
- 前置依赖：✅ Phase 3 已就绪（Agent 可经 HTTP 运行 + 事件可流式/回放）。
