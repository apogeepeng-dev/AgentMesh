"""稀疏检索：BM25（中文用字符二元组，无需分词器）。

**为什么不用 BM25 库 / jieba**：
    1. ``rank_bm25`` 不在依赖里，且实现只有几十行，自己写便于控制中文切分；
    2. ``jieba`` 会引入词典与额外依赖，而**字符二元组**对中文 BM25 已经足够好：
       "换电站" → {换电, 电站}，对型号/编号/数字串尤其敏感——这正是稠密向量的弱项。

**为什么需要它**：基线 badcase 归因显示 26% 的召回失败含具体数字/枚举
（"近 30 位专家""1,300 场"），稠密嵌入对低频数字 token 不敏感，BM25 恰好互补。
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

from app.rag.vector_store import Chunk, ScoredChunk

# 拉丁字母/数字串（含小数点、连字符，保住 "1,300" "IATF16949" "V2G" 这类 token）
_ASCII_RUN = re.compile(r"[a-z0-9][a-z0-9._\-/]*")
# 连续 CJK（含日文假名、韩文）视作中文串
_CJK_RUN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7af]+")

DEFAULT_K1 = 1.5
DEFAULT_B = 0.75


def tokenize(text: str) -> list[str]:
    """中文按字符二元组、拉丁按词元切分。

    单字中文串保留原字（否则长度为 1 的串会产生空二元组而丢失信号）。
    """
    lowered = text.lower()
    tokens: list[str] = []
    for run in _CJK_RUN.findall(lowered):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    tokens.extend(_ASCII_RUN.findall(lowered))
    return tokens


class BM25Index:
    """内存 BM25（Okapi）索引。

    ``search`` 只按词法相关度打分，分数与向量余弦**不可比**，因此混合时用
    排名融合（RRF）而不是分数加权——见 :mod:`app.rag.hybrid`。
    """

    def __init__(self, k1: float = DEFAULT_K1, b: float = DEFAULT_B) -> None:
        self.k1 = k1
        self.b = b
        self._chunks: list[Chunk] = []
        self._term_freqs: list[Counter[str]] = []
        self._lengths: list[int] = []
        self._doc_freq: Counter[str] = Counter()
        self._total_length = 0

    def __len__(self) -> int:
        return len(self._chunks)

    @property
    def average_length(self) -> float:
        return self._total_length / len(self._chunks) if self._chunks else 0.0

    def add_chunks(self, chunks: Sequence[Chunk]) -> int:
        """写入 chunk（幂等覆盖：同 id 重复写入视为更新，与向量库语义一致）。"""
        for chunk in chunks:
            tokens = tokenize(chunk.embed_text or chunk.text)
            existing = next(
                (i for i, item in enumerate(self._chunks) if item.id == chunk.id), None
            )
            if existing is not None:
                self._remove_at(existing)
            self._chunks.append(chunk)
            self._term_freqs.append(Counter(tokens))
            self._lengths.append(len(tokens))
            self._total_length += len(tokens)
            self._doc_freq.update(set(tokens))
        return len(chunks)

    def _remove_at(self, index: int) -> None:
        self._doc_freq.subtract(set(self._term_freqs[index]))
        self._total_length -= self._lengths[index]
        del self._chunks[index]
        del self._term_freqs[index]
        del self._lengths[index]

    def _idf(self, term: str) -> float:
        count = len(self._chunks)
        df = self._doc_freq.get(term, 0)
        # 加 0.5 平滑，避免 df=0 时出现负值
        return math.log(1 + (count - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 3) -> list[ScoredChunk]:
        """按 BM25 打分返回 top_k（分数越低越不相关，0 分也返回，便于融合）。"""
        if not self._chunks or top_k <= 0:
            return []

        query_terms = Counter(tokenize(query))
        if not query_terms:
            return []

        average = self.average_length or 1.0
        scored: list[ScoredChunk] = []
        for index, chunk in enumerate(self._chunks):
            freq = self._term_freqs[index]
            length = self._lengths[index]
            score = 0.0
            for term in query_terms:
                tf = freq.get(term, 0)
                if not tf:
                    continue
                denominator = tf + self.k1 * (1 - self.b + self.b * length / average)
                score += self._idf(term) * tf * (self.k1 + 1) / denominator
            if score > 0:
                scored.append(ScoredChunk(chunk=chunk, score=score))

        scored.sort(key=lambda hit: hit.score, reverse=True)
        return scored[:top_k]
