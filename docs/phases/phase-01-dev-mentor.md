s# Phase 01 模块详解（dev-mentor 讲解）

> 带徒弟模式：不只要"跑起来了"，还要理解**每一行为什么这么写、每个技术栈在这里扮演什么角色**。
> 本阶段代码量很小，但埋下了三个关键设计习惯：**应用工厂、配置外置、模型供应商抽象**。

---

## 0. 项目概览（先认识这个骨架）

```
📦 项目概览
├── 技术栈：Python 3.13 / FastAPI / pydantic-settings / pytest / ruff / mypy / uvicorn
├── 架构模式：后端服务（前端 React 后续接入），当前只有 HTTP 层
├── 目录结构：
│   backend/app/main.py        —— 入口，装配 FastAPI 应用
│   backend/app/core/config.py —— 配置 + 模型供应商注册表
│   backend/tests/             —— 测试
└── 数据流向：HTTP 请求 → FastAPI 路由 → handler → JSON 响应

💡 核心设计思想：把"应用怎么装配"（工厂）和"配置从哪来"（settings）分开，
   这样代码能测试、能换环境、能复用。这是后面 Agent Runtime 解耦思想的最小雏形。
```

---

## 1. FastAPI 应用工厂 `create_app()`

### 是什么 / 用来干什么
`create_app()` 是一个**函数**，调用它就会返回一个**组装好的 FastAPI 应用对象**。就像汽车工厂：你给一张订单，它吐出一台能上路的车，而不是你在路边手动拼一台。

### 类比
把 FastAPI 想象成**餐厅前台**：
- 你（客户端）发一个 HTTP 请求 = 顾客点单；
- FastAPI 的路由 = 不同服务窗口（`/api/health` 是"健康检查窗口"）；
- handler 函数 = 窗口后的厨师，做完把菜（JSON）端回来。

### 关键代码 + 逐行解释

```python
def create_app() -> FastAPI:
    settings = get_settings()                      # ① 先取配置（见第 2 节）

    app = FastAPI(title=settings.app_name, version=settings.app_version)  # ② 造空壳

    app.add_middleware(CORSMiddleware, allow_origins=["*"], ...)  # ③ 挂中间件

    @app.get("/api/health", tags=["system"])       # ④ 注册路由（装饰器）
    async def health() -> dict[str, str]:
        return {"status": "ok", ...}

    return app                                     # ⑤ 返回组装好的应用

app = create_app()                                 # ⑥ 模块加载时创建一个全局实例
```

### 为什么用"工厂函数"而不是直接 `app = FastAPI()`？（取舍）
| 写法 | 优点 | 缺点 |
|---|---|---|
| 直接 `app = FastAPI()`（模块级） | 简单 | 难测试（每次测都要用同一个全局 app），难复用（换配置要改代码） |
| **`create_app()` 工厂** | 每次调用得到**全新、干净**的 app；测试可传入不同配置 | 多一层函数调用 |

我们选工厂，因为后面每个测试都要 `create_app()` 造独立实例，避免测试之间互相污染。**这是"依赖注入"思想的第一步。**

### 技术栈在这里发挥的作用
- **FastAPI**：提供路由注册、请求解析、OpenAPI 文档（启动后访问 `/docs` 能直接看到所有接口并在线调试）。
- **CORSMiddleware**：让后续 React 前端（不同端口）能跨域访问。Phase 10 会把 `*` 收紧成白名单。

---

## 2. pydantic-settings 配置 `Settings` + `get_settings()`

### 是什么 / 用来干什么
`Settings` 把所有**可变配置**（端口、环境、应用名）集中到一个类里，值可以从**环境变量**覆盖。`get_settings()` 用 `@lru_cache` 保证**进程内只创建一次**（单例）。

### 类比
配置类 = 餐厅的**"经营参数表"**：营业时间、桌数、店名。这些不该写死在菜谱（业务代码）里，而是贴在门口（环境变量），换一家店（换环境）换张表即可，菜谱不用重印。

### 关键代码

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",          # 从 .env 文件读
        env_prefix="AGENTMESH_",  # 环境变量前缀
        extra="ignore",           # 忽略多余字段，不报错
    )
    app_name: str = "AgentMesh"   # 默认值；可被 AGENTMESH_APP_NAME 覆盖
    port: int = 8000

@lru_cache
def get_settings() -> Settings:
    return Settings()              # 第一次调用真正创建，之后复用缓存
```

### 三个关键点（取舍）
1. **`env_prefix="AGENTMESH_"`**：避免和系统/其它库的环境变量撞名。例如端口用 `AGENTMESH_PORT`，而不是裸的 `PORT`（太容易冲突）。
2. **`extra="ignore"`**：.env 里多写了没定义的变量不会崩，宽容一点更省心。
3. **`@lru_cache`**：`Settings()` 每调一次都会解析一次 .env；用缓存后整个进程只解析一次，省资源且保证"同一个配置对象"。

### 技术栈在这里发挥的作用
- **pydantic-settings**：在 **pydantic**（数据校验库）之上加了"从环境变量/.env 读配置"的能力。它保证 `port` 一定是 `int`（写错类型直接报错），这是普通 `os.environ` 做不到的。

---

## 3. 模型供应商注册表 `ModelProvider` / `DEFAULT_MODEL_PROVIDERS`

### 是什么 / 用来干什么
一个**清单**，记录"我们支持哪些大模型厂商、它们的 API 地址、各自有哪些模型"。这是本阶段唯一"面向未来"的代码——Phase 2 的模型客户端会直接从这里读取。

### 类比
像手机的**通讯录**：每个供应商（OpenAI/DeepSeek/Qwen）是一条联系人，`base_url` 是电话号码，`models` 是它能提供的"服务"。要换一家模型，改通讯录，不用改打电话的逻辑。

### 关键代码

```python
class ModelProvider(BaseModel):
    name: str
    base_url: str                    # 该厂商的 API 根地址
    models: tuple[str, ...] = ()     # 支持的模型 ID 列表

DEFAULT_MODEL_PROVIDERS = {
    "openai":   ModelProvider(name="openai",   base_url="https://api.openai.com/v1", ...),
    "deepseek": ModelProvider(name="deepseek", base_url="https://api.deepseek.com/v1", ...),
    "qwen":     ModelProvider(name="qwen",     base_url="https://dashscope.aliyuncs.com/compatible-mode/v1", ...),
}
```

### 核心洞察：为什么"兼容国内外主流模型"这么简单？
DeepSeek、Qwen（DashScope）、Moonshot、智谱 GLM 这些国内外厂商，**都提供 OpenAI 兼容的 `/chat/completions` 接口**——也就是说，它们的请求/响应格式和 OpenAI 几乎一模一样，只差 `base_url` 和 `model_id`。

所以我们的设计原则是：**换模型 = 换 `base_url` + `model_id`，一行业务代码都不用改。** 这就是为什么注册表里存的是 `base_url` 而不是各家私有 SDK。

### 技术栈在这里发挥的作用
- **pydantic `BaseModel`**：给 `ModelProvider` 加类型约束，写错字段名/类型会在启动时就暴露。

---

## 4. 健康检查端点 `GET /api/health`

### 是什么 / 用来干什么
一个最简单的接口：有人问"你还活着吗？"，服务回答"活着，我是 AgentMesh v0.1.0"。用于**运维探活**（负载均衡、Docker healthcheck、CI 冒烟）——Phase 12 的 `docker compose` 会用它做容器健康判断。

### 类比
就是餐厅门口那盏**"营业中"的灯**：你不需要点菜，看一眼灯亮没亮就知道店还开不开。

### 关键代码

```python
@app.get("/api/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name, ...}
```

- `@app.get(...)`：装饰器 = 给函数挂了个"标签"，告诉 FastAPI"有人 GET 这个地址就来找我"。
- `async def`：声明异步函数。现在 handler 里没有 IO 操作，async 还没发挥威力；**Phase 2 起，模型调用/工具调用都是异步 IO，async 会让单个服务同时处理多个请求**（类比：服务员同时跑多桌）。

### 技术栈在这里发挥的作用
- **FastAPI 路由 + Pydantic**：FastAPI 自动把返回的 `dict` 序列化成 JSON，并自动生成 `/docs` 在线文档。

---

## 5. 测试 `test_health.py`

### 是什么 / 用来干什么
不启动真实服务器，用 `TestClient` 直接"假装"发一个请求，断言返回内容正确。跑一次不到 0.3 秒，是"每阶段必须跑绿"的验证手段。

### 类比
`TestClient` = 不用真的开门营业，让"质检员"走到厨房内部，直接对着 `app` 喊一嗓子"来份健康检查"，看返回对不对。省了开服务器、占用端口这些麻烦。

### 关键代码

```python
from fastapi.testclient import TestClient
from app.main import app

def test_health() -> None:
    with TestClient(app) as client:      # 用真实 app，但不占端口
        resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["app"] == "AgentMesh"
```

### 技术栈在这里发挥的作用
- **TestClient（Starlette）**：跑 ASGI 应用的内存版，配合 `httpx`。
- **`pythonpath=["."]`（pyproject 里的 pytest 配置）**：让 pytest 从干净 checkout 直接 `import app`，**不依赖 `pip install`**。这保证了"任何机器 clone 下来就能测"。

> 📎 延伸知识：那条 `StarletteDeprecationWarning` 是说 Starlette 未来要把 `TestClient` 从 `httpx` 迁移到 `httpx2`。Phase 1 无需处理，等升级时再跟。

---

## 6. 完整数据流向（端到端）

```mermaid
sequenceDiagram
    participant C as 客户端(curl/浏览器)
    participant A as FastAPI app
    participant S as Settings(单例)
    C->>A: GET /api/health
    A->>S: get_settings()（第一次创建，之后缓存）
    S-->>A: 返回配置(app_name=AgentMesh)
    A->>A: 执行 health() handler
    A-->>C: 200 {"status":"ok","app":"AgentMesh",...}
```

当前是"请求 → 配置 → handler → 响应"的**单跳**。从 Phase 2 开始，这条链会变成"请求 → Runtime(事件流) → 模型/工具 → 事件流回推"，届时"事件流"会成为贯穿始终的主干。

---

## 7. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| `create_app()` 工厂 | 依赖注入（DI） | Phase 3 起，往 handler 注入 AgentService/DAO |
| `Settings` + `.env` | 12-Factor App 的"配置外置" | Phase 12 Docker 用环境变量区分环境 |
| `ModelProvider` 注册表 | 策略模式 / 工厂模式 | Phase 2 模型客户端按 `base_url` 造 client |
| `async def` | asyncio 并发 | Phase 2 起所有 IO 走 async |
| `TestClient` 内存测试 | 测试金字塔（单测层） | 每个 Phase 都靠它跑绿 |

---

## 下一步建议

1. **启动跑一下**：`cd backend && .venv\Scripts\python -m uvicorn app.main:app --reload`，浏览器开 `http://127.0.0.1:8000/docs` 看看 FastAPI 自动生成的接口文档。
2. **改一个配置试试**：`.env` 里写 `AGENTMESH_APP_NAME=MyMesh`，重启后看 `/api/health` 是否变了——亲身体会"配置外置"。
3. **进入 Phase 2**：先写 Runtime 契约层（`event/events.py`、`tool/base.py`、`operator/base.py`、`model/base.py` 四个纯抽象）。

有什么不明白的地方吗？
