"""AgentRuntime + 节点薄壳（对应 PROJECT_PLAN §6.4）。

三条不变式（D 迭代的核心，之前都没守住）：

1. **一个任务 = 一条事件流**：所有节点 agent 共享调用方注入的
   ``EventStreamProcessor``。原实现给每个节点 ``EventStreamProcessor()``，
   再接一个 ``global_bus`` 转发——产品链路里 ``AgentSession`` 订阅的是别处，
   结果是"前端看不到多 agent 事件"或出现两套 seq。
2. **agent 的能力来自声明**：每个节点的提示词/执行环境/工具/结果键由
   :class:`~app.workflows.agents.AgentSpec` 决定，不散落在 if-else 里。
3. **中止要穿透图**：LangGraph 不知道什么叫"用户点了停止"。节点入口与出口都检查
   中止信号，命中就抛 :class:`WorkflowAborted`，由上层把任务标成 ABORTED
   （而不是 ERROR——用户主动停的，不是故障）。
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from typing import Any

from app.operators.image import ImageOperator
from app.operators.image_provider import ImageProvider
from app.operators.noop import NoopOperator
from app.runtime.core.agent import Agent
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.memory.token_budget import TokenBudget
from app.runtime.model.base import AgentModel, model_supports_vision
from app.runtime.model.client import ModelClient
from app.runtime.model.resolver import resolve_model
from app.runtime.operator.base import Operator
from app.runtime.skill.manager import SkillManager
from app.runtime.subagent.service import DelegationService, build_delegation_hint
from app.runtime.tool.base import Tool
from app.runtime.tool.registry import ToolManager
from app.workflows.agents import AgentSpec, OperatorKind, default_specs
from app.workflows.state import WorkflowState


class WorkflowAborted(Exception):
    """编排被中止（用户点停止 / 上游取消）。

    单独一个异常类型而不是复用 ``asyncio.CancelledError``：
    前者是"业务上被主动停止"，后者是"运行时取消"，上层需要区别对待
    （任务状态 ABORTED vs 异常退出）。
    """


class AgentRuntime:
    """多 Agent 的运行时工厂：按 spec 建 Runtime Agent，共享一条事件流。"""

    def __init__(
        self,
        *,
        client_factory: Callable[[str], ModelClient],
        event_stream: EventStreamProcessor,
        specs: Mapping[str, AgentSpec] | None = None,
        tool_provider: Callable[[str], Tool | None] | None = None,
        operator_factory: Callable[[], Operator] | None = None,
        image_provider_factory: Callable[[], ImageProvider] | None = None,
        model_id: str = "deepseek-chat",
        on_agent_created: Callable[[Agent], None] | None = None,
        skill_manager_factory: Callable[[], SkillManager] | None = None,
        extra_context: str = "",
        context_compaction: bool = False,
        compaction_max_chars: int = 2000,
        context_window_override: int | None = None,
        delegation_factory: (
            Callable[[str, EventStreamProcessor, ToolManager], DelegationService | None]
            | None
        ) = None,
    ) -> None:
        self._client_factory = client_factory
        # 共享事件流：由调用方（AgentSession）传入，保证"一任务一条流一套 seq"
        self.event_stream = event_stream
        self._specs: dict[str, AgentSpec] = dict(specs or default_specs())
        self._tool_provider = tool_provider
        self._operator_factory = operator_factory or NoopOperator
        self._image_provider_factory = image_provider_factory
        self._model: AgentModel = resolve_model(model_id)
        #: 本运行时用的模型能不能看图。
        #: 编排里"评审 agent 看生成图"会给模型塞 image_url，纯文本模型会 400
        #: （项目真实踩过）。所以这里显式记下能力，供 critic 选策略。
        self.model_id = model_id
        self.supports_vision = model_supports_vision(model_id)
        #: 每个 agent 创建后的回调（用于统一挂审批门等横切逻辑）
        self._on_agent_created = on_agent_created
        #: 每个节点一个 SkillManager（装载状态互不干扰）
        self._skill_manager_factory = skill_manager_factory
        #: 跨节点共享的附加上下文（当前用于长期记忆）
        self._extra_context = extra_context
        #: 节点 Agent 是否启用 LLM 摘要压缩
        self._context_compaction = context_compaction
        self._compaction_max_chars = compaction_max_chars
        self._context_window_override = context_window_override
        #: 按节点类型决定是否给该节点挂 delegation（planner/critic 通常不需要）
        self._delegation_factory = delegation_factory
        self._created: list[Agent] = []
        self._abort = asyncio.Event()

    # ---- 声明与能力 ----
    def spec(self, agent_type: str) -> AgentSpec:
        if agent_type not in self._specs:
            raise KeyError(f"未注册的 agent 类型: {agent_type}")
        return self._specs[agent_type]

    @property
    def specs(self) -> Mapping[str, AgentSpec]:
        return self._specs

    def available_tools(self) -> set[str]:
        """当前运行时可解析到的工具名（用于按能力裁剪计划）。"""
        names: set[str] = set()
        if self._tool_provider is None:
            return names
        for spec in self._specs.values():
            for tool_name in spec.tools:
                if self._tool_provider(tool_name) is not None:
                    names.add(tool_name)
        return names

    def can_run(self, agent_type: str) -> bool:
        """该 agent 的依赖是否齐备（工具可解析、执行环境能造）。"""
        if agent_type not in self._specs:
            return False
        spec = self._specs[agent_type]
        for tool_name in spec.tools:
            if self._tool_provider is None or self._tool_provider(tool_name) is None:
                return False
        if spec.operator is OperatorKind.IMAGE_GENERATE:
            return self._image_provider_factory is not None
        return True

    # ---- 轻量模型调用 ----
    async def ask_model(
        self,
        agent_type: str,
        user_prompt: str,
        *,
        system_prompt: str = "",
    ) -> str:
        """不创建 Agent、不发事件的单次模型调用（供 supervisor 决策用）。

        为什么不复用 ``Agent.run``：supervisor 的输入/输出是内部编排信息，
        写进任务事件流会污染用户可见的对话；这里只要一段 JSON 文本。
        """
        client = self._client_factory(agent_type)
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_prompt})
        request = {"model": self._model.id, **self._model.params, "messages": messages}
        response = await client.chat(request)
        try:
            return str(response["choices"][0]["message"].get("content") or "")
        except (KeyError, IndexError, TypeError):
            return ""

    # ---- 构造 ----
    def create_agent(
        self,
        agent_type: str,
        *,
        image_bytes: bytes | None = None,
        critic_suggestions: str = "",
    ) -> Agent:
        spec = self.spec(agent_type)
        manager = ToolManager()
        for tool_name in spec.tools:
            tool = self._tool_provider(tool_name) if self._tool_provider else None
            if tool is not None:
                manager.add_tool(tool)

        instructions = spec.render_instructions(critic_suggestions) + self._extra_context
        delegation: DelegationService | None = None
        if self._delegation_factory is not None:
            delegation = self._delegation_factory(agent_type, self.event_stream, manager)
            if delegation is not None:
                for tool in delegation.tools():
                    manager.add_tool(tool)
                instructions += build_delegation_hint()

        agent = Agent(
            instructions=instructions,
            model=self._model,
            client=self._client_factory(agent_type),
            tool_manager=manager,
            operator=self._build_operator(spec, image_bytes),
            event_stream=self.event_stream,
            max_iterations=spec.max_iterations,
            # 纯文本模型收到 image_url 会被上游 400（项目真实踩过）。
            # 图像 agent 生成图后，下一轮 observe() 会把它作为截图事件发出——
            # 事件照发（前端要看），但**不能进模型历史**，所以按模型能力置 0。
            max_images_count=5 if self.supports_vision else 0,
            skills=(
                self._skill_manager_factory()
                if self._skill_manager_factory is not None
                else None
            ),
            enable_summary_compaction=self._context_compaction,
            compaction_max_chars=self._compaction_max_chars,
            token_budget=(
                TokenBudget(context_window=int(self._context_window_override))
                if self._context_window_override is not None
                else None
            ),
            delegation_guard=(
                delegation.should_force if delegation is not None else None
            ),
        )
        if delegation is not None:
            delegation.attach(agent)
        self._created.append(agent)
        if self._on_agent_created is not None:
            self._on_agent_created(agent)
        return agent

    def _build_operator(self, spec: AgentSpec, image_bytes: bytes | None) -> Operator:
        if spec.operator is OperatorKind.IMAGE_GENERATE:
            if self._image_provider_factory is None:
                raise RuntimeError(
                    f"agent {spec.name} 需要 image_provider_factory，但未注入"
                )
            return ImageOperator(provider=self._image_provider_factory())
        if spec.operator is OperatorKind.IMAGE_VIEW:
            return ImageOperator(image_bytes=image_bytes)
        return self._operator_factory()

    # ---- 中止 ----
    def abort(self) -> bool:
        """请求中止整个编排（同时中止已创建的节点 agent）。"""
        already = self._abort.is_set()
        self._abort.set()
        for agent in self._created:
            agent.abort()
        return not already

    def should_abort(self) -> bool:
        return self._abort.is_set() or any(
            agent.controller.is_aborted for agent in self._created
        )

    def raise_if_aborted(self) -> None:
        if self.should_abort():
            raise WorkflowAborted("编排已中止")

    @property
    def agents(self) -> list[Agent]:
        """本编排创建过的 agent（供上层汇总状态/排查）。"""
        return list(self._created)


def wrap_agent(runtime: AgentRuntime, agent_type: str) -> Any:
    """节点薄壳：跑一个 Runtime Agent，把结果写回 state，并产出产��。

    返回值类型用 Any 规避 langgraph 1.x 的复杂泛型。
    """

    async def node(state: WorkflowState) -> dict[str, Any]:
        # 入口检查：上一个节点可能刚被中止
        runtime.raise_if_aborted()
        spec = runtime.spec(agent_type)
        agent = runtime.create_agent(
            agent_type,
            image_bytes=state.get("image_bytes"),
            critic_suggestions=state.get("critic_suggestions", ""),
        )
        result = await agent.run(state.get("goal", ""))

        # 出口检查：本轮运行期间用户可能点了停止。
        # 这里必须抛异常而不是"照常返回"——否则图会继续走下一个节点，
        # 用户看到的是"停止后 agent 还在干活"。
        if agent.controller.is_aborted or runtime.should_abort():
            raise WorkflowAborted(f"{agent_type} 执行期间被中止")

        updates: dict[str, Any] = {spec.result_key: result}
        if spec.operator is OperatorKind.IMAGE_GENERATE:
            image = getattr(agent.operator, "generated_image", None)
            if image:
                # 产物必须进 state：critic 要看它，finalize 要返回它
                updates["image_bytes"] = image
        return updates

    node.__name__ = f"node_{agent_type}"
    return node
