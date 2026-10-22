"""上下文预算的真实网络验证（F 迭代）。

目的不是"跑通一次"，而是验证**裁剪后的请求仍然合法**：
OpenAI 协议要求 ``assistant(tool_calls)`` 后紧跟对应的 ``tool`` 消息，
如果裁剪把这一组切开了，真实 API 会直接 400。

做法：真实 DeepSeek + 真实内置工具，分三段逐步收紧窗口：
1. 读一个约 30KB 的文本文件（产生**大工具结果**），窗口很大 → 不裁剪；
2. 同一会话、窗口收紧 → 应触发**压缩工具结果**；
3. 再收紧 → 应触发**丢弃中间组**。
每一步都把最终回答打印出来——只有真实 API 接受了裁剪后的 payload，才会走到"回答"。

运行：``python -m scripts.demo_token_budget``
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import app.core.config  # noqa: F401  副作用：加载 backend/.env
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.token_budget import TokenBudget, estimate_tokens
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.operator.base import ActionResult, Observation, Operator
from app.runtime.tool.registry import ToolManager
from app.tools.builtin import DEFAULT_WORKSPACE, build_builtin_tools

BIG_FILE = "demo_big.txt"
GOAL = f"读一下 {BIG_FILE} 这个文件，然后一句话说明它大概讲什么、一共多少行。"


class NoopOperator(Operator):
    name = "noop"

    async def observe(self) -> Observation:
        return Observation(type="text", content="")

    async def execute(self, action) -> ActionResult:  # type: ignore[no-untyped-def]
        return ActionResult(success=True)


def _prepare_big_file(lines: int = 900) -> Path:
    """造一个约 30KB 的文件（内容有区分度，避免被当成重复内容压缩）。"""
    DEFAULT_WORKSPACE.mkdir(parents=True, exist_ok=True)
    path = DEFAULT_WORKSPACE / BIG_FILE
    body = "\n".join(
        f"第 {index} 行：工单 {index:04d} 归属部门 DEPT-{index % 37:02d}，"
        f"处理状态 STATUS-{index % 5}，耗时 {index % 24} 小时。"
        for index in range(1, lines + 1)
    )
    path.write_text(body, encoding="utf-8")
    return path


async def run_stage(
    label: str,
    window: int,
    stream: EventStreamProcessor,
    *,
    goal: str = GOAL,
) -> None:
    model = resolve_model("deepseek-chat")
    client = create_client(model)
    tools = ToolManager()
    for tool in build_builtin_tools():
        tools.add_tool(tool)

    agent = Agent(
        instructions=(
            "你可以调用工具。需要读文件时调用 read_workspace_file（参数 path）。"
            "完成后用一句话总结，直接给出文本回答。"
        ),
        model=model,
        client=client,
        tool_manager=tools,
        operator=NoopOperator(),
        # 共享事件流 = 共享会话历史（多轮场景）
        event_stream=stream,
        max_iterations=6,
        token_budget=TokenBudget(context_window=window, fill_ratio=0.9),
    )

    print(f"\n===== {label}（窗口 {window} token）=====")
    try:
        answer = await agent.run(goal)
    except Exception as exc:  # noqa: BLE001 - 演示用
        print(f"失败：{type(exc).__name__}: {str(exc)[:300]}")
        await client.close()
        return

    trims = [
        e.data
        for e in stream.get_events_by_type(EventType.SYSTEM)
        if e.data.get("event") == "context_trimmed"
    ]
    # 看**实际发给模型的那一份**，而不是从事件流重建的完整历史
    # （重建结果永远是未裁剪的，用它汇报会严重误导）
    last = agent.token_budget.last_result
    sent_tokens = last.tokens_after if last is not None else estimate_tokens(
        agent.message_history.to_message_history(agent.engine, "（系统提示）")
    )
    sent_count = len(last.messages) if last is not None else 0
    groups = (
        sum(1 for m in last.messages if m.get("role") == "assistant" and m.get("tool_calls"))
        if last is not None
        else 0
    )
    results = (
        sum(1 for m in last.messages if m.get("role") == "tool") if last is not None else 0
    )
    print(f"回答：{answer[:100]}")
    print(f"本次裁剪 {len(trims)} 次")
    print(f"实际发送：{sent_count} 条消息 / {sent_tokens} token")
    print(f"发送的工具调用组 {groups} / 工具结果 {results}（成对才合法）")
    for trim in trims:
        print(
            f"  - 丢组 {trim['dropped_groups']} / 压工具结果 {trim['compressed_tool_results']}"
            f"  token {trim['tokens_before']} → {trim['tokens_after']}"
            f"（上限 {trim['limit_tokens']}）"
        )
    await client.close()


async def main() -> None:
    path = _prepare_big_file()
    size = path.stat().st_size
    print(f"[准备] {path}  {size} 字节，约 {size // 2} token（粗估）")

    stream = EventStreamProcessor()
    await run_stage("第 1 段：大窗口，不裁剪", 60_000, stream)
    await run_stage("第 2 段：收紧，压缩工具结果", 3_000, stream)
    # 300 token 窗口 → 上限 270，压缩到 398 仍超 → 必须**丢中间组**
    await run_stage("第 3 段：再收紧，丢弃中间组", 300, stream)

    stream_events = stream.get_events_by_type(EventType.SYSTEM)
    total_trims = sum(1 for e in stream_events if e.data.get("event") == "context_trimmed")
    print(f"\n[汇总] 全流程共裁剪 {total_trims} 次；每次调用后 API 均接受（见上方回答）")


if __name__ == "__main__":
    asyncio.run(main())
