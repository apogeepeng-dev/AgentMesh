"""MCP-Atlas 的 claims 判分器（官方口径 0 / 0.5 / 1）。

## 为什么不用字符串包含

`GTFA_CLAIMS` 是自然语言事实声明，例如：

    The year difference between the repository creation year and the
    domain registration date is 7 years.

同一个事实可以有无数种措辞（“相差 7 年”“7 years apart”“差值为七年”）。
用关键词匹配会把“意思对了但用词不同”判错，也会被“提到了 7 但结论是 6”骗过。
官方口径是 LLM-as-judge：对每条 claim 判 fulfilled / partially_fulfilled /
not_fulfilled，再算平均 coverage。

## 口径

- 每条 claim 独立判分，互不影响；
- `coverage_score = mean(1 / 0.5 / 0)`；
- `pass = coverage_score >= pass_threshold`（默认 0.75）；
- judge 只依据 claim 与最终回答，不引入外部知识；
- 判分结果按 `(model, claim, answer)` 缓存，重跑不重复花钱。
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.runtime.model.client import ModelClient

OUTCOME_SCORE = {
    "fulfilled": 1.0,
    "partially_fulfilled": 0.5,
    "not_fulfilled": 0.0,
}
_VALID_OUTCOMES = tuple(OUTCOME_SCORE)

CLAIM_JUDGE_PROMPT = (
    "You are evaluating how well a model's response addresses a specific "
    "expert-defined claim.\n"
    "Treat the claim as the authoritative reference. Do not use external "
    "knowledge to dispute or correct the claim.\n"
    "Judge only whether the model response explicitly states, entails, or "
    "omits the claim.\n"
    "Return JSON with keys: coverage_outcome, justification, confidence_level.\n"
    "coverage_outcome must be one of: fulfilled, partially_fulfilled, "
    "not_fulfilled.\n\n"
    "CLAIM TO EVALUATE:\n{claim}\n\n"
    "MODEL RESPONSE TO ANALYZE:\n{response}"
)

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)
_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


@dataclass
class ClaimVerdict:
    """一条 claim 的判分结论。"""

    claim: str
    outcome: str
    score: float
    justification: str = ""
    confidence: str = ""
    raw: str = ""
    parse_error: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class ClaimCoverage:
    """一条任务的 claim 覆盖结果。"""

    verdicts: list[ClaimVerdict] = field(default_factory=list)
    coverage_score: float = 0.0
    passed: bool = False
    threshold: float = 0.75
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self) -> int:
        return len(self.verdicts)

    @property
    def fully_covered(self) -> int:
        return sum(1 for item in self.verdicts if item.score == 1.0)

    @property
    def partially_covered(self) -> int:
        return sum(1 for item in self.verdicts if item.score == 0.5)


def _cache_key(model_id: str, claim: str, answer: str) -> str:
    payload = f"{model_id}\x00{claim}\x00{answer}".encode()
    return hashlib.sha256(payload).hexdigest()


def _extract_json(text: str) -> dict[str, Any] | None:
    cleaned = _FENCE_RE.sub("", text or "").strip()
    candidates = [cleaned]
    match = _JSON_RE.search(cleaned)
    if match is not None:
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            return value
    return None


def _fallback_outcome(text: str) -> str:
    lowered = (text or "").lower()
    if "partially_fulfilled" in lowered or "partially fulfilled" in lowered:
        return "partially_fulfilled"
    if "not_fulfilled" in lowered or "not fulfilled" in lowered:
        return "not_fulfilled"
    if "fulfilled" in lowered:
        return "fulfilled"
    return "not_fulfilled"


class ClaimsJudge:
    """LLM-as-judge：每条 claim 独立判 0/0.5/1。"""

    def __init__(
        self,
        client: ModelClient,
        model_id: str,
        *,
        temperature: float = 0.0,
        cache_path: Path | None = None,
    ) -> None:
        self.client = client
        self.model_id = model_id
        self.temperature = temperature
        self.cache_path = cache_path
        self._cache: dict[str, dict[str, Any]] = {}
        self._dirty = False
        if cache_path is not None and cache_path.exists():
            try:
                raw = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self._cache = raw
            except (OSError, json.JSONDecodeError):
                self._cache = {}

    def flush(self) -> None:
        if self.cache_path is None or not self._dirty:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        self._dirty = False

    async def judge_claim(self, claim: str, answer: str) -> ClaimVerdict:
        key = _cache_key(self.model_id, claim, answer)
        cached = self._cache.get(key)
        if isinstance(cached, dict):
            return ClaimVerdict(
                claim=claim,
                outcome=str(cached.get("outcome") or "not_fulfilled"),
                score=float(cached.get("score") or 0.0),
                justification=str(cached.get("justification") or ""),
                confidence=str(cached.get("confidence") or ""),
                raw=str(cached.get("raw") or ""),
                prompt_tokens=int(cached.get("prompt_tokens") or 0),
                completion_tokens=int(cached.get("completion_tokens") or 0),
            )

        prompt = CLAIM_JUDGE_PROMPT.format(claim=claim, response=answer)
        request: dict[str, Any] = {
            "model": self.model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
        }
        try:
            response = await self.client.chat(
                {**request, "response_format": {"type": "json_object"}}
            )
        except Exception:  # noqa: BLE001 - 部分供应商不支持 response_format，退化为纯文本
            response = await self.client.chat(request)

        message = ((response.get("choices") or [{}])[0].get("message") or {})
        raw = str(message.get("content") or "")
        usage = response.get("usage") or {}
        payload = _extract_json(raw)
        parse_error: str | None = None
        if payload is None:
            outcome = _fallback_outcome(raw)
            justification = raw.strip()[:500]
            confidence = ""
            parse_error = "judge 未返回合法 JSON，按关键词兜底"
        else:
            outcome = str(payload.get("coverage_outcome") or "").strip()
            if outcome not in OUTCOME_SCORE:
                parse_error = f"非法 coverage_outcome: {outcome!r}"
                outcome = _fallback_outcome(raw)
            justification = str(
                payload.get("justification") or payload.get("reason") or ""
            )[:1000]
            confidence = str(payload.get("confidence_level") or "")

        verdict = ClaimVerdict(
            claim=claim,
            outcome=outcome,
            score=OUTCOME_SCORE[outcome],
            justification=justification,
            confidence=confidence,
            raw=raw,
            parse_error=parse_error,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
        )
        self._cache[key] = {
            "outcome": verdict.outcome,
            "score": verdict.score,
            "justification": verdict.justification,
            "confidence": verdict.confidence,
            "raw": verdict.raw,
            "prompt_tokens": verdict.prompt_tokens,
            "completion_tokens": verdict.completion_tokens,
        }
        self._dirty = True
        return verdict

    async def judge_answer(
        self,
        claims: list[str],
        answer: str,
        *,
        pass_threshold: float = 0.75,
    ) -> ClaimCoverage:
        verdicts = [await self.judge_claim(claim, answer) for claim in claims]
        coverage = (
            sum(item.score for item in verdicts) / len(verdicts) if verdicts else 0.0
        )
        return ClaimCoverage(
            verdicts=verdicts,
            coverage_score=coverage,
            passed=coverage >= pass_threshold,
            threshold=pass_threshold,
            prompt_tokens=sum(item.prompt_tokens for item in verdicts),
            completion_tokens=sum(item.completion_tokens for item in verdicts),
        )
