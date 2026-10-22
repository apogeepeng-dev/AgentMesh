"""Agent 组装与主循环（Observe → Think → Act）。

把模型客户端、工具注册表、执行环境、事件流组装成一个可运行的 Agent。
模型调用走**流式**主路径：``StreamAdapter`` 把 chunk 流收敛成「一个响应 + 一串
``assistant_streaming_*`` 事件」，因此前端能做打字机渲染，同时 TTFT/TTLT 有数可报。
"""

from __future__ import annotations

import functools
import uuid
from typing import Any

from app.runtime.action.parser import parse_action
from app.runtime.core.error_handler import ErrorHandler
from app.runtime.core.execution_controller import AgentStatus, ExecutionController
from app.runtime.core.hooks import AgentHooks, call_hook
from app.runtime.core.runner.stream_adapter import (
    StreamAdapter,
    StreamInterrupted,
    StreamResult,
)
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.message_history import MessageHistory
from app.runtime.memory.token_budget import TokenBudget
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.operator.base import Action, Observation, Operator
from app.runtime.tool.base import ToolCall
from app.runtime.tool.engine import ToolCallEngineType, create_tool_call_engine
from app.runtime.tool.engine.base import ParsedModelResponse, ToolCallEngine
from app.runtime.tool.processor import ToolProcessor
from app.runtime.tool.registry import ToolManager


class Agent:
    """单个 Agent 的执行内核：模型 + 工具 + 环境 + 事件流。"""

    def __init__(
        self,
        instructions: str,
        model: AgentModel,
        client: ModelClient,
        tool_manager: ToolManager,
        operator: Operator,
        event_stream: EventStreamProcessor,
        engine_type: ToolCallEngineType | str = ToolCallEngineType.NATIVE,
        max_iterations: int = 1000,
        max_images_count: int = 5,
        stream: bool = True,
        enable_streaming_tool_call_events: bool = False,
        error_handler: ErrorHandler | None = None,
        hooks: AgentHooks | None = None,
        token_budget: TokenBudget | None = None,
    ) -> None:
        self.instructions = instructions
        self.model = model
        self.client = client
        self.tool_manager = tool_manager
        self.operator = operator
        self.event_stream = event_stream
        self.max_iterations = max_iterations
        self.max_images_count = max_images_count
        self.stream = stream
        self.engine: ToolCallEngine = create_tool_call_engine(engine_type)
        self.controller = ExecutionController()
        self.message_history = MessageHistory(event_stream, max_images_count=max_images_count)
        # 错误分类 + 重试预算 + 熔断（G 迭代）。默认策略即生效，调用方不必配置
        self.error_handler = error_handler or ErrorHandler()
        # 上下文预算（F 迭代）：按模型声明的窗口裁剪，避免撞 context_length_exceeded
        self.token_budget = token_budget or TokenBudget.from_model(model)
        self._overflow_retried = False
        self.hooks = hooks
        # 重试要留痕：否则"这个任务多花了 2 次请求"事后无法解释
        if self.error_handler.on_retry is None:
            self.error_handler.on_retry = self._emit_retry
        # 工具执行同样要能被打断：把"是否已中止"注入 ToolProcessor
        self.tool_processor = ToolProcessor(
            self.tool_manager, self.event_stream, should_abort=self.controller.should_abort
        )
        self.stream_adapter = StreamAdapter(
            event_stream,
            # 客户端自己声明是否真流式：决定 TTFT 数字的口径是否可信
            real_stream=getattr(client, "supports_streaming", False),
            enable_streaming_tool_call_events=enable_streaming_tool_call_events,
        )

    async def run(self, user_message: str) -> str:
        """执行一次完整循环，返回最终回答。"""
        self.controller.start()
        # 每次运行重置重试预算（熔断器状态跨任务保留）
        self.error_handler.reset()
        self._overflow_retried = False
        self.event_stream.create_event(EventType.AGENT_RUN_START)
        self.event_stream.create_event(EventType.USER_MESSAGE, {"content": user_message})
        await call_hook(
            self.hooks.on_run_start if self.hooks else None,
            user_message,
            hooks=self.hooks,
            name="on_run_start",
        )

        final_answer = ""
        try:
            for _ in range(self.max_iterations):
                if self.controller.is_aborted:
                    break
                observation = await self.operator.observe()
                self.event_stream.create_event(
                    EventType.ENVIRONMENT_INPUT, self._observation_data(observation)
                )
                parsed = await self._think()
                await call_hook(
                    self.hooks.on_think if self.hooks else None,
                    parsed,
                    hooks=self.hooks,
                    name="on_think",
                )
                # 思考期间被中止（例如用户在流式输出中途点"停止"）：不要再行动。
                # 否则会拿半截模型输出去执行工具/动作，而副作用无法撤销。
                if self.controller.is_aborted:
                    break
                if parsed.tool_calls:
                    await self._act_on_tools(parsed.tool_calls)
                    continue
                action: Action = parse_action(parsed.content)
                if action.type == "finished":
                    final_answer = str(action.inputs.get("answer", parsed.content))
                    self.event_stream.create_event(
                        EventType.FINAL_ANSWER, {"content": final_answer}
                    )
                    break
                # 动作执行前后发状态事件（长耗时动作如生成图片，前端状态条据此
                # 显示进度，消除静默期）。用 THINKING 而非 TOOL_CALL/TOOL_RESULT：
                # 后者会被 MessageHistory 重建为 tool 消息，而 ReAct 文本协议的
                # 助手消息没有配套 tool_calls 字段，OpenAI 兼容接口会 400。
                self.event_stream.create_event(
                    EventType.ASSISTANT_THINKING_MESSAGE,
                    {"phase": "action_start", "name": action.type, "arguments": action.inputs},
                )
                await call_hook(
                    self.hooks.before_action if self.hooks else None,
                    action,
                    hooks=self.hooks,
                    name="before_action",
                )
                action_error: BaseException | None = None
                try:
                    # 动作**不重试**：点击/生图/写文件都不是幂等操作，
                    # 重试会造成重复副作用。仍记录熔断失败。
                    await self.error_handler.run(
                        functools.partial(self.operator.execute, action),
                        label=f"action:{action.type}",
                        allow_retry=False,
                    )
                except Exception as exc:
                    action_error = exc
                    self.event_stream.create_event(
                        EventType.ASSISTANT_THINKING_MESSAGE,
                        {"phase": "action_end", "name": action.type, "error": str(exc)},
                    )
                    raise
                finally:
                    await call_hook(
                        self.hooks.after_action if self.hooks else None,
                        action,
                        action_error,
                        hooks=self.hooks,
                        name="after_action",
                    )
                self.event_stream.create_event(
                    EventType.ASSISTANT_THINKING_MESSAGE,
                    {"phase": "action_end", "name": action.type},
                )
            if not self.controller.is_aborted:
                self.controller.finish()
        except StreamInterrupted as exc:
            # 流式已输出内容时不可重试（classify 已判 FATAL）：
            # 保留可读的错误，同时把"截断"这件事记进事件流
            self.controller.fail(str(exc))
            self.event_stream.create_event(
                EventType.SYSTEM,
                {
                    "event": "stream_interrupted",
                    "emitted": exc.emitted,
                    "chunk_count": exc.chunk_count,
                    "reason": str(exc),
                },
            )
            await call_hook(
                self.hooks.on_error if self.hooks else None,
                exc,
                hooks=self.hooks,
                name="on_error",
            )
            raise
        except Exception as exc:
            self.controller.fail(str(exc))
            await call_hook(
                self.hooks.on_error if self.hooks else None,
                exc,
                hooks=self.hooks,
                name="on_error",
            )
            raise
        else:
            await call_hook(
                self.hooks.on_finish if self.hooks else None,
                final_answer,
                hooks=self.hooks,
                name="on_finish",
            )
        finally:
            self.event_stream.create_event(EventType.AGENT_RUN_END)
        return final_answer

    # ---- 控制面 ----
    def abort(self) -> bool:
        """请求中止本次执行，返回是否真的改变了状态。

        供上层（API / AgentSession）调用；中止在下一个检查点生效：
        流式循环的每个 chunk 之间、每个工具调用之前、每轮循环开头。
        """
        return self.controller.abort()

    @property
    def status(self) -> AgentStatus:
        """当前执行状态。"""
        return self.controller.status

    # ---- 私有 ----
    def _emit_retry(self, label: str, attempt: int, exc: BaseException) -> None:
        from app.runtime.core.error_handler import classify

        self.event_stream.create_event(
            EventType.SYSTEM,
            {
                "event": "retry",
                "label": label,
                "attempt": attempt,
                "kind": classify(exc).value,
                "error": str(exc)[:200],
                **self.error_handler.describe(),
            },
        )

    async def _think(self) -> ParsedModelResponse:
        """调模型：默认走流式（StreamAdapter 收敛响应 + 广播增量事件）。

        重试在这一层做，且有个**关键约束**：``stream_chat`` 返回的是一次性生成器，
        被消费过就不能重放，所以每次尝试都必须**重新创建生成器**——
        不能在循环外建好再重试（那样第二次拿到的是空流，会静默成功并产出空响应）。

        上下文预算也在这里生效：超预算先按组裁剪并在事件流留痕；
        若上游仍以 ``context_length_exceeded`` 拒绝，则**更狠地裁一次再重试一次**。
        """
        tools = self.tool_manager.get_tools()
        system_prompt = self.engine.prepare_prompt(self.instructions, tools)

        # message_id 把流式增量与随后落定的 assistant_message 关联起来，
        # 客户端据此判断"哪些增量属于同一条消息"（对应 tarko 的 messageId）
        message_id = uuid.uuid4().hex

        # 每次尝试都用当前的 ratio 重建请求（加严重试会收紧它）
        request_holder: dict[str, dict[str, Any]] = {}

        def build_request(ratio: float | None) -> None:
            messages = self.message_history.to_message_history(self.engine, system_prompt)
            trim = self.token_budget.fit(messages, ratio=ratio)
            if trim.did_trim:
                self.event_stream.create_event(
                    EventType.SYSTEM,
                    {
                        "event": "context_trimmed",
                        "dropped_groups": trim.dropped_groups,
                        "compressed_tool_results": trim.compressed_tool_results,
                        "tokens_before": trim.tokens_before,
                        "tokens_after": trim.tokens_after,
                        "saved_tokens": trim.saved_tokens,
                        "limit_tokens": int(
                            self.token_budget.context_window
                            * (ratio if ratio is not None else self.token_budget.fill_ratio)
                        ),
                    },
                )
            request_holder["request"] = self.engine.prepare_request(
                trim.messages, tools, self._base_params()
            )

        def attempt() -> Any:
            request = request_holder["request"]
            if self.stream:
                return self.stream_adapter.consume(
                    self.client.stream_chat(request),
                    self.engine,
                    message_id,
                    # chunk 级中止检查：让"停止"在流式输出中途就能生效
                    should_abort=self.controller.should_abort,
                )
            return self._non_streaming(request)

        build_request(None)
        try:
            result = await self.error_handler.run(attempt, label="model", allow_retry=True)
        except Exception as exc:
            if not self._can_retry_after_overflow(exc):
                raise
            # 上下文超长 → 收紧到 fill_ratio 的一半再试一次（只试一次，避免无限循环）
            self.event_stream.create_event(
                EventType.SYSTEM,
                {
                    "event": "context_overflow_retry",
                    "ratio": self.token_budget.fill_ratio / 2,
                    "error": str(exc)[:200],
                },
            )
            build_request(self.token_budget.fill_ratio / 2)
            result = await self.error_handler.run(attempt, label="model", allow_retry=False)

        self.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, self._assistant_data(result, message_id)
        )
        return result.parsed

    def _can_retry_after_overflow(self, exc: BaseException) -> bool:
        """上下文超长时允许"裁剪后重试一次"。已重试过就不再试。"""
        from app.runtime.core.error_handler import ErrorKind, classify

        if classify(exc) is not ErrorKind.CONTEXT_OVERFLOW:
            return False
        if self._overflow_retried:
            return False
        self._overflow_retried = True
        return True

    async def _non_streaming(self, request: dict[str, Any]) -> StreamResult:
        response = await self.client.chat(request)
        return StreamResult(
            parsed=self.engine.parse_model_response(response),
            usage=response.get("usage"),
        )

    async def _act_on_tools(self, tool_calls: list[ToolCall]) -> None:
        await self.tool_processor.process_tool_calls(tool_calls)

    def _base_params(self) -> dict[str, Any]:
        return {"model": self.model.id, **self.model.params}

    @staticmethod
    def _observation_data(observation: Observation) -> dict[str, Any]:
        return {
            "type": observation.type,
            "content": observation.content,
            "metadata": observation.metadata,
        }

    @staticmethod
    def _assistant_data(result: StreamResult, message_id: str) -> dict[str, Any]:
        parsed = result.parsed
        return {
            "content": parsed.content,
            "reasoning_content": parsed.reasoning_content,
            "tool_calls": [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in parsed.tool_calls
            ],
            "finish_reason": parsed.finish_reason,
            "usage": result.usage,
            "message_id": message_id,
            "ttft_ms": result.ttft_ms,
            "first_content_ms": result.first_content_ms,
            "ttlt_ms": result.ttlt_ms,
            "chunk_count": result.chunk_count,
            # streamed=False 表示后端不是真流式，此时 ttft_ms 是"整段响应耗时"，
            # 不能当首字延迟报出去（口径纪律）
            "streamed": result.streamed,
        }
