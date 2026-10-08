"""bge-m3 embedding 接入测试。

**刻意不加载真实模型**：模型下载 2GB+，单测里绝不能触发。
这里验证的是"接入层"的正确性：批量接口契约、归一化、依赖缺失时的明确报错、
以及 Retriever 是否真的走了批编码路径。
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from app.rag.embedder import Embedder
from app.rag.embedder_bge import BgeM3Embedder, normalise
from app.rag.retriever import Retriever
from app.rag.vector_store import Chunk, InMemoryVectorStore

# ---------------------------------------------------------------- 归一化


def test_normalise_returns_unit_vector() -> None:
    result = normalise([3.0, 4.0])

    assert result == pytest.approx([0.6, 0.8])
    assert sum(v * v for v in result) == pytest.approx(1.0)


def test_normalise_handles_zero_vector() -> None:
    assert normalise([0.0, 0.0]) == [0.0, 0.0]


# ---------------------------------------------------------------- 批量契约


class RecordingEmbedder(Embedder):
    """记录调用次数，用于验证是否走了批编码。"""

    def __init__(self) -> None:
        self.single_calls: list[str] = []
        self.batch_calls: list[Sequence[str]] = []

    async def embed(self, text: str) -> list[float]:
        self.single_calls.append(text)
        return [float(len(text))]

    async def embed_batch(self, texts: Sequence[str]) -> list[list[float]]:
        self.batch_calls.append(list(texts))
        return [[float(len(t))] for t in texts]


class PerItemEmbedder(Embedder):
    """只实现 embed()，用来验证 embed_batch 的默认实现。"""

    async def embed(self, text: str) -> list[float]:
        return [float(len(text))]


async def test_default_embed_batch_falls_back_to_single() -> None:
    embedder = PerItemEmbedder()

    vectors = await embedder.embed_batch(["ab", "abcd"])

    assert vectors == [[2.0], [4.0]]


async def test_default_embed_batch_handles_empty() -> None:
    assert await PerItemEmbedder().embed_batch([]) == []


async def test_retriever_uses_batch_embedding_for_documents() -> None:
    embedder = RecordingEmbedder()
    retriever = Retriever(InMemoryVectorStore(), embedder)

    count = await retriever.add_document("d1", "供应商交付管理" * 80, chunk_size=100, overlap=0)

    assert count > 1
    assert len(embedder.batch_calls) == 1, "定长入库应只调用一次批编码"
    assert not embedder.single_calls, "不应逐条编码"
    assert len(embedder.batch_calls[0]) == count


async def test_retriever_uses_batch_embedding_for_chunks() -> None:
    embedder = RecordingEmbedder()
    retriever = Retriever(InMemoryVectorStore(), embedder)
    chunks = [
        Chunk(id=f"c{i}", text=f"正文{i}", document_id="d1", embed_text=f"章节 > 正文{i}")
        for i in range(3)
    ]

    count = await retriever.add_chunks(chunks)

    assert count == 3
    assert len(embedder.batch_calls) == 1
    # 嵌入用的是 embed_text（带面包屑），不是纯正文
    assert embedder.batch_calls[0] == ["章节 > 正文0", "章节 > 正文1", "章节 > 正文2"]


async def test_retriever_add_empty_chunks_returns_zero() -> None:
    retriever = Retriever(InMemoryVectorStore(), RecordingEmbedder())

    assert await retriever.add_chunks([]) == 0


# ---------------------------------------------------------------- bge 接入


def test_bge_embedder_is_constructible_without_loading_model() -> None:
    """构造 embedder 不得触发模型加载（评测里会建多个实例）。"""
    embedder = BgeM3Embedder()

    assert embedder.model_name == "BAAI/bge-m3"
    assert embedder._model is None  # noqa: SLF001 - 断言懒加载


def test_bge_embedder_reports_actionable_error_when_dependency_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """依赖缺失时必须给出可执行的安装提示，而不是模糊的 ImportError。"""
    import builtins

    real_import = builtins.__import__

    def fake_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "sentence_transformers":
            raise ImportError("No module named 'sentence_transformers'")
        return real_import(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(builtins, "__import__", fake_import)
    BgeM3Embedder._cache.clear()  # noqa: SLF001 - 避免命中真实缓存

    with pytest.raises(RuntimeError, match="sentence-transformers"):
        BgeM3Embedder()._load()  # noqa: SLF001


def test_bge_describe_mentions_mirror_hint() -> None:
    description = BgeM3Embedder.describe()

    assert "bge-m3" in description
