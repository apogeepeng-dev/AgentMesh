# Phase 14 模块详解（dev-mentor 讲解）

> 带徒弟模式：这是最后一步——前面 13 个阶段造了一个完整的平台，但"酒香也怕巷子深"。
> Phase 14 做**展示**：README 架构图 + 简历素材 + 可演示 Demo。核心一句话：**代码写得好，还要让人（面试官）三分钟看懂你好在哪**。

---

## 0. 与前一阶段的承接（承上）

Phase 13 刚做完评估，项目功能上"完整"了。但打开 GitHub 仓库，README 还是 Phase 1 的老样子，没有简历素材，没有一条命令能演示的 Demo——面试官一眼看不出深浅。

Phase 14 收尾三件事：**README（门面）→ 简历/QA（求职弹药）→ Demo（可执行证明）**。

---

## 1. README：项目的"门面"

### 为什么架构图用 mermaid？
```mermaid
flowchart TD
  FE[React 前端] -->|REST/SSE| API[FastAPI Backend]
  ...
```

**mermaid 是纯文本**：进 git、可 diff、GitHub 直接渲染。贴一张 PNG 架构图，改一次架构就得重画一次图；mermaid 改了文字就更新。**架构图 = 面试第一道送分题**——面试官常问"讲讲你的架构"，此时有个图在手，边指边说。

### 核心亮点怎么写才不"空"？
```
- 自研 Agent Runtime（依赖倒置 + 事件流单一事实源 + 状态机）
```
每条亮点都**对应真实代码**：131 个测试、三策略引擎、17 种事件、stdio MCP 客户端……**写"我做了 X（有 Y 佐证）"，不写"我熟悉 X"的空话**。

---

## 2. RESUME.md：简历 Bullet 的写法

### 对比：空话 vs 具体
| ❌ 空话 | ✅ 具体（本项目的写法） |
|---|---|
| 熟悉 LangGraph | 用 LangGraph 实现 Supervisor 多智能体编排（Planner/…/Critic + refine 收敛） |
| 会用 FastAPI | 后端 FastAPI + SSE 流式 + JWT/RBAC/HITL/限流 |
| 了解 RAG | 实现 RAG：文档→分块→嵌入→向量检索→Agent 引用 |

**关键：动词 + 具体技术 + 量化佐证。** "自研 Runtime"比"会用框架"高级，"131 测试"比"写了很多测试"可信。

### 面试 QA 为什么值得背？
§34 的 10 个问题（Runtime/LangGraph 分工、事件流、三策略、MCP、成本、HITL…）**不是套路题，而是这 14 个阶段反复讲的核心**。你每写一个 Phase，dev-mentor 都解释过"为什么这么设计"——所以这些答案你**本来就懂**，RESUME.md 只是把它们整理成可背诵的形式。

---

## 3. Demo 脚本：可执行证明

### 为什么 Demo 脚本 = 最好的简历证据？
```bash
cd backend && .venv/Scripts/python -m scripts.demo_image_gen
```
一条命令跑出"生成→Critic 评分→refine→通过"的完整流程。**面试官问你"项目能跑吗？"——你直接跑给他看**，比任何口头描述都有说服力。

### 三个 Demo 各演示了什么架构能力
| Demo | 演示的能力 |
|---|---|
| 图像生成自检 | ImageProvider 抽象 + Critic VLM 评分 + refine 闭环（Phase 7） |
| 知识库问答 | RAG 管道 + knowledge_search 工具（Phase 8） |
| 高危审批 HITL | 审批门 + 阻止/放行（Phase 10） |

三个 Demo 分别覆盖"多模态 + 记忆 + 安全"三大卖点，**每个都对应一个简历 Bullet**。

### 一个诚实点：Demo 用 mock 模型
当前 Demo 用 mock 模型跑通，证明的是"链路正确"。接入真实模型（DeepSeek/Qwen）只需换 `ModelClient` 工厂——**这正是"依赖注入"的又一次兑现**，也是面试可以主动讲的点（"我用 mock 全量单测保证链路，真实模型一行工厂就换"）。

---

## 4. 完整收尾视角

```
README（门面）   → 面试官 3 分钟看懂架构
RESUME（弹药）   → 简历 Bullet + 面试 10 问
demo_*.py（证明） → 一条命令跑通三大卖点
```

三件套互相印证：**README 说能干什么，RESUME 说怎么讲，Demo 证明真能跑**。

---

## 5. 知识点连线（整个项目回顾）

14 个阶段串成一条线，每个阶段的"设计主张"都是同一个思想的延续：

| 思想 | 首次出现 | 贯穿 |
|---|---|---|
| 依赖倒置（引擎不依赖实现） | Phase 2 | ModelClient/Operator/ToolCallEngine/DAOFactory/ImageProvider/Embedder |
| 单一事实源 | Phase 2 | 事件流 → MessageHistory/Trace/持久化 |
| 策略模式 | Phase 2 | ToolCallEngine 三策略 |
| 组合根 / 工厂 | Phase 2 | AgentRunner、build_*_agent、create_client |
| 纯函数可测 | Phase 2 | 前端 parseSseEvents、后端 build_trace |

**这就是"架构一致性"**：不是 14 个零散的模块，而是一套设计思想反复落地 14 次。

---

## 6. 项目完成，下一步是你的事

功能上项目已完成（14 阶段全绿、131 测试、可演示）。剩下的是**"锦上添花"的迭代方向**（非必须）：

1. **接真实模型**：`.env` 配 `DEEPSEEK_API_KEY`，把 mock 换真，跑真实链路 + 真实评估。
2. **持久化**：DAO/Memory 接 PostgreSQL/Redis/Qdrant（compose 里已占位）。
3. **浏览器自动化**：Playwright Operator 做 Demo 2。
4. **录三个 Demo 视频**：启动 Docker，把三个 Demo 录屏，放进 README。

## 最后一句

这个项目最有价值的地方不是"用了 LangGraph/MCP/React"，而是**你亲手把"Agent Infra"从零搭了一遍**——Runtime、事件流、工具编排、多模态、记忆、观测、安全、评估，每一层都懂"为什么这么设计"。面试时，讲"我为什么这么分层"，比讲"我会用哪些框架"，高一个段位。

有什么不明白的地方吗？
