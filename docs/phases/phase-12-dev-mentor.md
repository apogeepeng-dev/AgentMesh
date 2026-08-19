# Phase 12 模块详解（dev-mentor 讲解）

> 带徒弟模式：前 11 个阶段造了前后端，但都只能本地手动起。Phase 12 做"一键起"——**Docker 容器化**。
> 核心一句话：**把"在我机器上能跑"变成"任何机器一条命令能跑"**。

---

## 0. 与前一阶段的承接（承上）

Phase 11 前端要 `npm run dev`，Phase 3 后端要 `uvicorn`，数据库要自己装。换台机器、换个人，光配环境就要半天，而且"我这能跑你那儿报错"。

Phase 12 解决"环境一致性"：把每个服务装进容器（Dockerfile），再用 compose 编排成一组（`docker compose up` 一键起）。

---

## 1. Docker 是什么：给服务"打包成箱子"

### 是什么 / 用来干什么
Docker 把"代码 + 依赖 + 运行环境"打成一个**镜像**，在任何装了 Docker 的机器上都能**原样运行**。

### 类比
Docker 镜像 = **集装箱**。你（开发）在工厂把货物（代码+依赖）装进标准集装箱，海运（部署）到任何港口（任何机器），打开（`docker run`）就是一模一样的东西。没有 Docker，就像散装货——每到一个港口都得重新打包，还容易磕坏。

---

## 2. Dockerfile：怎么写"装箱清单"

### 后端 Dockerfile（单阶段，够用）
```dockerfile
FROM python:3.12-slim          # 基础镜像：最小 Python 环境
WORKDIR /app
COPY app/ ./app/               # 只拷贝源码（.dockerignore 排除 .venv/tests）
RUN pip install --no-cache-dir ...   # 装依赖
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--app-dir", "/app"]
```

### 前端 Dockerfile（多阶段构建）
```dockerfile
FROM node:20-alpine AS build    # 阶段1：构建
RUN npm ci && npm run build     # 产出 dist/

FROM nginx:alpine               # 阶段2：运行（不含 node）
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
```

### 关键设计：为什么前端要"多阶段"？
构建需要 Node（几十 MB + node_modules 上百 MB），但**运行只需要静态 HTML/JS**（几 KB）+ nginx。多阶段构建让**最终镜像只有 nginx + 静态文件**，不含 node——体积小、攻击面小、启动快。

**类比**：多阶段构建 = 厨房里做完菜，只把**成品**端上桌，锅碗瓢盆（node）留在厨房，不上桌。

### 技术栈在这里发挥的作用
- **`python:3.12-slim` / `node:20-alpine` / `nginx:alpine`**：都是"精简版"基础镜像（slim/alpine 表示砍掉了不必要的东西），镜像更小、更快。

---

## 3. docker-compose：一次编排多个"箱子"

### 是什么 / 用来干什么
一个系统有多个服务（api、frontend、数据库、缓存），每个都要起。compose 用一份 YAML 描述**所有服务 + 它们的关系**，`docker compose up` 一次全起。

```yaml
services:
  api:
    build: ./backend
  frontend:
    build: ./frontend
    depends_on: [api]          # 先起 api 再起 frontend
  postgres:
    image: postgres:16-alpine   # 直接用官方镜像，不自己 build
```

### 关键设计：服务之间怎么通信？
compose 里每个服务有个**名字**（`api`、`postgres`），同一个网络里，其它服务直接用名字访问它——所以 nginx 里写 `proxy_pass http://api:8000`，**不用写 IP**。compose 内部的 DNS 自动把"名字"解析成"容器地址"。

**类比**：compose 里的服务名 = 公司内线分机号。你说"打给 api 分机"，不用记它的实际 IP。

---

## 4. nginx 反向代理 + SSE 的特殊处理（§27 重点）

### 关键代码
```nginx
location /api/ {
    proxy_pass http://api:8000;
    proxy_buffering off;           # ★ SSE 关键
    proxy_set_header X-Accel-Buffering no;
    proxy_read_timeout 3600s;      # 长连接不超时
}
```

### 为什么 SSE 要 `proxy_buffering off`？
nginx 默认会把上游（后端）的响应**攒到一定量再一次性发给客户端**（缓冲）。普通 HTTP 没事，但 SSE 是**实时逐条推事件**——如果 nginx 缓冲，事件就"卡"在 nginx 里，前端半天收不到一条，实时性全毁。

`proxy_buffering off` = 后端推一条，nginx 立刻转一条。**这是 SSE 部署的经典坑**，§27 专门标注了。

**类比**：缓冲 = 快递站攒一批再派送（普通包裹无所谓）；SSE = 急诊监护仪的实时心跳，必须**响一下立刻传一下**，不能攒着。

---

## 5. 健康检查：让 Docker 知道"容器还活着"

```yaml
api:
  healthcheck:
    test: ["CMD", "python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]
```

**为什么需要？** Docker 默认只判断"进程在不在"，进程在 ≠ 服务正常（可能死锁/起不来）。健康检查主动**探活**（打 `/api/health`，Phase 1 就埋好的端点），服务真正常才算健康。compose 的 `depends_on` 配合健康检查，能保证"前端等后端真正就绪才启动"。

---

## 6. 完整数据流（端到端）

```
浏览器 → nginx(:80)
         ├─ /        → 前端静态（React build）
         └─ /api/    → api:8000（uvicorn，SSE proxy_buffering off）
api →（将来接）postgres / redis
```

---

## 7. 知识点连线（延伸到后续阶段）

| 本阶段写法 | 更大的技术体系 | 后续何时用 |
|---|---|---|
| Docker 镜像 | 环境一致性 / 可复现 | Phase 14 Demo 部署 |
| 多阶段构建 | 镜像瘦身 | Phase 13/14 加真实依赖 |
| compose 服务编排 | 微服务部署 | Phase 14 加 qdrant/comfyui |
| SSE proxy_buffering off | 流式部署 | Phase 14 真实模型流式 |
| 健康检查 | 运维探活 | 全程 |

---

## 8. 当前不足（启下）

1. **数据库没接**：compose 里的 postgres/redis 是"空箱子"，后端代码仍用内存。→ Phase 13/14 接持久化。
2. **真实模型没接**：Agent 用 mock 模型，Demo 是假结果。→ Phase 13/14。
3. **没有评估**：无 benchmark、成功率/成本/latency 报告。→ **Phase 13 Evaluation**。
4. **build/up 没实测**：本阶段 Docker Desktop 未运行，`docker compose config` 校验过但没真正起过。→ 需启动 Docker Desktop 后 `docker compose up` 验证。

## 下一步建议

1. **启动 Docker Desktop 后亲手起一次**：`docker compose up --build`，浏览器开 `http://localhost`，验证前端能访问、`/api/health` 能通——把"语法正确"升级成"真能跑"。
2. **读 `frontend/nginx.conf`**：SSE 的 `proxy_buffering off` 三行是部署 SSE 系统的关键，面试常问。
3. **进入 Phase 13**：做评估，量化系统"到底行不行"。

有什么不明白的地方吗？
