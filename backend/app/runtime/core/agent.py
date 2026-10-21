"""Agent 组装与主循环（Observe → Think → Act）。

把模型客户端、工具注册表、执行环境、事件流组装成一个可运行的 Agent。
模型调用走**流式**主路径：``StreamAdapter`` 把 chunk 流收敛成「一个响应 + 一串
``assistant_streaming_*`` 事件」，因此前端能做打字机渲染，同时 TTFT/TTLT 有数可报。
"""

from __future__ import annotations

import uuid
from typing import Any

from app.runtime.action.parser import parse_action
from app.runtime.core.execution_controller import AgentStatus, ExecutionController
from app.runtime.core.runner.stream_adapter import StreamAdapter, StreamResult
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.event.events import EventType
from app.runtime.memory.message_history import MessageHistory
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
        self.event_stream.create_event(EventType.AGENT_RUN_START)
        self.event_stream.create_event(EventType.USER_MESSAGE, {"content": user_message})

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
                try:
                    await self.operator.execute(action)
                except Exception as exc:
                    self.event_stream.create_event(
                        EventType.ASSISTANT_THINKING_MESSAGE,
                        {"phase": "action_end", "name": action.type, "error": str(exc)},
                    )
                    raise
                self.event_stream.create_event(
                    EventType.ASSISTANT_THINKING_MESSAGE,
                    {"phase": "action_end", "name": action.type},
                )
            if not self.controller.is_aborted:
                self.controller.finish()
        except Exception as exc:
            self.controller.fail(str(exc))
            raise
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
    async def _think(self) -> ParsedModelResponse:
        """调模型：默认走流式（StreamAdapter 收敛响应 + 广播增量事件）。"""
        tools = self.tool_manager.get_tools()
        system_prompt = self.engine.prepare_prompt(self.instructions, tools)
        messages = self.message_history.to_message_history(self.engine, system_prompt)
        request = self.engine.prepare_request(messages, tools, self._base_params())

        # message_id 把流式增量与随后落定的 assistant_message 关联起来，
        # 客户端据此判断"哪些增量属于同一条消息"（对应 tarko 的 messageId）
        message_id = uuid.uuid4().hex
        if self.stream:
            result = await self.stream_adapter.consume(
                self.client.stream_chat(request),
                self.engine,
                message_id,
                # chunk 级中止检查：让"停止"在流式输出中途就能生效
                should_abort=self.controller.should_abort,
            )
        else:
            response = await self.client.chat(request)
            result = StreamResult(
                parsed=self.engine.parse_model_response(response),
                usage=response.get("usage"),
            )

        self.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, self._assistant_data(result, message_id)
        )
        return result.parsed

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
