"""Demo：真实模型流式输出验证（DeepSeek SSE）。

跑这个脚本不是为了"能跑通"，而是为了拿到**三个可核对的数字**：

1. TTFT（首字延迟）——流式的核心收益；
2. TTLT（整段耗时）；
3. 非流式对照——同样的问题走非流式时，第一个字要等多久（= 整段耗时）。

再核一件事：**流式增量拼起来必须等于落定的完整正文**，否则前端会看到
"打完字又被替换成另一段话"。

运行：cd backend && python -m scripts.demo_stream
要求：backend/.env 已配置 DEEPSEEK_API_KEY（真实调用会消耗少量额度）。
"""

from __future__ import annotations

import asyncio
import os
import time

import app.core.config  # noqa: F401  副作用：加载 backend/.env 到 os.environ
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.tool.registry import ToolManager

_QUESTION = "用三句话解释什么是「Agent 的事件流单一事实源」，直接给答案，不要用工具。"

_INSTRUCTIONS = "你是简洁的技术讲解助手。直接回答，不要输出 JSON，不要调用工具。"


async def _run_streaming() -> tuple[Agent, list[float], float]:
    """跑一次真实流式调用，返回 (agent, 每片到达时刻(相对), 总耗时ms)。"""
    model = resolve_model("deepseek-chat")
    client = create_client(model)
    agent = Agent(
        instructions=_INSTRUCTIONS,
        model=model,
        client=client,
        tool_manager=ToolManager(),
        operator=NoopOperator(),
        event_stream=EventStreamProcessor(),
    )

    started = time.monotonic()
    arrivals: list[float] = []
    printed = {"chars": 0}

    def on_event(event: object) -> None:
        etype = getattr(event, "type", None)
        if etype is not EventType.ASSISTANT_STREAMING_MESSAGE:
            return
        data = getattr(event, "data", {}) or {}
        text = data.get("content") or ""
        arrivals.append((time.monotonic() - started) * 1000)
        # 原位打字机效果（\r 回到行首重画）
        printed["chars"] += len(text)
        print(f"\r[流式] {printed['chars']} 字已到达", end="", flush=True)

    agent.event_stream.subscribe(on_event)
    await agent.run(_QUESTION)
    total_ms = (time.monotonic() - started) * 1000
    print()
    await client.close()
    return agent, arrivals, total_ms


async def _run_non_streaming() -> tuple[float, str, dict[str, int]]:
    """非流式对照：同样的提问，量"拿到完整回答"要多久。"""
    model = resolve_model("deepseek-chat")
    client = create_client(model)
    request = {
        "model": model.id,
        "messages": [
            {"role": "system", "content": _INSTRUCTIONS},
            {"role": "user", "content": _QUESTION},
        ],
        **model.params,
    }
    started = time.monotonic()
    response = await client.chat(request)
    elapsed_ms = (time.monotonic() - started) * 1000
    content = (response.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    usage = response.get("usage") or {}
    await client.close()
    return elapsed_ms, content, usage


def _pct(part: float, whole: float) -> str:
    return f"{part / whole * 100:.1f}%" if whole else "n/a"


async def main() -> None:
    print("=== Demo：真实模型流式验证（DeepSeek）===\n")
    if not (os.environ.get("DEEPSEEK_API_KEY") or os.environ.get("OPENAI_API_KEY")):
        print("错误：未找到 DEEPSEEK_API_KEY，请在 backend/.env 中配置。")
        return

    print(f"提问：{_QUESTION}\n")
    agent, arrivals, wall_ms = await _run_streaming()

    durable = agent.event_stream.get_events_by_type(EventType.ASSISTANT_MESSAGE)[-1].data
    deltas = [
        e.data["content"]
        for e in agent.event_stream.get_events_by_type(EventType.ASSISTANT_STREAMING_MESSAGE)
    ]
    joined = "".join(deltas)
    usage = durable.get("usage") or {}

    print("\n--- 流式指标 ---")
    print(f"chunk 数            : {durable.get('chunk_count')}")
    print(f"TTFT（首个 chunk）  : {durable.get('ttft_ms')} ms   ← 口径同 tarko，等于「流已打开」")
    print(
        f"首字（首个带内容）  : {durable.get('first_content_ms')} ms   "
        "← 用户真正看到第一个字的时间"
    )
    print(f"TTLT（整段耗时）    : {durable.get('ttlt_ms')} ms")
    print(f"流式事件数          : {len(arrivals)}")
    print(f"streamed 标记       : {durable.get('streamed')}")
    print(f"token（prompt/out） : {usage.get('prompt_tokens')}/{usage.get('completion_tokens')}")

    if len(arrivals) >= 2:
        gaps = [b - a for a, b in zip(arrivals, arrivals[1:], strict=False)]
        print(
            f"首片到达 {arrivals[0]:.0f} ms / 末片到达 {arrivals[-1]:.0f} ms；"
            f"片间隔 中位 {sorted(gaps)[len(gaps) // 2]:.0f} ms、最大 {max(gaps):.0f} ms"
        )

    print("\n--- 一致性核对 ---")
    # 流式增量拼起来必须等于落定正文，否则前端会"打完字又被替换"
    consistent = joined == durable.get("content")
    print(f"增量拼接 == 落定正文 : {consistent}")
    print(f"增量总字数           : {len(joined)}")
    if not consistent:
        print(f"  落定正文：{durable.get('content')!r}")
        print(f"  拼接结果：{joined!r}")

    print("\n--- 非流式对照（同样的问题）---")
    non_stream_ms, non_stream_content, non_usage = await _run_non_streaming()
    print(f"非流式拿到完整回答   : {non_stream_ms:.0f} ms")
    print(
        f"非流式 token         : "
        f"{non_usage.get('prompt_tokens')}/{non_usage.get('completion_tokens')}"
    )
    print(f"非流式正文字数       : {len(non_stream_content)}")

    ttft = durable.get("ttft_ms")
    first_content = durable.get("first_content_ms")
    if isinstance(first_content, (int, float)) and non_stream_ms:
        saved = non_stream_ms - first_content
        print(
            f"\n[结论] 用户看到第一个字的时间：流式 {first_content:.0f} ms vs "
            f"非流式 {non_stream_ms:.0f} ms（提前 {saved:.0f} ms，"
            f"仅为非流式的 {_pct(first_content, non_stream_ms)}）"
        )
    if isinstance(ttft, (int, float)) and isinstance(first_content, (int, float)):
        print(
            f"[口径] 首个 chunk {ttft:.0f} ms 与首个带内容 chunk {first_content:.0f} ms "
            f"相差 {first_content - ttft:.0f} ms——只报前者会把体验虚低 "
            f"{first_content / ttft:.1f} 倍"
        )
    print(f"[结论] 全部内容到齐的时间：流式 {wall_ms:.0f} ms vs 非流式 {non_stream_ms:.0f} ms")


if __name__ == "__main__":
    asyncio.run(main())
