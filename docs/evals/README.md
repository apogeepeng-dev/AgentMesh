# 评测报告索引

> **这个目录是"测评结果在哪"的答案。** 每次跑 `scripts/run_eval.py` 都会在这里落一份带时间戳的
> Markdown 报告（含评测配置、语料构成、标注来源、指标、k 扫描、badcase 明细），并进 git——
> 只有进了 git 的报告才算可追溯，否则数字只存在于聊天或日志里。

## 当前权威报告（真实语料：5 篇 / 213,690 字 / 24 条标注 / k=5）

> 用 `python -m scripts.run_eval_suite` 一次跑出，三份报告 + 一张对照表。
> **权威数字一律用内存向量库**（精确、已验证 3 次重复结果一致）——原因见下方「已知问题」。

| 报告 | Embedding | 切块 | 向量库 | chunk | R@1 | R@3 | R@5 | MRR | nDCG@5 |
|---|---|---|---|---|---|---|---|---|---|
| [144115-baseline](retrieval-real-20261008-144115-baseline.md) | hashing（占位基线） | 定长 500/50 | memory | 476 | 0.1250 | 0.2083 | 0.2917 | 0.1806 | 0.2080 |
| [144115-bge-fixed](retrieval-real-20261008-144115-bge-fixed.md) | **bge-m3** | 定长 500/50 | memory | 476 | **0.4167** | **0.6667** | **0.7917** | 0.5590 | 0.6173 |
| [144115-bge-structure](retrieval-real-20261008-144115-bge-structure.md) | **bge-m3** | 结构 mt=500/ov=50 | memory | 543 | 0.2917 | 0.5417 | 0.6667 | 0.4319 | 0.4905 |

汇总表：[COMPARISON-20261008-144653.md](COMPARISON-20261008-144653.md)

**怎么读**：
- 第 1 行是**旧尺子**（字符频率哈希、无语义），既量不出切块策略的价值，也严重低估检索水平。
- 换掉尺子后 Recall@5 `0.2917 → 0.7917`（**+50.0pp**）、Recall@1 `3.3×`、MRR `3.1×`。
- 结构切块目前**落后定长 12.5pp**：它保住了章节/页码元数据（引用溯源与 small-to-big 的前提），
  但检索命中率更低。成因尚未定位，**不要**据此说"结构切块更好或更差"。

## ⚠️ 已知问题：Qdrant 评测路径不稳定

| 路径 | Recall@5 | 复现性 |
|---|---|---|
| memory | 0.7917 | 3 次重复**完全一致** ✅ |
| qdrant | 0.7917（1 次）/ 0.7083（2 次） | ❌ 不稳定 |

排查记录：
- 曾怀疑是 Qdrant 的 ANN 近似检索 → **被推翻**：本地模式本身就是精确暴力检索
  （客户端明确告警 `Local mode performs exact (brute-force) search`）。
- 同进程内给定**相同向量**时，两个实现的逐条命中 **0/6 不一致**、点数都是 476
  → **差异不在存储层，而在向量层**，具体成因尚未定位。
- 因此：**评测用 memory 保证可复现**；Qdrant 继续用于持久化、元数据过滤、服务端场景，
  其与内存实现的一致性只由契约测试（`tests/test_vector_store.py`）保证。

## 历史报告（配置已过时，仅留痕）

| 报告 | 说明 |
|---|---|
| [retrieval-20261008-024204.md](retrieval-20261008-024204.md) | 第一版合成语料（8 块），**随机基线高达 0.625**，指标虚高——这次跑分暴露了"语料太小"的问题 |
| [retrieval-20261008-024419.md](retrieval-20261008-024419.md) | 扩到 16 篇后重跑，随机基线降到 0.3125，并首次加入 k 扫描与区分度告警 |
| [retrieval-real-20261008-040001.md](retrieval-real-20261008-040001.md) | 首次真实语料评测（4 篇 / 80 块，NIO 报告尚未加入），占位 embedding |

## 怎么复现

**统一用 conda 环境**（与 `backend/environment.yml` 一致，细节见 [HOWTO.md](HOWTO.md)）：

```powershell
conda env create -f backend/environment.yml
conda activate agentmesh
cd backend
$env:PYTHONIOENCODING="utf-8"

python -m scripts.run_eval_suite --list          # 看有哪些配置
python -m scripts.run_eval_suite --fast          # 只跑不需要模型的（秒级）
python -m scripts.run_eval_suite                 # 跑全部（首次含模型加载，约 10 分钟）
```

> **主产物是一张图（PNG），不是在终端打印**：默认输出到 `docs/evals/charts/`。
> 想额外要终端表格加 `--table`，想要完整 Markdown 报告（分类指标 / k 扫描 / badcase）加 `--report`。

它会：① 开跑前检查前置条件（缺文档/缺标注/缺依赖直接告诉你补什么）→
② **语料只解析一次**（6 篇 PDF 含 175 页报告，抽取约 90 秒）→ ③ 逐配置跑并在终端出图出表 →
④ 传 `--report` 时额外落盘报告与对照表。

**单配置**

```powershell
# 基线：字符哈希 + 定长切块（秒级，不需要模型）
python -m scripts.run_eval --corpus real --embedder hashing --chunking fixed

# 当前最优：bge-m3 + 定长切块
python -m scripts.run_eval --corpus real --embedder bge-m3 --chunking fixed

# 只看 NIO 报告出的题（语料池仍是全部文档，其他文档充当干扰项）
python -m scripts.run_eval --corpus real `
    --evalset data/evalset/nio-esg.jsonl `
    --embedder bge-m3 --chunking fixed

# 想同时留一份文档时
python -m scripts.run_eval --corpus real --embedder bge-m3 --chunking fixed --report

# 换成 Qdrant（持久化/过滤场景；评测请留意上面的已知问题）
python -m scripts.run_eval --corpus real --embedder bge-m3 --chunking fixed `
    --vector-store qdrant --qdrant-path data/qdrant_eval
```

**前置条件（都在 gitignore 内，需自备）**：
- `backend/data/raw/docs/`：源文档（当前 6 篇 PDF，其中 4 篇通过文字覆盖率筛选）
- `backend/data/evalset/lims.jsonl`：自动生成的标注集（`python -m scripts.build_evalset`）
- bge-m3 权重：约 2.2GB，首次自动下载到 **HuggingFace 标准缓存**
  （Windows `%USERPROFILE%\.cache\huggingface\hub`）；可用 `HF_HOME` 或
  `AGENTMESH_MODEL_CACHE` 改位置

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
