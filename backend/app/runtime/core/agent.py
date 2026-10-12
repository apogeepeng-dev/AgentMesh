"""Agent 组装与主循环（Observe → Think → Act）。

把模型客户端、工具注册表、执行环境、事件流组装成一个可运行的 Agent。
当前为非流式主循环；更细粒度的 runner 子组件（LLMProcessor / ToolProcessor /
StreamAdapter）在 Phase 3 接入真实模型客户端与 SSE 流式输出时再拆分。
"""

from __future__ import annotations

from typing import Any

from app.runtime.action.parser import parse_action
from app.runtime.core.execution_controller import ExecutionController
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
    ) -> None:
        self.instructions = instructions
        self.model = model
        self.client = client
        self.tool_manager = tool_manager
        self.operator = operator
        self.event_stream = event_stream
        self.max_iterations = max_iterations
        self.max_images_count = max_images_count
        self.engine: ToolCallEngine = create_tool_call_engine(engine_type)
        self.controller = ExecutionController()
        self.message_history = MessageHistory(event_stream, max_images_count=max_images_count)
        self.tool_processor = ToolProcessor(self.tool_manager, self.event_stream)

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

    # ---- 私有 ----
    async def _think(self) -> ParsedModelResponse:
        tools = self.tool_manager.get_tools()
        system_prompt = self.engine.prepare_prompt(self.instructions, tools)
        messages = self.message_history.to_message_history(self.engine, system_prompt)
        request = self.engine.prepare_request(messages, tools, self._base_params())
        response = await self.client.chat(request)
        parsed = self.engine.parse_model_response(response)
        usage = response.get("usage")  # OpenAI 格式 {"prompt_tokens", "completion_tokens", ...}
        self.event_stream.create_event(
            EventType.ASSISTANT_MESSAGE, self._assistant_data(parsed, usage)
        )
        return parsed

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
    def _assistant_data(
        parsed: ParsedModelResponse, usage: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return {
            "content": parsed.content,
            "reasoning_content": parsed.reasoning_content,
            "tool_calls": [
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
                for tc in parsed.tool_calls
            ],
            "finish_reason": parsed.finish_reason,
            "usage": usage,
        }
