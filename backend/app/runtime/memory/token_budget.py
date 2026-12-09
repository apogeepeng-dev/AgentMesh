"""上下文预算与裁剪（对应 PROJECT_PLAN §18「上下文管理」）。

## 为什么必须有这一层

ReAct 循环的上下文是**单调增长**的：每轮 assistant 消息 + 每次工具结果都会进历史。
一个跑了十几轮、读了几个大文件的任务，很容易把上下文顶到窗口上限——
那时上游直接返回 400 ``context_length_exceeded``，**整个任务失败**，
而且前面已经花掉的 token 全部作废。

## 三条硬约束（都是踩出来才会想到的）

1. **不能切断工具调用与它的结果**。
   OpenAI 协议要求 ``assistant(tool_calls=[...])`` 后面紧跟对应的 ``tool`` 消息。
   只删掉 assistant 那半、留下 tool 结果 → 请求直接 400。
   所以裁剪单位是**消息组**（assistant+tool_calls 及其全部 tool 结果），不是单条消息。
2. **system 与最近一条 user 永不裁**。
   删掉 system 等于把指令丢了；删掉最近的 user 等于模型不知道要干什么。
3. **优先压工具结果**。
   工具结果（检索片段、文件内容）通常最长且**可丢弃**——模型已经从中读到要点；
   而 user/assistant 的对话轮次是任务的骨架，压掉会丢失意图。
   所以顺序是：先截断最长的工具结果 → 还不够再丢最老的中间组。

## 估算口径（不夸大）

没装 tiktoken，所以用**字符数估算**：``chars / chars_per_token``。
中文约 1.5 字符/token，英文约 4 字符/token，这里取 2.0 作为偏保守的混合估计，
并且只允许填到窗口的 ``fill_ratio``（默认 0.75），给输出和估算误差留余量。
**这是估算，不是精确计数**——文档与报告里都这么写；换 tiktoken 只需替换 ``estimate_tokens``。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: 未声明时的默认窗口（deepseek-chat 系列）
DEFAULT_CONTEXT_WINDOW = 64 * 1024
#: 混合语言下的保守估计：每 token 约 2 个字符
DEFAULT_CHARS_PER_TOKEN = 2.0
#: 允许占用的窗口比例（留出输出空间与估算误差）
DEFAULT_FILL_RATIO = 0.75
#: 工具结果压缩后保留的字符数
TOOL_RESULT_KEEP_CHARS = 400


def _content_text(content: Any) -> str:
    """把消息 content 归一成文本（多模态 content 是 list）。"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, dict):
                if part.get("type") == "text":
                    parts.append(str(part.get("text", "")))
                elif "image_url" in part:
                    # 图片按固定成本估算：一个 1024x1024 图大致几百 token，
                    # 这里不做像素级估算，只给一个保守的占位值
                    parts.append("x" * 800)
            else:
                parts.append(str(part))
        return " ".join(parts)
    return str(content)


def estimate_tokens(
    messages: list[dict[str, Any]],
    *,
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN,
) -> int:
    """粗估消息列表的 token 数（字符数 / 比例 + 每条消息的固定开销）。"""
    total_chars = 0
    for message in messages:
        total_chars += len(_content_text(message.get("content")))
        # tool_calls 的参数也占 token
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            total_chars += len(str(function.get("name", "")))
            total_chars += len(str(function.get("arguments", "")))
    # 每条消息约 4 token 的协议开销（role/分隔符等）
    return int(total_chars / chars_per_token) + 4 * len(messages)


def message_groups(
    messages: list[dict[str, Any]], *, tool_role: str = "tool"
) -> list[list[int]]:
    """把消息切成**不可分割的组**（下标列表）。

    - ``assistant`` 带 ``tool_calls`` 时，它与其后连续的 ``tool`` 消息是一组；
    - 其余消息各自成组。

    这条规则就是"不切断工具调用与结果"的实现。``tool_role`` 用于兼容
    非 native 引擎：prompt_engineering / structured_outputs 把工具结果写成
    ``role="user"``，但它们在历史里没有 ``tool_calls``，无法可靠配对，
    因此不做跨消息分组（至少不会拆坏协议）。
    """
    groups: list[list[int]] = []
    index = 0
    total = len(messages)
    while index < total:
        message = messages[index]
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            group = [index]
            cursor = index + 1
            while cursor < total and messages[cursor].get("role") == tool_role:
                group.append(cursor)
                cursor += 1
            groups.append(group)
            index = cursor
            continue
        if role == "assistant" and tool_role != "tool":
            # 文本协议（prompt_engineering / structured_outputs）没有 tool_calls
            # 字段，但工具结果会以 "Tool `x` result: ..." 的 user 消息紧随其后。
            # 把它们视为一组，避免摘要时只删掉调用、留下结果。
            group = [index]
            cursor = index + 1
            while cursor < total and _is_tool_result(
                messages[cursor], tool_role=tool_role
            ):
                group.append(cursor)
                cursor += 1
            if len(group) > 1:
                groups.append(group)
                index = cursor
                continue
        groups.append([index])
        index += 1
    return groups


def protected_indices(messages: list[dict[str, Any]]) -> set[int]:
    """永不裁剪的下标：所有 system + 最近一条**非空** user 及其之后的消息。

    锚点要求“非空”是踩出来的：运行时会把空文本 observation 作为最后一条
    ``role=user`` 追加，如果按“最后一条 user”保护，真正的问题反而会被裁掉。
    """
    protected = {
        index for index, message in enumerate(messages) if message.get("role") == "system"
    }
    tail_start = len(messages) - 1  # 兜底：至少保住最后一条
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.get("role") == "user" and _content_text(message.get("content")).strip():
            tail_start = index
            break
    protected.update(range(tail_start, len(messages)))
    return protected


def _is_tool_result(message: dict[str, Any], *, tool_role: str) -> bool:
    """判断一条消息是否是工具结果（覆盖 native 与文本协议两种历史形态）。"""
    role = message.get("role")
    if tool_role == "tool":
        return role == "tool"
    if role != "user":
        return False
    # prompt_engineering / structured_outputs 的历史形态：
    #   Tool `knowledge_search` result: {...}
    # 不能把所有 role=user 都当工具结果——普通用户消息会因此被错误合并/压缩。
    text = _content_text(message.get("content")).lstrip()
    return text.startswith("Tool `") and "` result:" in text[:200]


@dataclass
class TrimResult:
    """一次裁剪的结果与记账信息。"""

    messages: list[dict[str, Any]]
    dropped_groups: int = 0
    compressed_tool_results: int = 0
    tokens_before: int = 0
    tokens_after: int = 0
    did_trim: bool = False

    @property
    def saved_tokens(self) -> int:
        return max(0, self.tokens_before - self.tokens_after)


@dataclass
class TokenBudget:
    """上下文预算：估算 + 按组裁剪。"""

    context_window: int = DEFAULT_CONTEXT_WINDOW
    chars_per_token: float = DEFAULT_CHARS_PER_TOKEN
    fill_ratio: float = DEFAULT_FILL_RATIO
    #: 无论如何都要保留的最近组数（除 system 与最近 user 之外）
    keep_recent_groups: int = 2
    #: 压缩工具结果时保留的字符数
    tool_result_keep_chars: int = TOOL_RESULT_KEEP_CHARS
    _last: TrimResult | None = field(default=None, repr=False)

    @classmethod
    def from_model(cls, model: Any, **kwargs: Any) -> TokenBudget:
        """按模型声明的窗口构造（未声明则用默认值）。"""
        window = getattr(model, "context_window", None) or DEFAULT_CONTEXT_WINDOW
        return cls(context_window=int(window), **kwargs)

    @property
    def limit_tokens(self) -> int:
        """允许占用的 token 上限（窗口 × fill_ratio）。"""
        return int(self.context_window * self.fill_ratio)

    def estimate(self, messages: list[dict[str, Any]]) -> int:
        return estimate_tokens(messages, chars_per_token=self.chars_per_token)

    def over_limit(self, messages: list[dict[str, Any]], *, ratio: float | None = None) -> bool:
        ratio = self.fill_ratio if ratio is None else ratio
        return self.estimate(messages) > int(self.context_window * ratio)

    def fit(
        self,
        messages: list[dict[str, Any]],
        *,
        ratio: float | None = None,
        tool_role: str = "tool",
    ) -> TrimResult:
        """把消息列表裁到预算内。

        ``ratio`` 可临时收紧（用于上下文超长后的**加严重试**）。
        ``tool_role`` 由调用方按 ToolCallEngine 传入：native 是 ``"tool"``，
        prompt/structured 是 ``"user"``。这样工具结果压缩不再只对 native 生效。
        """
        effective_ratio = self.fill_ratio if ratio is None else ratio
        limit = int(self.context_window * effective_ratio)
        before = self.estimate(messages)
        if before <= limit or len(messages) <= 1:
            result = TrimResult(messages=list(messages), tokens_before=before, tokens_after=before)
            self._last = result
            return result

        # ---- 1) 找出受保护的消息：所有 system + 最近一轮（从最后一条**非空** user 起）----
        protected = protected_indices(messages)

        working = [dict(message) for message in messages]
        compressed = 0

        # ---- 2) 优先压缩工具结果（最长且可丢弃）----
        for index in range(len(working)):
            if not _is_tool_result(working[index], tool_role=tool_role):
                continue
            text = _content_text(working[index].get("content"))
            if len(text) <= self.tool_result_keep_chars:
                continue
            working[index]["content"] = (
                text[: self.tool_result_keep_chars]
                + f"…[已压缩，原 {len(text)} 字符]"
            )
            compressed += 1

        after_compress = self.estimate(working)
        if after_compress <= limit:
            result = TrimResult(
                messages=working,
                compressed_tool_results=compressed,
                tokens_before=before,
                tokens_after=after_compress,
                did_trim=compressed > 0,
            )
            self._last = result
            return result

        # ---- 3) 还不够：从最老的中间组开始丢（按组丢，绝不拆组）----
        groups = message_groups(working, tool_role=tool_role)
        # 受保护的组：含 system 或含最近 user 的组
        protected_groups = {
            group_index
            for group_index, group in enumerate(groups)
            if any(index in protected for index in group)
        }
        # 保留最近 keep_recent_groups 个非保护组
        droppable: list[int] = [
            group_index
            for group_index in range(len(groups))
            if group_index not in protected_groups
        ]
        keep = set(droppable[-self.keep_recent_groups :]) if self.keep_recent_groups else set()

        dropped_groups = 0
        drop_indices: set[int] = set()
        for group_index in droppable:
            if group_index in keep:
                continue
            # 从最老的开始丢，直到进入预算
            drop_indices.update(groups[group_index])
            dropped_groups += 1
            candidate = [
                message for index, message in enumerate(working) if index not in drop_indices
            ]
            if self.estimate(candidate) <= limit:
                break

        trimmed = [message for index, message in enumerate(working) if index not in drop_indices]
        after = self.estimate(trimmed)
        result = TrimResult(
            messages=trimmed,
            dropped_groups=dropped_groups,
            compressed_tool_results=compressed,
            tokens_before=before,
            tokens_after=after,
            did_trim=bool(dropped_groups or compressed),
        )
        self._last = result
        return result

    @property
    def last_result(self) -> TrimResult | None:
        return self._last
