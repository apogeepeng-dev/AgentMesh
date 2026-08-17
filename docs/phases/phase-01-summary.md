# Phase 01 总结

> 项目骨架。项目名 **AgentMesh**，根目录 `E:\code\AgentMesh`。

## 完成内容

### 新建文件

| 文件 | 职责 |
|---|---|
| `backend/pyproject.toml` | 依赖与工具链（pytest / ruff / mypy）配置 |
| `backend/app/main.py` | FastAPI 应用工厂 + `/api/health` |
| `backend/app/core/config.py` | pydantic-settings 配置 + 模型供应商注册表 |
| `backend/app/core/__init__.py` | 包标记 |
| `backend/app/__init__.py` | 包标记 |
| `backend/tests/test_health.py` | 健康检查冒烟测试 |
| `backend/tests/__init__.py` | 测试包标记 |
| `backend/.env.example` | 环境变量示例 |
| `.gitignore` | 忽略规则 |
| `README.md` | 项目说明 + 快速开始 |
| `docs/PROJECT_PLAN.md` / `docs/BUILD_RULES.md` | 从 `E:\code\docs` 同步入项目 |

### 关键接口 / 类

- `create_app() -> FastAPI`：应用工厂（可测试、可复用）
- `Settings(BaseSettings)`：全局配置（env 前缀 `AGENTMESH_`）
- `ModelProvider(BaseModel)` + `DEFAULT_MODEL_PROVIDERS`：模型供应商注册表（OpenAI / DeepSeek / Qwen）
- `GET /api/health`：健康检查

### 关键设计决策

- 用**应用工厂** `create_app()` 而非模块级 `app`，便于测试注入（`app = create_app()` 仍导出全局实例）。
- 模型供应商注册表**从 Phase 1 就落地**，直接回应"兼容国内外主流模型"需求；Phase 2 的模型客户端直接复用它。
- 配置用 pydantic-settings + `@lru_cache` 单例，env 前缀 `AGENTMESH_`。
- pytest 配 `pythonpath=["."]`，测试无需安装即可从干净 checkout 运行。

## 验证结果

- 导入检查：`app.title == "AgentMesh"`，路由含 `/api/health`、`/docs` 等 ✅
- pytest：`1 passed` ✅（1 条 Starlette deprecation warning，无害）
- ruff：`All checks passed!` ✅
- uvicorn 启动 + `curl /api/health` → `{"status":"ok","app":"AgentMesh","version":"0.1.0","environment":"development"}` 200 ✅
- git commit：`8167948 phase(01): 项目骨架 — FastAPI + 配置 + 健康检查` ✅

## 数据流（本阶段视角）

```mermaid
flowchart LR
  Client[curl / 浏览器] -->|GET /api/health| App[FastAPI app]
  App --> Settings[get_settings 单例]
  Settings --> Health[health() handler]
  Health -->|JSON 200| Client
```

目前只有一条静态路径；真正的"事件流驱动"从 Phase 2 开始。

## 下一步

- Phase 2：Agent Runtime（先契约层：event / tool / operator / model 抽象）。
- 前置依赖：无（Phase 1 已就绪）。
