"""AgentService 桥接（对应 tarko `AgentSession` / agent-server-next services）。

职责：把 server 层的 Task 转换成一次 Runtime Agent 运行，在后台跑，
并把事件流一分为二：durable 事件落库（供回放）、全部事件推入实时队列（供 SSE）。
AgentSession 是"会话包装器"（§8.2），Agent 本身不持有 Session。

图像意图：goal 命中图像关键词时，自动构建带真实 ImageProvider 的 Image Agent
（见 ``is_image_goal`` / ``_build_agent``），生成的图以 screenshot 事件推给前端，
并通过 ``max_images_count=0`` 保证截图不进文本模型的历史（deepseek-chat 等纯文本
模型收到 image_url 会 400）。
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.auth.approvals import DEFAULT_TIMEOUT_SECONDS as DEFAULT_APPROVAL_TIMEOUT
from app.auth.approvals import ApprovalService
from app.auth.gate import ApprovalGate
from app.dao.entities import StoredEvent, Task, TaskStatus
from app.dao.factory import DAOFactory
from app.dao.repositories import EventStore, TaskRepository
from app.observability.trace import Trace, build_trace
from app.operators.http_image_provider import create_image_provider
from app.operators.image import ImageOperator
from app.operators.image_provider import ImageProvider
from app.operators.noop import NoopOperator
from app.rag.knowledge import build_knowledge_search_tool
from app.rag.knowledge_base import KnowledgeBase
from app.runtime.core.agent import Agent
from app.runtime.core.execution_controller import AgentStatus
from app.runtime.event.bus import EventStreamProcessor, is_streaming_event_type
from app.runtime.event.events import BaseEvent, EventType
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.model.content import image_bytes_to_data_url
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.operator.base import Action, Operator
from app.runtime.tool.registry import ToolManager
from app.tools.builtin import build_builtin_tools

DEFAULT_INSTRUCTIONS = "你是 AgentMesh 的智能助手，请根据用户目标逐步完成任务。"

#: 接入知识库后追加的检索指引。
#: 用"追加"而不是替换默认 instructions，是为了不覆盖调用方传入的自定义提示词；
#: 只加"先检索再回答 + 标注来源"，不强制 JSON 输出（避免与工具调用互相干扰）。
KNOWLEDGE_HINT = (
    "\n\n你可以调用 `knowledge_search` 工具检索企业知识库。"
    "遇到事实、数据、政策、流程类问题时，应先检索再作答；"
    "答案中请标注引用的文档与章节（工具会返回带来源的片段）。"
)

IMAGE_AGENT_INSTRUCTIONS = (
    "你是图像生成 Agent。用户要一张图时，按两步输出 JSON：\n"
    '第 1 步输出：{"action_type": "generate_image", "inputs": '
    '{"prompt": "<英文画面描述>"}}\n'
    "第 2 步：图片生成后你无法看到图片，不要尝试分析它，直接输出："
    '{"action_type": "finished", "answer": "图片已生成完成，已展示在对话中 ✅"}'
)

# 图像意图关键词（启发式；命中即走图像生成链路）
_IMAGE_KEYWORDS = (
    "画", "生成", "图片", "图像", "插图", "海报", "logo", "壁纸",
    "image", "draw", "picture", "photo", "paint", "poster", "generate",
)

ARTIFACTS_DIR = Path(__file__).resolve().parents[2] / "artifacts"  # backend/artifacts


def is_image_goal(goal: str) -> bool:
    """启发式判断目标是否与图像生成相关。"""
    lowered = goal.lower()
    return any(kw in lowered for kw in _IMAGE_KEYWORDS)


def _to_task_status(status: AgentStatus) -> TaskStatus:
    """把 Runtime 的 AgentStatus 映射到 server 层的 TaskStatus。"""
    match status:
        case AgentStatus.ABORTED:
            return TaskStatus.ABORTED
        case AgentStatus.ERROR:
            return TaskStatus.ERROR
        case _:
            return TaskStatus.FINISHED


class AgentSession:
    """一次任务的会话包装器：构建 Agent → 后台 run → 事件落库 + 推流。"""

    def __init__(
        self,
        task: Task,
        agent: Agent,
        task_repo: TaskRepository,
        event_store: EventStore,
    ) -> None:
        self.task = task
        self.agent = agent
        self.task_repo = task_repo
        self.event_store = event_store
        self.queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self._inbound: asyncio.Queue[BaseEvent | None] = asyncio.Queue()
        self._seq = 0

    def start(self) -> None:
        """在事件循环中后台启动运行（非阻塞）。"""
        asyncio.create_task(self._run())

    def abort(self) -> bool:
        """请求中止本次运行，返回是否真的改变了状态。

        先在事件流里留一条 ``SYSTEM`` 审计事件（durable，可回放），再置中止——
        这样"谁在什么时候停了任务"在 Trace 里查得到，而不是只体现在最终状态上。
        """
        was_running = self.agent.controller.is_running
        if was_running:
            self.agent.event_stream.create_event(
                EventType.SYSTEM,
                {"event": "stop_requested", "reason": "user", "task_id": self.task.id},
            )
        return self.agent.abort()

    async def _run(self) -> None:
        # 同步事件回调 → 异步队列（订阅回调是同步的，持久化/推流是异步的）
        unsubscribe = self.agent.event_stream.subscribe(self._enqueue)
        drain = asyncio.create_task(self._drain())
        did_fallback = False
        try:
            await self.agent.run(self.task.goal)
        except Exception:
            # agent.run 内部已把异常记录进 controller 并置 ERROR 后 re-raise；
            # 这里吞掉，只负责把任务状态落库，避免后台任务产生未捕获异常告警。
            pass
        finally:
            try:
                # 兜底：图像意图但模型没触发 generate_image（例如直接回了文字），
                # 仍要出图——保证"聊天画图"必然有结果
                did_fallback = await self._fallback_generate_if_needed()
            finally:
                unsubscribe()
                await self._inbound.put(None)
                await drain
                self._save_generated_image()
                status = self._resolve_status(did_fallback)
                await self.task_repo.update_status(self.task.id, status)
                await self.queue.put(None)

    async def _fallback_generate_if_needed(self) -> bool:
        """图像意图但未生成图时的兜底：直接用 goal 当 prompt 生成，并推送截图事件。"""
        # 用户已点"停止"时不能兜底出图——那等于无视停止指令，还白花一次生成成本
        if self.agent.controller.is_aborted:
            return False
        if not is_image_goal(self.task.goal):
            return False
        operator = self.agent.operator
        if not hasattr(operator, "generated_image") or operator.generated_image is not None:
            return False
        try:
            await operator.execute(Action(type="generate_image", inputs={"prompt": self.task.goal}))
        except Exception:
            return False
        image = operator.generated_image
        if image is None:
            return False
        # 截图事件推给前端（TracePanel 直接渲染）
        self.agent.event_stream.create_event(
            EventType.ENVIRONMENT_INPUT,
            {
                "type": "screenshot",
                "content": image_bytes_to_data_url(image, mime=_sniff_mime(image)),
                "metadata": {"fallback": True},
            },
        )
        # 模型若完全没给 final_answer，补一条（前端已把截图内嵌到对话里）
        if not self.agent.event_stream.get_events_by_type(EventType.FINAL_ANSWER):
            self.agent.event_stream.create_event(
                EventType.FINAL_ANSWER, {"content": "图片已生成完成 ✅"}
            )
        return True

    def _resolve_status(self, did_fallback: bool) -> TaskStatus:
        if self.agent.controller.is_aborted:
            return TaskStatus.ABORTED
        if did_fallback:
            return TaskStatus.FINISHED
        return _to_task_status(self.agent.controller.status)

    def _save_generated_image(self) -> None:
        """图像任务：把生成的图片落盘到 artifacts/（供用户取用）。"""
        image = getattr(self.agent.operator, "generated_image", None)
        if not image:
            return
        ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        name = f"task_{self.task.id}_{int(time.time())}.jpg"
        (ARTIFACTS_DIR / name).write_bytes(image)

    def _enqueue(self, event: BaseEvent) -> None:
        self._inbound.put_nowait(event)

    async def _drain(self) -> None:
        while True:
            event = await self._inbound.get()
            if event is None:
                return
            streaming = is_streaming_event_type(event.type)
            payload: dict[str, Any] = {
                "id": event.id,
                "type": event.type.value,
                "data": event.data,
                "timestamp": event.timestamp,
            }
            if streaming:
                # 流式事件只推流、不落库。它的 seq 用**当前 durable 游标**，
                # 这样客户端的 `events?after=` 永远不会因为流式事件而前进或跳号：
                # 只有 durable 事件才推进游标，重连时既不会漏掉 durable 事件
                # （漏 final_answer 是会真丢结果的），也不会重复收到已落库的事件。
                payload["seq"] = self._seq
                payload["streaming"] = True
            else:
                # seq 以**落库分配的值**为准（单一编号空间）：
                # 推流用的 seq 与回放用的 seq 必须是同一套，否则
                # `events?after=` 会跳过事件——这个坑正是流式事件上线后暴露的。
                stored = await self.event_store.append(
                    StoredEvent(
                        id=event.id,
                        task_id=self.task.id,
                        type=event.type.value,
                        data=event.data,
                        timestamp=event.timestamp,
                    )
                )
                self._seq = stored.seq
                payload["seq"] = stored.seq
            await self.queue.put(payload)


def _sniff_mime(image: bytes) -> str:
    """按文件头判断 mime（JPEG/PNG；默认 image/jpeg）。"""
    if image.startswith(b"\x89PNG"):
        return "image/png"
    return "image/jpeg"


class AgentService:
    """Task → Runtime Agent 的桥接层。"""

    def __init__(
        self,
        dao_factory: DAOFactory,
        client_factory: Callable[[AgentModel], ModelClient] = create_client,
        operator_factory: Callable[[], Operator] = NoopOperator,
        instructions: str = DEFAULT_INSTRUCTIONS,
        image_provider_factory: Callable[[], ImageProvider] | None = None,
        knowledge_base: KnowledgeBase | None = None,
        approval_service: ApprovalService | None = None,
        enable_builtin_tools: bool = False,
        approval_timeout: float | None = DEFAULT_APPROVAL_TIMEOUT,
        builtin_workspace: Path | None = None,
    ) -> None:
        self.dao = dao_factory
        self._client_factory = client_factory
        self._operator_factory = operator_factory
        self.instructions = instructions
        # 图像链路默认用真实 HTTP Provider（pollinations / OpenAI 兼容）；测试可注入 mock
        self._image_provider_factory = image_provider_factory or create_image_provider
        # 知识库（RAG）。默认 None = 不注册检索工具，行为与以前一致
        self.knowledge_base = knowledge_base
        # HITL：给了审批服务才会挂审批门（否则高危工具一律拒绝，仍是安全默认）
        self._approval_service = approval_service
        self._enable_builtin_tools = enable_builtin_tools
        self._approval_timeout = approval_timeout
        # 内置工具的工作区（写文件只能落在这里）；None 用默认 backend/artifacts/workspace
        self._builtin_workspace = builtin_workspace
        self._sessions: dict[str, AgentSession] = {}

    async def create_task(
        self, goal: str, model_id: str = "deepseek-chat", session_id: str | None = None
    ) -> Task:
        task = Task(goal=goal, model_id=model_id, session_id=session_id)
        await self.dao.task_repository().create(task)
        return task

    async def get_task(self, task_id: str) -> Task | None:
        return await self.dao.task_repository().get(task_id)

    async def list_tasks(self, session_id: str | None = None) -> list[Task]:
        return await self.dao.task_repository().list(session_id)

    async def run_task(self, task_id: str) -> Task:
        task = await self.dao.task_repository().get(task_id)
        if task is None:
            raise KeyError(f"任务不存在: {task_id}")
        agent = self._build_agent(task)
        # 多轮记忆：把同 session 先前任务的持久化事件回灌进本次事件流，
        # MessageHistory 重建消息列表时自然带上历史轮次
        await self._hydrate_session_history(agent, task)
        session = AgentSession(
            task, agent, self.dao.task_repository(), self.dao.event_store()
        )
        self._sessions[task_id] = session
        await self.dao.task_repository().update_status(task_id, TaskStatus.RUNNING)
        session.start()
        return task

    def get_queue(self, task_id: str) -> asyncio.Queue[dict[str, Any] | None]:
        session = self._sessions.get(task_id)
        if session is None:
            raise KeyError(f"任务尚未运行: {task_id}")
        return session.queue

    async def stop_task(self, task_id: str) -> tuple[Task, bool]:
        """请求停止一个正在运行的任务，返回 ``(任务, 是否真的中止)``。

        三种情况分开处理，避免把已完成的任务误改成 aborted：

        - 任务不存在 → ``KeyError``（路由映射 404）
        - 任务存在但从未运行 / 已结束 → 返回 ``(task, False)``，状态不变
        - 正在运行 → 置中止信号，返回 ``(task, True)``；最终状态由后台
          ``AgentSession._run`` 的收尾逻辑落库（它会写 ABORTED）
        """
        task = await self.dao.task_repository().get(task_id)
        if task is None:
            raise KeyError(f"任务不存在: {task_id}")
        session = self._sessions.get(task_id)
        if session is None:
            return task, False
        return task, session.abort()

    # 会话记忆回灌的事件类型白名单：只进文本消息类事件。
    # 跳过 screenshot 类 ENVIRONMENT_INPUT——纯文本模型收到 image_url 消息会 400。
    # streaming 类事件本就不落库，无需处理。
    _HYDRATABLE_TYPES = (
        EventType.USER_MESSAGE,
        EventType.ASSISTANT_MESSAGE,
        EventType.TOOL_RESULT,
        EventType.ENVIRONMENT_INPUT,
    )
    _HYDRATE_MAX_EVENTS = 50  # 封顶防上下文膨胀

    async def _hydrate_session_history(self, agent: Agent, task: Task) -> None:
        """把同 session 先前任务的持久化事件回灌进本次事件流（多轮记忆）。

        遵循"事件流是唯一事实源"：不直接改 MessageHistory，只把 durable 事件
        按时间序重放进内存流，历史重建逻辑保持不变。回放在订阅者接入前完成，
        因此不会重复推流给前端。
        """
        if not task.session_id:
            return
        prior_tasks = await self.dao.task_repository().list(task.session_id)
        prior_ids = [t.id for t in prior_tasks if t.id != task.id]
        if not prior_ids:
            return
        # 合并所有先前任务的事件，按时间排序后截取最近 N 条
        historical: list[StoredEvent] = []
        for prior_id in prior_ids:
            historical.extend(await self.dao.event_store().get_events(prior_id))
        historical.sort(key=lambda e: e.timestamp)
        for event in historical[-self._HYDRATE_MAX_EVENTS :]:
            if event.type not in self._HYDRATABLE_TYPES:
                continue
            if event.type == EventType.ENVIRONMENT_INPUT and event.data.get("type") == "screenshot":
                continue
            agent.event_stream.send_event(
                BaseEvent(
                    id=event.id,
                    type=EventType(event.type),
                    timestamp=event.timestamp,
                    data=event.data,
                )
            )

    async def replay(self, task_id: str, after_seq: int = 0) -> list[StoredEvent]:
        return await self.dao.event_store().get_events(task_id, after_seq)

    async def get_trace(self, task_id: str) -> Trace | None:
        """把某任务的持久化事件聚合成结构化 Trace（§14）。"""
        task = await self.dao.task_repository().get(task_id)
        if task is None:
            return None
        events = await self.dao.event_store().get_events(task_id)
        return build_trace(task_id, events, model_id=task.model_id)

    def _build_tool_manager(self) -> ToolManager:
        """组装本次 Agent 可用的工具。

        知识库**有内容时**才注册 ``knowledge_search``：空库注册了只会让模型白跑一轮
        工具调用、拿到"未找到相关内容"，既慢又污染对话。

        内置工具（含一个 ``requires_approval=True`` 的写文件工具）默认不注册，
        由 ``enable_builtin_tools`` 打开——它们会改变 Agent 的行为面。
        """
        manager = ToolManager()
        if self.knowledge_base is not None and self.knowledge_base.has_documents:
            manager.add_tool(build_knowledge_search_tool(self.knowledge_base.retriever))
        if self._enable_builtin_tools:
            for tool in build_builtin_tools(self._builtin_workspace):
                manager.add_tool(tool)
        return manager

    def _agent_instructions(self) -> str:
        """有知识库时追加检索指引（不覆盖用户自定义的 instructions）。"""
        if self.knowledge_base is None or not self.knowledge_base.has_documents:
            return self.instructions
        return self.instructions + KNOWLEDGE_HINT

    def _build_agent(self, task: Task) -> Agent:
        model = resolve_model(task.model_id)
        client = self._client_factory(model)
        if is_image_goal(task.goal):
            # 图像链路：真实 ImageProvider + 截图不进文本模型历史（max_images_count=0）
            return Agent(
                instructions=IMAGE_AGENT_INSTRUCTIONS,
                model=model,
                client=client,
                tool_manager=ToolManager(),
                operator=ImageOperator(provider=self._image_provider_factory()),
                event_stream=EventStreamProcessor(),
                max_images_count=0,
            )
        agent = Agent(
            instructions=self._agent_instructions(),
            model=model,
            client=client,
            tool_manager=self._build_tool_manager(),
            operator=self._operator_factory(),
            event_stream=EventStreamProcessor(),
        )
        self._attach_approval_gate(agent, task)
        return agent

    def _attach_approval_gate(self, agent: Agent, task: Task) -> None:
        """给 Agent 的高危工具挂审批门（需在 Agent 构造之后）。

        为什么在这里而不是构造函数里：审批门必须拿到**这个 Agent 自己的**
        ``event_stream`` 与 ``controller``（要写事件、要切 APPROVAL_PENDING、
        要把中止信号传给等待逻辑），而它们由 Agent 内部创建。
        直接改 ``tool_processor.approval_gate`` 是唯一不需要把内部依赖再往上传的做法。
        """
        if self._approval_service is None:
            return
        agent.tool_processor.approval_gate = ApprovalGate(
            approvals=self._approval_service,
            event_stream=agent.event_stream,
            controller=agent.controller,
            task_id=task.id,
            timeout_seconds=self._approval_timeout,
        )
