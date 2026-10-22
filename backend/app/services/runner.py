"""任务运行器抽象（对应 PROJECT_PLAN §8.2 的 AgentSession 职责拆分）。

为什么要这一层：``AgentSession`` 原先硬依赖"一个 Agent"——它直接读
``self.agent.controller`` / ``self.agent.operator`` / ``self.agent.event_stream``。
接多智能体后，"agent"是一整张图，没有单一实例可读。

抽出 ``TaskRunner`` 后，AgentSession 只依赖四个能力：
``event_stream`` / ``controller`` / ``run`` / ``abort``（外加产物与兜底生成）。
于是 B 迭代的停止链路、事件落库、任务状态映射**原样复用**，不需要在图和单 agent
之间写 if-else。

两个实现的差异被刻意收在很小的接口里：
- ``SingleAgentRunner``：一个 Agent，controller 就是 Agent 自己的（语义不变）；
- ``WorkflowRunner``：一整张图，controller 是编排级的，abort 会穿透到所有节点。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from app.runtime.core.execution_controller import ExecutionController
from app.runtime.event.bus import EventStreamProcessor
from app.workflows.runtime import AgentRuntime, WorkflowAborted


class TaskRunner(Protocol):
    """一次任务执行的抽象（AgentSession 只依赖这些）。"""

    @property
    def event_stream(self) -> EventStreamProcessor: ...

    @property
    def controller(self) -> ExecutionController: ...

    async def run(self, goal: str) -> str: ...

    def abort(self) -> bool: ...

    def generated_image(self) -> bytes | None: ...

    async def fallback_generate(self, prompt: str) -> bytes | None: ...


class SingleAgentRunner:
    """单 Agent 运行器（对话 / 纯图像任务走这条，行为与之前完全一致）。"""

    def __init__(self, agent: Any) -> None:
        self.agent = agent

    @property
    def event_stream(self) -> EventStreamProcessor:
        return self.agent.event_stream

    @property
    def controller(self) -> ExecutionController:
        return self.agent.controller

    async def run(self, goal: str) -> str:
        return await self.agent.run(goal)

    def abort(self) -> bool:
        return self.agent.abort()

    def generated_image(self) -> bytes | None:
        return getattr(self.agent.operator, "generated_image", None)

    async def fallback_generate(self, prompt: str) -> bytes | None:
        """兜底生图：模型没按协议触发 generate_image 时，直接用 goal 生成。

        这是"聊天画图必然出图"的保证（见 ITERATIONS 回溯条目）。
        只有单 agent 路径需要它；workflow 由 image 节点自己负责。
        """
        operator = self.agent.operator
        if getattr(operator, "generated_image", None) is not None:
            return None
        execute = getattr(operator, "execute", None)
        if execute is None:  # pragma: no cover - 非图像 operator
            return None
        from app.runtime.operator.base import Action

        await execute(Action(type="generate_image", inputs={"prompt": prompt}))
        return getattr(operator, "generated_image", None)


class WorkflowRunner:
    """多智能体运行器：跑整张 LangGraph 图。"""

    def __init__(
        self,
        *,
        graph: Any,
        runtime: AgentRuntime,
        task_id: str,
        fallback_image: Callable[[str], Awaitable[bytes | None]] | None = None,
        initial_state: dict[str, Any] | None = None,
    ) -> None:
        self.graph = graph
        self.runtime = runtime
        self.task_id = task_id
        self._controller = ExecutionController()
        self._state: dict[str, Any] = {}
        #: 兜底生图（与单 agent 路径同语义）：workflow 没产出图时用它
        self._fallback_image = fallback_image
        #: 预设计划（跳过 planner 时由调用方给）
        self._initial_state = initial_state or {}

    @property
    def event_stream(self) -> EventStreamProcessor:
        return self.runtime.event_stream

    @property
    def controller(self) -> ExecutionController:
        return self._controller

    async def run(self, goal: str) -> str:
        self._controller.start()
        try:
            self._state = await self.graph.ainvoke(
                {"goal": goal, **self._initial_state},
                config={"configurable": {"thread_id": self.task_id}},
            )
        except WorkflowAborted:
            # 用户主动停止：不是故障，标 ABORTED（与单 agent 语义一致）
            self._controller.abort()
            return ""
        except Exception as exc:
            self._controller.fail(str(exc))
            raise
        if not self._controller.is_aborted:
            self._controller.finish()
        return str(self._state.get("final_result") or "")

    def abort(self) -> bool:
        self.runtime.abort()
        return self._controller.abort()

    def generated_image(self) -> bytes | None:
        return self._state.get("image_bytes")

    async def fallback_generate(self, prompt: str) -> bytes | None:
        """workflow 没出图时的兜底（保持"必然出图"的可用性承诺）。"""
        if self._state.get("image_bytes") is not None:
            return None
        if self._fallback_image is None:
            return None
        image = await self._fallback_image(prompt)
        if image:
            self._state["image_bytes"] = image
        return image
