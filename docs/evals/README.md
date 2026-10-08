# 评测报告索引

> **这个目录是"测评结果在哪"的答案。** 每次跑 `scripts/run_eval.py` 都会在这里落一份带时间戳的
> Markdown 报告（含评测配置、语料构成、标注来源、指标、k 扫描、badcase 明细），并进 git——
> 只有进了 git 的报告才算可追溯，否则数字只存在于聊天或日志里。

## 当前有效报告（真实语料：5 篇 / 24 条标注 / k=5）

| 报告 | Embedding | 切块 | 向量库 | chunk 数 | Recall@1 | Recall@5 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|---|---|
| [retrieval-real-20261008-140006.md](retrieval-real-20261008-140006.md) | hashing（占位基线） | 定长 500/50 | memory | 476 | 0.1250 | 0.2917 | 0.1806 | 0.2080 |
| [retrieval-real-20261008-140357.md](retrieval-real-20261008-140357.md) | **bge-m3** | 定长 500/50 | qdrant | 476 | **0.4167** | **0.7917** | 0.5590 | 0.6173 |
| [retrieval-real-20261008-140708.md](retrieval-real-20261008-140708.md) | **bge-m3** | 结构（mt=500/ov=50） | qdrant | 546 | 0.2917 | 0.7083 | **0.5847** | **0.8150** |

**怎么读这三行**：
- 第 1 行是**旧尺子**（字符频率哈希、无语义）。它量不出结构切块的价值，也严重低估了检索水平。
- 第 2 行是**换掉尺子之后**的真实水平：Recall@5 `0.2917 → 0.7917`（+50pp）。
- 第 3 行说明结构切块是**用召回换排序**：Recall@5 更低（0.7083）但 MRR/nDCG 更高
  （0.5847 / 0.8150）——它把对的 chunk 排得更靠前，代价是 k=5 内覆盖的标注更少。

## 历史报告（配置已过时，仅留痕）

| 报告 | 说明 |
|---|---|
| [retrieval-20261008-024204.md](retrieval-20261008-024204.md) | 第一版合成语料（8 块），**随机基线高达 0.625**，指标虚高——这次跑分暴露了"语料太小"的问题 |
| [retrieval-20261008-024419.md](retrieval-20261008-024419.md) | 扩到 16 篇后重跑，随机基线降到 0.3125，并首次加入 k 扫描与区分度告警 |
| [retrieval-real-20261008-040001.md](retrieval-real-20261008-040001.md) | 首次真实语料评测（4 篇 / 80 块，NIO 报告尚未加入），占位 embedding |

## 怎么复现

```powershell
cd backend
$env:PYTHONIOENCODING="utf-8"

# 基线：字符哈希 + 定长切块 + 内存向量库（秒级，不需要模型）
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder hashing --chunking fixed

# 当前最优：bge-m3 + 定长切块 + Qdrant（首次会加载 2.2GB 模型，约 3 分钟）
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder bge-m3 `
    --chunking fixed --vector-store qdrant --qdrant-path data/qdrant_eval

# 对照：结构感知切块
.venv\Scripts\python.exe -m scripts.run_eval --corpus real --embedder bge-m3 `
    --chunking structure --max-tokens 500 --vector-store qdrant --qdrant-path data/qdrant_eval
```

**前置条件（都在 gitignore 内，需自备）**：
- `backend/data/raw/docs/`：源文档（当前 6 篇 PDF，其中 4 篇通过文字覆盖率筛选）
- `backend/data/evalset/lims.jsonl`：自动生成的标注集（`scripts/build_evalset.py`）
- `backend/data/models/`：bge-m3 权重（约 2.2GB，首次自动下载）

## 报告里各段的意思

| 段落 | 作用 |
|---|---|
| 评测配置 | 主口径 k、k 扫描范围、切块策略、Embedding、**向量库**、语料规模 |
| 总览 | 主口径的四项指标 + **随机基线**（判断指标是否被过小的语料稀释） |
| 语料构成 | 每篇文档的页数/文字页占比/清洗移除比例/纳入或排除**及原因** |
| 标注来源 | 标注由谁生成、**是否人工审核**、问题与原文的最大公共子串 |
| k 扫描 | 同一批检索结果在 k=1/3/5 下的指标 + 各 k 的随机基线 |
| 分类指标 | 按业务域分组，定位"哪类问题检索最差" |
| badcase 候选 | 未完全命中的查询 + 它**未覆盖的标注**（改进的原始素材） |

## 口径提醒

- `Recall@k` 以**标注片段**为计数单位（分母与分块策略无关，可跨策略比较）；
  `MRR`/`nDCG@k`/`HitRate` 以 **chunk** 为计数单位（标准 IR 口径）。
- **标注为模型自动生成、未经人工审核**（`reviewed=false`），因此分数偏乐观，
  适合做版本间对比，不宜当作对外宣称的绝对效果。
- 检索延迟类指标若出现在别处，务必确认**是否包含查询编码**——bge-m3 在 CPU 上编码
  一次查询约 60ms，足以让"纯向量检索"的提速被掩盖一半以上。
