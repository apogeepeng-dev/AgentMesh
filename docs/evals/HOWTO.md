# 怎么跑评测（从零开始 · conda 环境）

> 目标：在一台干净的机器上，按本文档一步步跑出**可对比、可追溯**的检索评测数字。
> 相关背景与踩坑记录见 [../ITERATIONS.md](../ITERATIONS.md)；报告含义见 [README.md](README.md)。
>
> 本文档统一使用 **conda 环境**（与 `backend/environment.yml` 一致）。
> 若你用的是别的环境管理方式，把 `python -m ...` 前面的激活步骤换成你自己的即可。

---

## 0. 一次性准备

### 0.1 创建并激活 conda 环境

```powershell
# 在项目根目录 E:\code\AgentMesh 下执行（不必先 cd 到 backend）
conda env create -f backend/environment.yml
conda activate agentmesh
```

依赖清单以 `backend/environment.yml` 为准（它同步自 `backend/pyproject.toml`），
包含本次评测需要的三样东西：

| 用途 | 包 |
|---|---|
| PDF 解析 | `pypdf`（MIT；刻意不用 AGPL 的 PyMuPDF） |
| 向量库 | `qdrant-client`（本地进程内模式 + server 模式共用） |
| 真实语义 embedding | `sentence-transformers`（会拉入 torch CPU 版） |

> **只想跑基线**（不需要模型）的话，可以把 `environment.yml` 里的
> `sentence-transformers` 一行删掉再建环境——那样秒级就能建好，评测仍可跑 `--only baseline`。

### 0.2 放源文档

把 PDF / txt / md 放进 `backend/data/raw/docs/`。

该目录在 `.gitignore` 内（**需自备、不会进仓库**）。企业受控文档请只放本地，不要提交。

### 0.3 生成标注集（评测的"标准答案"）

```powershell
cd backend
$env:PYTHONIOENCODING="utf-8"          # Windows 控制台中文输出需要

# 出题需要模型 key：在 backend/.env 里配 DEEPSEEK_API_KEY
python -m scripts.build_evalset --per-doc 8
```

产物：`backend/data/evalset/lims.jsonl`（含 `doc_id` / 标注原文 / 生成方式 / 是否人工审核）。

> 标注是**模型自动生成、未经人工审核**的（`reviewed=false`）。它适合做版本间对比，
> 不适合当对外宣称的绝对效果。想提高可信度：抽检若干条并把 `reviewed` 置为 `true`。

### 0.4 模型权重（只在用 bge-m3 时需要）

首次运行会自动下载 `BAAI/bge-m3`（约 **2.2GB**）到 **HuggingFace 标准缓存**：

| 平台 | 默认路径 |
|---|---|
| Windows | `%USERPROFILE%\.cache\huggingface\hub\models--BAAI--bge-m3\` |
| Linux / macOS | `~/.cache/huggingface/hub/models--BAAI--bge-m3/` |

想换位置：设 `HF_HOME`，或给 `BgeM3Embedder(cache_dir=...)` / 环境变量 `AGENTMESH_MODEL_CACHE` 指定目录。

国内网络建议先设镜像：

```powershell
$env:HF_ENDPOINT="https://hf-mirror.com"
```

> **三个已知坑（代码里已兜底两个，但知道有好处）**：
> 1. 镜像站不支持 HuggingFace 的 Xet 存储后端 → `BgeM3Embedder` 内部已 `HF_HUB_DISABLE_XET=1`。
> 2. bge-m3 的权重文件是 `pytorch_model.bin`，**不是** `model.safetensors`——
>    自己写下载脚本时别按惯例过滤 `*.safetensors`，否则会"下载成功但只有 40MB"。
> 3. **不要手工凑一个"项目内缓存目录"**：分几趟按 `allow_patterns` 下载很容易漏掉
>    `model.safetensors`，得到一个看起来完整、实际缺文件的副本，之后库会去远端反复重试并报
>    SSL 错误（实测踩过，最终只能整个删掉重下）。要自定义位置就用 `snapshot_download`
>    一次性拉全量。

---

## 1. 跑评测：一条命令

```powershell
conda activate agentmesh
cd backend
$env:PYTHONIOENCODING="utf-8"

python -m scripts.run_eval_suite --list        # 先看有哪些配置
python -m scripts.run_eval_suite --fast         # 只跑不需要模型的（秒级）
python -m scripts.run_eval_suite                # 跑全部（首次约 10 分钟）
python -m scripts.run_eval_suite --only bge-fixed
```

它会做四件事：

1. **检查前置条件**（缺文档 / 缺标注 / 缺依赖 → 直接告诉你补什么，不会中途抛栈）
2. **解析语料一次**（6 篇 PDF 含一份 175 页报告，抽取约 90 秒；只解析一次）
3. **逐个跑配置**，终端只留一行关键数字
4. **输出一张对照图 PNG** 到 `docs/evals/charts/`

> **主产物是图，不是在终端打印。** 三个开关按需加：
> | 开关 | 作用 |
> |---|---|
> | `--chart <路径>` / `--no-chart` | 自定义图片路径 / 不出图 |
> | `--table` | 额外在终端打印对照表与条形图 |
> | `--report` | 额外写出逐配置的完整 Markdown 报告与对照表 |
>
> 中文字体已自动探测（Microsoft YaHei / SimHei / Noto Sans CJK …）；万一系统一个中文字体都没有，
> 图里的标签会自动退回英文并告警——**不会给你一张满是方框的图**。

自带三个配置：

| key | 说明 | 是否需要模型 |
|---|---|---|
| `baseline` | 字符哈希 + 定长切块（占位基线） | 否，秒级 |
| `bge-fixed` | bge-m3 + 定长切块 | 是 |
| `bge-structure` | bge-m3 + 结构感知章节切块 | 是 |

### 典型输出（默认：只在终端呈现）

```
========================================================================
评测矩阵：baseline, bge-fixed, bge-structure
========================================================================
[1/3] 解析语料：...\backend\data\raw\docs
      [纳入] LIMS实验室资质使用手册.pdf  8636 字
      [排除] 吉利LIMSECV计划操作指南.pdf  文字页占比 47% 低于门槛 60%（正文主体为图片）
      纳入 5 篇 / 共 213690 字
[2/3] 加载标注：24 条（其中 24 条未人工审核）
[3/3] 跑 3 个配置
      (1/3) baseline …  R@5=0.2917 MRR=0.1806（0s）
      (2/3) bge-fixed … R@5=0.7917 MRR=0.5590（170s）
      (3/3) bge-structure … R@5=0.6667 MRR=0.4319（168s）

配置             chunk   R@1     R@3     R@5     MRR     nDCG    HitRate  随机基线  未命中
--------------------------------------------------------------------------------------------
baseline         476     0.1250  0.2083  0.2917  0.1806  0.2080  0.2917   0.0105    17
bge-fixed        476     0.4167  0.6667  0.7917  0.5590  0.6173  0.7917   0.0105    5
bge-structure    543     0.2917  0.5417  0.6667  0.4319  0.4905  0.6667   0.0092    8

Recall@5 对照（相对 1.0 满格）
bge-fixed         ██████████████████████░░░░░░░░  0.7917
bge-structure     ██████████████████░░░░░░░░░░░░  0.6667
baseline          ████████░░░░░░░░░░░░░░░░░░░░░░  0.2917

MRR 对照
bge-fixed         ███████████████░░░░░░░░░░░░░░░  0.5590
...
```

---

## 2. 只跑单个配置（想看细节时用）

```powershell
conda activate agentmesh
cd backend
$env:PYTHONIOENCODING="utf-8"

# 基线：字符哈希 + 定长切块（秒级，不需要模型）
python -m scripts.run_eval --corpus real --embedder hashing --chunking fixed

# 当前最优：bge-m3 + 定长切块
python -m scripts.run_eval --corpus real --embedder bge-m3 --chunking fixed

# 结构感知切块（可调 token 上限与重叠）
python -m scripts.run_eval --corpus real --embedder bge-m3 `
    --chunking structure --max-tokens 500 --overlap 50

# 内置合成语料（不需要任何外部文件，用来验证评测器本身没坏）
python -m scripts.run_eval --corpus synthetic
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
| `--vector-store memory\|qdrant` | 向量库；**评测建议用 memory**（见 README 的已知问题） |
| `--qdrant-path` / `--qdrant-url` | Qdrant 本地持久化目录 / 服务端地址 |
| `--k N` | 主口径；报告里始终附 k=1/3/5 扫描 |

---

## 3. 怎么读结果

**先看随机基线，再看指标。** 报告「总览」里有一行 `随机基线 Recall@k（估算）`：

- 若 Recall@5 与随机基线差距很小（例如 0.30 vs 0.25），这个数字**说明不了任何事**；
- 差距越大越可信。当前语料随机基线约 `0.01`，所以 0.79 是真实信号。

**Recall 高 ≠ 排序好。** 两个指标要分开看：`bge-fixed` 的 Recall@5 更高（0.7917 vs 0.6667），
而结构切块在别的配置下可能 MRR 更高——**换配置后一定要重新核对，不要跨配置比较单个指标**。

**看 badcase 段。** 报告「未完全命中的查询」会列出每条查询**未覆盖的标注原文**，
那是最直接的改进线索。

---

## 4. 常见问题

| 现象 | 原因与处理 |
|---|---|
| `conda: 无法将"conda"项识别为 cmdlet...` | conda 未加入 PATH；用「Anaconda Prompt」或在 PowerShell 里先 `& "$env:USERPROFILE\miniconda3\shell\condabin\conda-hook.ps1"` |
| `ModuleNotFoundError: app` | 必须在 `backend/` 目录下运行（`python -m` 会把 cwd 加进 import 路径） |
| `缺少语料目录 .../data/raw/docs` | 按 0.2 放文档 |
| `缺少标注集 .../data/evalset/lims.jsonl` | 按 0.3 生成 |
| `缺少 sentence-transformers` | 确认创建环境时没删掉该依赖，或临时 `pip install sentence-transformers`；也可先跑 `--only baseline` |
| 模型下载卡住 / 失败 | 设 `$env:HF_ENDPOINT="https://hf-mirror.com"`；确认 `HF_HUB_DISABLE_XET=1` 未被覆盖 |
| 某篇文档没进语料 | 看开头打印的 `[排除]` 原因：文字页占比不足（正文是图片）或扫描件无文字层 |
| 指标突然变好/变差 | 先核对报告「评测配置」段的 embedding / 切块 / 向量库是否与上次一致——**不同配置的数字不能直接比** |
| 第二次跑结果变了 | 确认没有手动传 `--qdrant-reuse`；另见 README 的「已知问题」（Qdrant 路径暂不可复现） |
| 中文输出乱码 | 先 `$env:PYTHONIOENCODING="utf-8"` |

---

## 5. 跑测试与静态检查

```powershell
conda activate agentmesh
cd backend
python -m pytest -q                       # 全量单测（不需要模型，不会触发 2GB 下载）
python -m ruff check app scripts tests    # 静态检查
```

改动检索/切块代码后，建议顺序：**先 `pytest`**（证明没改坏既有行为）→
**再 `run_eval_suite --fast`**（秒级，证明评测管线正常）→ **最后跑真实语料**（看效果）。
