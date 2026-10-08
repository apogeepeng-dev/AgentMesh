# 怎么跑评测（从零开始）

> 目标：让任何人在一台干净的机器上，按本文档一步步跑出**可对比、可追溯**的检索评测数字。
> 相关背景与踩坑记录见 [../ITERATIONS.md](../ITERATIONS.md)；报告含义见 [README.md](README.md)。

---

## 0. 一次性准备

### 0.1 Python 环境

```powershell
cd E:\code\AgentMesh\backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"          # 基础依赖
.venv\Scripts\python.exe -m pip install qdrant-client        # 向量库
.venv\Scripts\python.exe -m pip install sentence-transformers # 真实 embedding（会带 torch，较大）
```

> `sentence-transformers` 已登记在 `pyproject.toml` 的 `[project.optional-dependencies].rag`，
> 也可以 `pip install -e ".[dev,rag]"` 一次装完。
> **只想跑基线（不需要模型）的话，前两步就够，跳过 sentence-transformers。**

### 0.2 放源文档

把 PDF / txt / md 放进 `backend/data/raw/docs/`（该目录在 `.gitignore` 内，**需自备、不会进仓库**）。

企业受控文档不要提交到 git；建议只在本地放。

### 0.3 生成标注集（评测的"标准答案"）

```powershell
$env:PYTHONIOENCODING="utf-8"
# bge/LLM 出题需要模型 key；用 DeepSeek 需在 backend/.env 配 DEEPSEEK_API_KEY
.venv\Scripts\python.exe -m scripts.build_evalset --per-doc 8
# 产物：backend/data/evalset/lims.jsonl（含 doc_id / 标注原文 / 生成方式 / 是否人工审核）
```

> 标注集是**模型自动生成、未经人工审核**的（`reviewed=false`）。它适合做版本间对比，
> 不适合当对外宣称的绝对效果。想提高可信度：抽检若干条并把 `reviewed` 置为 `true`。

### 0.4 模型权重（只在用 bge-m3 时需要）

首次运行会自动下载 `BAAI/bge-m3`（约 2.2GB）到 `backend/data/models/`。国内网络建议先设镜像：

```powershell
$env:HF_ENDPOINT="https://hf-mirror.com"
```

> 两个已知坑（已在代码里兜底，但知道有好处）：
> 1. 镜像站不支持 HuggingFace 的 Xet 存储后端 → 代码里已 `HF_HUB_DISABLE_XET=1`。
> 2. bge-m3 的权重文件是 `pytorch_model.bin`，**不是** `model.safetensors`——
>    自己写下载脚本时别按惯例过滤 `*.safetensors`，否则会"下载成功但只有 40MB"。

---

## 1. 跑评测：一条命令

```powershell
cd backend
$env:PYTHONIOENCODING="utf-8"

.venv\Scripts\python.exe -m scripts.run_eval_suite --list      # 先看有哪些配置
.venv\Scripts\python.exe -m scripts.run_eval_suite             # 跑全部（首次约 10 分钟）
.venv\Scripts\python.exe -m scripts.run_eval_suite --fast      # 只跑不需要模型的（秒级）
.venv\Scripts\python.exe -m scripts.run_eval_suite --only bge-fixed
```

它会做四件事：

1. **检查前置条件**（缺文档/缺标注/缺依赖 → 直接告诉你补什么，不会中途抛栈）
2. **解析语料一次**（6 篇 PDF 含 175 页的报告，抽取约 90 秒；只解析一次）
3. **逐个跑配置**，每个配置落一份完整报告到 `docs/evals/`
4. **打印对照表**并写入 `docs/evals/COMPARISON-<时间戳>.md`

自带三个配置：

| key | 说明 | 是否需要模型 |
|---|---|---|
| `baseline` | 字符哈希 + 定长切块 + 内存向量库（占位基线） | 否，秒级 |
| `bge-fixed` | bge-m3 + 定长切块 + Qdrant | 是 |
| `bge-structure` | bge-m3 + 结构感知章节切块 + Qdrant | 是 |

### 典型输出

```
========================================================================
评测矩阵：baseline, bge-fixed, bge-structure
========================================================================
[1/3] 解析语料：...\backend\data\raw\docs
      [纳入] LIMS实验室资质使用手册.pdf  8636 字
      [排除] 吉利LIMSECV计划操作指南.pdf  文字页占比 47% 低于门槛 60%（正文主体为图片）
      纳入 5 篇 / 共 213690 字
[2/3] 加载标注：24 条（24 条未人工审核）
[3/3] 跑 3 个配置
      (1/3) baseline … R@5=0.2917 MRR=0.1806（0s）
      (2/3) bge-fixed … R@5=0.7917 MRR=0.5590（180s）
      (3/3) bge-structure … R@5=0.7083 MRR=0.5847（171s）

配置                chunk     R@1     R@3     R@5     MRR    nDCG  HitRate      随机基线    未命中
-----------------------------------------------------------------------------------------
baseline            476  0.1250  0.2083  0.2917  0.1806  0.2080   0.2917    0.0105     17
bge-fixed           476  0.4167  0.6667  0.7917  0.5590  0.6173   0.7917    0.0105      5
bge-structure       546  0.2917  0.5833  0.7083  0.5847  0.8150   0.7083    0.0092      7
```

---

## 2. 只跑单个配置（想看细节时用）

```powershell
# 基线（不需要模型，秒级）
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder hashing --chunking fixed

# 当前最优
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder bge-m3 `
    --chunking fixed --vector-store qdrant --qdrant-path data/qdrant_eval

# 结构感知切块（可调 token 上限与重叠）
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder bge-m3 `
    --chunking structure --max-tokens 500 --overlap 50 `
    --vector-store qdrant --qdrant-path data/qdrant_eval
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--corpus real\|synthetic` | real=真实文档；synthetic=内置合成语料（不需要任何文件，快） |
| `--embedder hashing\|bge-m3` | 换 embedding |
| `--chunking fixed\|structure` | 定长 vs 章节感知切块 |
| `--max-tokens N` | 结构切块的 chunk 上限（token 估算） |
| `--overlap N` | 重叠量（两种切块下都是"重叠量"） |
| `--chunk-size N` | 定长切块的窗口大小 |
| `--vector-store memory\|qdrant` | 向量库；qdrant 默认每次先清集合（防止旧数据污染） |
| `--qdrant-path` / `--qdrant-url` | 本地持久化目录 / 服务端地址 |
| `--k N` | 主口径；报告里始终附 k=1/3/5 扫描 |

---

## 3. 怎么读结果

**先看随机基线，再看指标。** 报告「总览」里有一行 `随机基线 Recall@k（估算）`：

- 若 Recall@5 与随机基线差距很小（比如 0.30 vs 0.25），这个数字**说明不了任何事**；
- 差距越大越可信。当前语料随机基线约 `0.01`，所以 0.79 是真实信号。

**Recall 高 ≠ 排序好。** `bge-structure` 的 Recall@5 更低（0.7083 vs 0.7917）但 MRR/nDCG 更高，
说明它把对的 chunk 排得更靠前，只是 k=5 内覆盖到的标注更少。两个指标要分开看。

**看 badcase 段。** 报告「未完全命中的查询」会列出每条查询**未覆盖的标注原文**——
那是最直接的改进线索。

---

## 4. 常见问题

| 现象 | 原因与处理 |
|---|---|
| `缺少语料目录 .../data/raw/docs` | 按 0.2 放文档 |
| `缺少标注集 .../data/evalset/lims.jsonl` | 按 0.3 生成 |
| `缺少 sentence-transformers` | `pip install sentence-transformers`，或先跑 `--only baseline` |
| 模型下载卡住 / 失败 | 设 `$env:HF_ENDPOINT="https://hf-mirror.com"`；确认 `HF_HUB_DISABLE_XET=1` 未被覆盖 |
| 某篇文档没进语料 | 看开头打印的 `[排除]` 原因：文字页占比不足（正文是图片）或扫描件无文字层 |
| 指标突然变好/变差 | 先核对报告「评测配置」段的 embedding/切块/向量库是否与上次一致——**不同配置的数字不能直接比** |
| 第二次跑结果变了 | 确认没有手动传 `--qdrant-reuse`（复用会残留上一次的点） |

---

## 5. 把它当成回归测试用

```powershell
# 合成语料套件：不需要任何外部文件，用来验证"评测器本身没坏"
.venv\Scripts\python.exe -m scripts.run_eval --corpus synthetic
```

改动检索/切块代码后，先跑合成套件（秒级）确认评测管线正常，再跑真实套件看效果。
