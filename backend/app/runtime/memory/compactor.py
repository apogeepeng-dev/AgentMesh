"""LLM 摘要压缩：把早期对话压成一段可继续工作的摘要。

对标 Claude Code 的 auto-compact / DeepSeek harness 的上下文管理思路：

- 确定性裁剪（``TokenBudget``）只丢内容，不保留语义；长任务里模型会“忘记”
  前面已经确认过的约束和结论；
- 摘要压缩让模型自己把早期轮次压成一段“工作记忆”，保留目标、决策、工具结果、
  未解决问题，再配合确定性裁剪兜底。

安全边界：
1. **只摘完整的消息组**：不会把 assistant(tool_calls) 和 tool 结果拆开；
2. **system 与最近一轮永不摘要**；
3. **摘要失败就回退到裁剪**：模型超时/返回空，不让任务失败；
4. **摘要本身有长度上限**，避免“压缩”后反而更大。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.runtime.memory.token_budget import (
    TokenBudget,
    _content_text,
    message_groups,
    protected_indices,
)
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient

SUMMARY_SYSTEM_PROMPT = """You are a context compactor for an AI agent.
Summarize the earlier conversation so the agent can continue working without the
original messages. Preserve, in this order:
1. the user's goal and any explicit constraints;
2. decisions already made and their reasons;
3. important tool results / retrieved facts (keep concrete names, numbers, paths);
4. open questions, failures, and what was going to happen next.
Do not invent facts. Do not add advice. Output only the summary, in the same
language as the conversation. Keep it under {max_chars} characters."""


@dataclass
class CompactResult:
    """一次摘要压缩的结果。"""

    messages: list[dict]
    summary: str
    summarized_groups: int
    tokens_before: int
    tokens_after: int


class SummaryCompactor:
    """调用模型把早期消息组摘要成一条 system 消息。"""

    def __init__(
        self,
        client: ModelClient,
        model: AgentModel,
        *,
        max_summary_chars: int = 2000,
        max_transcript_chars: int = 12000,
        keep_recent_groups: int = 2,
    ) -> None:
        self.client = client
        self.model = model
        self.max_summary_chars = max_summary_chars
        self.max_transcript_chars = max_transcript_chars
        self.keep_recent_groups = keep_recent_groups

    async def compact(
        self,
        messages: list[dict],
        *,
        token_budget: TokenBudget | None = None,
        ratio: float | None = None,
        tool_role: str = "tool",
    ) -> CompactResult | None:
        """压缩早期消息；没有可压缩内容或模型失败时返回 ``None``。"""
        groups = message_groups(messages, tool_role=tool_role)
        protected = protected_indices(messages)
        protected_groups = {
            group_index
            for group_index, group in enumerate(groups)
            if any(index in protected for index in group)
        }
        candidates = [
            group_index
            for group_index in range(len(groups))
            if group_index not in protected_groups
        ]
        if not candidates:
            return None

        keep = (
            set(candidates[-self.keep_recent_groups :])
            if self.keep_recent_groups > 0
            else set()
        )
        to_summarize = [group_index for group_index in candidates if group_index not in keep]
        if not to_summarize:
            return None

        transcript = self._render_transcript(messages, groups, to_summarize)
        if not transcript.strip():
            return None

        summary = await self._summarize(transcript)
        if not summary:
            return None

        summarized_indices = {
            index for group_index in to_summarize for index in groups[group_index]
        }
        summary_message = {
            "role": "system",
            "content": "Summary of earlier conversation (compacted):\n" + summary,
        }
        # system 消息统一放最前，摘要紧随其后，其余消息保持原顺序
        compacted = [
            message for message in messages if message.get("role") == "system"
        ]
        compacted.append(summary_message)
        compacted.extend(
            message
            for index, message in enumerate(messages)
            if index not in summarized_indices and message.get("role") != "system"
        )

        before = token_budget.estimate(messages) if token_budget else 0
        after = token_budget.estimate(compacted) if token_budget else 0

        # 摘要后仍超预算：交给确定性裁剪兜底（不会再把摘要摘要一遍）
        if token_budget is not None and token_budget.over_limit(compacted, ratio=ratio):
            trimmed = token_budget.fit(compacted, ratio=ratio, tool_role=tool_role)
            compacted = trimmed.messages
            after = trimmed.tokens_after

        return CompactResult(
            messages=compacted,
            summary=summary,
            summarized_groups=len(to_summarize),
            tokens_before=before,
            tokens_after=after,
        )

    @staticmethod
    def _render_transcript(
        messages: list[dict], groups: list[list[int]], group_indices: list[int]
    ) -> str:
        lines: list[str] = []
        for group_index in group_indices:
            for message_index in groups[group_index]:
                message = messages[message_index]
                content = _content_text(message.get("content")).strip()
                if len(content) > 2000:
                    content = content[:2000] + "…"
                lines.append(f"[{message.get('role')}] {content}")
        return "\n".join(lines)

    async def _summarize(self, transcript: str) -> str:
        prompt = SUMMARY_SYSTEM_PROMPT.format(max_chars=self.max_summary_chars)
        request = {
            "model": self.model.id,
            **self.model.params,
            "messages": [
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": transcript[: self.max_transcript_chars],
                },
            ],
        }
        try:
            response = await self.client.chat(request)
        except Exception:
            return ""
        try:
            summary = response["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            return ""
        summary = str(summary).strip()
        if len(summary) > self.max_summary_chars:
            summary = summary[: self.max_summary_chars] + "…"
        return summary
