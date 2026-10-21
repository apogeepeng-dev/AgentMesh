"""bge-m3 本地 embedding（BAAI/bge-m3，1024 维稠密向量）。

**为什么用本地模型**：评测语料含企业内部文档，走第三方 API 存在合规风险；
bge-m3 中文检索效果好、支持 8192 长度，且免 key、可离线复现。

**实现要点（每条都有理由）**：
    1. **懒加载 + 进程级单例**：模型加载要几十秒，评测里会构造多个 Retriever，
       若每次实例化都重新加载会慢到不可用。首次使用时才加载，且按模型名缓存。
    2. **不做 instruction 前缀**：bge-m3 的稠密检索官方用法是 query/passage 同分布，
       不加 "为这个句子生成表示：" 之类的指令前缀（那是 bge-v1.5 中文模型的用法，
       套到 m3 上会掉点）。
    3. **向量归一化**：余弦相似度要求单位向量；`InMemoryVectorStore` 与后续
       Qdrant 的 cosine 距离都按归一化处理，这里统一 normalise。
    4. **批推理 + 进度可见**：600+ chunk 逐条编码在 CPU 上要很久，按 batch 编码。
    5. **依赖懒导入**：`sentence_transformers` 在模块导入期不引入，
       这样没有安装该依赖的环境仍能 import 本模块（单测可以只测辅助函数）。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Sequence

from app.rag.embedder import Embedder
from app.rag.model_paths import load_target

DEFAULT_MODEL_NAME = "BAAI/bge-m3"
DEFAULT_BATCH_SIZE = 16

# 权重默认放进 **HuggingFace 标准缓存**（Windows: %USERPROFILE%\.cache\huggingface\hub），
# 约 2.2GB。为什么不在项目内自建缓存目录：实测手工用 allow_patterns 分两趟下载会漏掉
# model.safetensors，得到一个"看起来完整、实际缺文件"的本地副本，之后库会去远端反复重试
# 并报 SSL 错误——那比多占点磁盘糟得多。要走自定义位置请用 cache_dir 参数或 HF_HOME。
CACHE_DIR_ENV = "AGENTMESH_MODEL_CACHE"

# 中国大陆网络下 HuggingFace 常不可直连；允许用环境变量切镜像。
# 不在代码里硬编码镜像地址——不同环境可用性不同，应由运行环境决定。
_HF_MIRROR_HINT = "https://hf-mirror.com"


def normalise(vector: Sequence[float]) -> list[float]:
    """L2 归一化（零向量原样返回，避免除零）。"""
    norm = sum(value * value for value in vector) ** 0.5
    if norm == 0.0:
        return list(vector)
    return [value / norm for value in vector]


class BgeM3Embedder(Embedder):
    """bge-m3 稠密向量（本地推理，CPU 亦可运行）。"""

    _cache: dict[tuple[str, str | None], object] = {}

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL_NAME,
        *,
        device: str | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_length: int = 1024,
        cache_dir: str | None = None,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.batch_size = batch_size
        # bge-m3 支持 8192，但对检索片段 1024 已足够，且能显著降低 CPU 耗时
        self.max_length = max_length
        # cache_dir 留空即用 HuggingFace 标准缓存；也可用 AGENTMESH_MODEL_CACHE 环境变量指定
        self.cache_dir = cache_dir or os.environ.get(CACHE_DIR_ENV) or None
        self._model: object | None = None

    # ---- 模型加载 ----
    def _load(self) -> object:
        if self._model is not None:
            return self._model
        key = (self.model_name, self.device)
        cached = BgeM3Embedder._cache.get(key)
        if cached is None:
            # 镜像站（如 hf-mirror.com）不支持 HuggingFace 的 Xet 存储后端，
            # 不禁用会直接下载失败（实测报 "Can't load the model for 'BAAI/bge-m3'"）。
            # 用 setdefault 让显式配置优先。
            os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - 依赖缺失时的明确提示
                raise RuntimeError(
                    "缺少 sentence-transformers，无法使用 bge-m3。"
                    "请安装：pip install sentence-transformers"
                ) from exc
            cached = SentenceTransformer(
                # 优先用本地 snapshot 路径：直接传 repo id 时部分子加载路径会回连
                # Hub，离线/内网下会报成"Unrecognized processing class"（误导性极强）
                load_target(self.model_name, self.cache_dir),
                device=self.device,
                cache_folder=self.cache_dir,
            )
            cached.max_seq_length = self.max_length
            BgeM3Embedder._cache[key] = cached
        self._model = cached
        return cached

    def _encode(self, texts: Sequence[str]) -> list[list[float]]:
        model = self._load()
        vectors = model.encode(  # type: ignore[attr-defined]
            list(texts),
            batch_size=self.batch_size,
            normalize_embeddings=True,  # 与 normalise() 一致，余弦相似度必需
            show_progress_bar=len(texts) > 64,
            convert_to_numpy=True,
        )
        return [list(map(float, vector)) for vector in vectors]

    # ---- Embedder 接口 ----
    async def embed(self, text: str) -> list[float]:
        vectors = await self.embed_batch([text])
        return vectors[0]

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        """批编码。放入线程池执行，避免阻塞事件循环。"""
        if not texts:
            return []
        return await asyncio.to_thread(self._encode, list(texts))

    @property
    def dim(self) -> int:
        """向量维度（bge-m3 稠密向量为 1024；未知时由模型给出）。"""
        model = self._load()
        return int(model.get_sentence_embedding_dimension())  # type: ignore[attr-defined]

    @staticmethod
    def describe() -> str:
        mirror = os.environ.get("HF_ENDPOINT") or ""
        hint = (
            f"，HF_ENDPOINT={mirror}"
            if mirror
            else f"（若下载失败可设 HF_ENDPOINT={_HF_MIRROR_HINT}）"
        )
        return f"{DEFAULT_MODEL_NAME}（本地，1024 维）{hint}"
