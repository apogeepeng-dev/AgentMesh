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

from app.agents import prompts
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
from app.runtime.memory.long_term import MemoryService
from app.runtime.memory.token_budget import TokenBudget
from app.runtime.model.base import AgentModel
from app.runtime.model.client import ModelClient
from app.runtime.model.content import image_bytes_to_data_url
from app.runtime.model.resolver import create_client, resolve_model
from app.runtime.operator.base import Operator
from app.runtime.skill.loader import SkillCatalog
from app.runtime.skill.manager import SkillManager
from app.runtime.subagent.service import DelegationService, build_delegation_hint
from app.runtime.tool.base import Tool
from app.runtime.tool.mcp_manager import MCPManager
from app.runtime.tool.registry import ToolManager
from app.services.runner import SingleAgentRunner, TaskRunner, WorkflowRunner
from app.tools.builtin import build_builtin_tools
from app.workflows.agents import PLANNABLE_STEPS
from app.workflows.graph import build_orchestrator
from app.workflows.runtime import AgentRuntime

# 提示词统一放在 app/agents/prompts.py：
# 单 Agent 产品路径与多智能体编排共用同一份，避免两处定义漂移
DEFAULT_INSTRUCTIONS = prompts.DEFAULT_INSTRUCTIONS
IMAGE_AGENT_INSTRUCTIONS = prompts.IMAGE_AGENT_INSTRUCTIONS

#: 命中这些词时认为目标是"检索类"，值得走"规划 + 检索"的编排（仅在有知识库时生效）。
#: **刻意不含**光秃秃的"查"/"搜"：像"查一下当前时间"这类目标会被误判成检索任务，
#: 从而进入只有 knowledge_search 的 research 节点、拿不到 current_time。
#: 判据是"这句话是否在问**文档里的**内容"，所以只收比较具体的领域词。
_RESEARCH_HINTS = (
    "检索",
    "知识库",
    "资料",
    "政策",
    "规定",
    "制度",
    "文档",
    "报销",
    "流程",
    "标准",
    "research",
)


def _looks_like_research(goal: str) -> bool:
    lowered = (goal or "").lower()
    return any(hint in lowered for hint in _RESEARCH_HINTS)


#: 复杂任务判定：一句话里出现 3 类以上交付物（设计/实现/测试/评审/调研），
#: 就要求主 Agent 先 delegation，而不是直接给一份“全能但不深入”的答案。
_DELEGATION_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("design", ("设计", "架构", "方案", "系统设计", "技术选型")),
    ("implementation", ("代码", "实现", "编码", "补丁", "接口")),
    ("testing", ("测试", "用例", "验证", "压测")),
    ("review", ("评审", "审查", "风险", "安全", "性能分析")),
    ("research", ("调研", "检索", "资料", "对比", "竞品")),
)


def needs_delegation(goal: str) -> bool:
    """判断一句话任务是否具备“多个独立交付物”的复杂度。"""
    text = (goal or "").lower()
    groups = sum(
        1 for _, words in _DELEGATION_GROUPS if any(word in text for word in words)
    )
    if groups >= 3:
        return True
    # 长目标 + 两类交付物也倾向 delegation（避免一整段长需求被一次性草率回答）
    return len(goal or "") >= 120 and groups >= 2

#: 接入知识库后追加的检索指引。
#: 用"追加"而不是替换默认 instructions，是为了不覆盖调用方传入的自定义提示词；
#: 只加"先检索再回答 + 标注来源"，不强制 JSON 输出（避免与工具调用互相干扰）。
KNOWLEDGE_HINT = (
    "\n\n你可以调用 `knowledge_search` 工具检索企业知识库。"
    "遇到事实、数据、政策、流程类问题时，应先检索再作答；"
    "答案中请标注引用的文档与章节（工具会返回带来源的片段）。"
)

# 图像意图关键词（启发式；命中即走图像生成链路）
_IMAGE_KEYWORDS = (
    "画", "图片", "图像", "插图", "海报", "logo", "壁纸",
    "image", "draw", "picture", "photo", "paint", "poster", "generate",
)
# 中文“生成”单独出现不算图像：生成代码/生成方案/生成报告是常见误判。
# 它必须搭配图像名词才算图像意图。
_GENERATE_IMAGE_HINTS = ("生成",)
_IMAGE_NOUNS = (
    "图", "图片", "图像", "插画", "海报", "logo", "壁纸",
    "image", "picture", "photo", "poster",
)

ARTIFACTS_DIR = Path(__file__).resolve().parents[2] / "artifacts"  # backend/artifacts


def is_image_goal(goal: str) -> bool:
    """启发式判断目标是否与图像生成相关。

    ``生成`` 是中文里的高频泛动词（生成代码/生成方案/生成报告），
    不能单独作为图像意图；必须和“图/图片/海报…”一起出现。
    """
    lowered = goal.lower()
    if any(kw in lowered for kw in _IMAGE_KEYWORDS):
        return True
    return any(hint in lowered for hint in _GENERATE_IMAGE_HINTS) and any(
        noun in lowered for noun in _IMAGE_NOUNS
    )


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
    """一次任务的会话包装器：构建 runner → 后台 run → 事件落库 + 推流。

    只依赖 :class:`~app.services.runner.TaskRunner` 的四个能力
    （event_stream / controller / run / abort），因此单 Agent 与多智能体
    两条链路共用同一套落库、推流、状态映射与停止逻辑。
    """

    def __init__(
        self,
        task: Task,
        runner: TaskRunner,
        task_repo: TaskRepository,
        event_store: EventStore,
    ) -> None:
        self.task = task
        self.runner = runner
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
        was_running = self.runner.controller.is_running
        if was_running:
            self.runner.event_stream.create_event(
                EventType.SYSTEM,
                {"event": "stop_requested", "reason": "user", "task_id": self.task.id},
            )
        return self.runner.abort()

    async def _run(self) -> None:
        # 同步事件回调 → 异步队列（订阅回调是同步的，持久化/推流是异步的）
        unsubscribe = self.runner.event_stream.subscribe(self._enqueue)
        drain = asyncio.create_task(self._drain())
        did_fallback = False
        try:
            await self.runner.run(self.task.goal)
        except Exception:
            # runner 内部已把异常记录进 controller 并置 ERROR 后 re-raise；
            # 这里吞掉，只负责把任务状态落库，避免后台任务产生未捕获异常告警。
            pass
        finally:
            try:
                # 兜底：图像意图但没出图（例如模型直接回了文字），仍要出图
                # ——保证"聊天画图"必然有结果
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
        if self.runner.controller.is_aborted:
            return False
        if not is_image_goal(self.task.goal):
            return False
        if self.runner.generated_image() is not None:
            return False
        try:
            image = await self.runner.fallback_generate(self.task.goal)
        except Exception:
            return False
        if image is None:
            return False
        # 截图事件推给前端（TracePanel 直接渲染）
        self.runner.event_stream.create_event(
            EventType.ENVIRONMENT_INPUT,
            {
                "type": "screenshot",
                "content": image_bytes_to_data_url(image, mime=_sniff_mime(image)),
                "metadata": {"fallback": True},
            },
        )
        # 模型若完全没给 final_answer，补一条（前端已把截图内嵌到对话里）
        if not self.runner.event_stream.get_events_by_type(EventType.FINAL_ANSWER):
            self.runner.event_stream.create_event(
                EventType.FINAL_ANSWER, {"content": "图片已生成完成 ✅"}
            )
        return True

    def _resolve_status(self, did_fallback: bool) -> TaskStatus:
        if self.runner.controller.is_aborted:
            return TaskStatus.ABORTED
        if did_fallback:
            return TaskStatus.FINISHED
        return _to_task_status(self.runner.controller.status)

    def _save_generated_image(self) -> None:
        """图像任务：把生成的图片落盘到 artifacts/（供用户取用）。"""
        image = self.runner.generated_image()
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
        workflow: str = "auto",
        workflow_client_factory: Callable[[str], ModelClient] | None = None,
        mcp_manager: MCPManager | None = None,
        skill_catalog: SkillCatalog | None = None,
        memory_service: MemoryService | None = None,
        context_compaction: bool = False,
        compaction_max_chars: int = 2000,
        dynamic_workflow: str = "off",
        workflow_max_steps: int = 8,
        workflow_max_replans: int = 2,
        context_window_override: int | None = None,
        delegation: bool = False,
        delegation_max_subagents: int = 4,
        delegation_max_parallel: int = 3,
        subagent_max_iterations: int = 8,
        subagent_model: str | None = None,
        delegation_force_complex: bool = True,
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
        #: 多智能体选路：off（只走单 agent）| auto（按任务特征）| force（总是走图）
        self._workflow_mode = workflow
        #: 按 agent 类型构造 client（缺省所有节点用同一模型）
        self._workflow_client_factory = workflow_client_factory
        #: MCP 连接管理器（None = 未启用）。工具发现是异步的，在 run_task 前完成；
        #: 构建 runner 时只读取同步快照，避免把整条同步构建路径改成 async。
        self._mcp_manager = mcp_manager
        #: Skill 目录（None = 未启用）。每个 Agent 从目录里按需装载完整指令。
        self._skill_catalog = skill_catalog
        #: 长期记忆（None = 未启用）。任务开始召回、任务中通过工具读写。
        self._memory_service = memory_service
        #: 上下文超预算时是否先做 LLM 摘要压缩（失败回退确定性裁剪）
        self._context_compaction = context_compaction
        self._compaction_max_chars = compaction_max_chars
        #: 动态编排：off / adaptive / always
        self._dynamic_workflow = dynamic_workflow
        self._workflow_max_steps = workflow_max_steps
        self._workflow_max_replans = workflow_max_replans
        #: 仅用于验证/测试：覆盖模型声明的上下文窗口
        self._context_window_override = context_window_override
        #: 主 Agent 是否获得 delegate_task / delegate_parallel 能力
        self._delegation = delegation
        self._delegation_max_subagents = delegation_max_subagents
        self._delegation_max_parallel = delegation_max_parallel
        self._subagent_max_iterations = subagent_max_iterations
        self._subagent_model = subagent_model
        self._delegation_force_complex = delegation_force_complex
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
        # MCP 是异步连接：在构建 runner 之前完成发现，构建路径就能保持同步。
        # 单个 server 连接失败只记录状态，不阻塞任务（工具少几个，任务照跑）。
        if self._mcp_manager is not None:
            await self._mcp_manager.ensure_started()
        memory_prompt = ""
        if self._memory_service is not None:
            # 记忆是增强项：召回失败不应让任务失败（比如记忆库文件损坏）
            try:
                memories = await self._memory_service.recall(
                    task.goal,
                    scope="session" if task.session_id else "global",
                    scope_id=task.session_id or "global",
                    limit=5,
                )
                memory_prompt = self._memory_service.format_for_prompt(memories)
            except Exception:
                memory_prompt = ""
        runner = self._build_runner(task, memory_prompt=memory_prompt)
        # 多轮记忆：把同 session 先前任务的持久化事件回灌进本次事件流，
        # MessageHistory 重建消息列表时自然带上历史轮次
        await self._hydrate_session_history(runner.event_stream, task)
        session = AgentSession(
            task, runner, self.dao.task_repository(), self.dao.event_store()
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

    async def _hydrate_session_history(
        self, event_stream: EventStreamProcessor, task: Task
    ) -> None:
        """把同 session 先前任务的持久化事件回灌进本次事件流（多轮记忆）。

        遵循"事件流是唯一事实源"：不直接改 MessageHistory，只把 durable 事件
        按时间序重放进内存流，历史重建逻辑保持不变。回放在订阅者接入前完成，
        因此不会重复推流给前端。

        参数从"agent"改成"事件流"：多智能体链路没有单一 agent，
        但它同样只有一条流，回灌逻辑不变。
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
            event_stream.send_event(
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

    def _build_tool_manager(self, task: Task | None = None) -> ToolManager:
        """组装本次 Agent 可用的工具。

        知识库**有内容时**才注册 ``knowledge_search``：空库注册了只会让模型白跑一轮
        工具调用、拿到"未找到相关内容"，既慢又污染对话。

        内置工具（含一个 ``requires_approval=True`` 的写文件工具）默认不注册，
        由 ``enable_builtin_tools`` 打开——它们会改变 Agent 的行为面。

        MCP 工具由 ``_tool_map`` 统一合并；这里只做注册，不再重复判断来源。
        """
        manager = ToolManager()
        for tool in self._tool_map(task).values():
            manager.add_tool(tool)
        return manager

    def _agent_instructions(self) -> str:
        """有知识库时追加检索指引（不覆盖用户自定义的 instructions）。"""
        if self.knowledge_base is None or not self.knowledge_base.has_documents:
            return self.instructions
        return self.instructions + KNOWLEDGE_HINT

    def _build_runner(self, task: Task, *, memory_prompt: str = "") -> TaskRunner:
        """按配置与任务特征选择单 Agent 或多智能体编排。"""
        if self._should_use_workflow(task):
            return self._build_workflow_runner(task, memory_prompt=memory_prompt)
        return SingleAgentRunner(self._build_agent(task, memory_prompt=memory_prompt))

    def _should_use_workflow(self, task: Task) -> bool:
        """选路规则（``AGENTMESH_WORKFLOW=off|auto|force``）。

        ``auto`` 的两条判据，都能说清为什么：

        1. **图像任务**：workflow 多一层 critic 自检（纯文本模型下用像素评审，
           零额外 LLM 调用），比"单 agent 生完就结束"质量更高；
           且 workflow 也保留了"必然出图"的兜底，不会退化可用性。
        2. **知识库有内容 + 目标像检索类问题**：这时才值得为"规划 + 检索"多付一次
           planner 调用；否则（普通问答/闲聊）走单 agent，少一次 LLM 往返。

        注意：没有知识库、也不是图像任务时**不**走图——否则只是多一层开销。
        """
        if self._workflow_mode == "off":
            return False
        if self._workflow_mode == "force":
            return True
        if is_image_goal(task.goal):
            return True
        return self._has_knowledge() and _looks_like_research(task.goal)

    def _has_knowledge(self) -> bool:
        return self.knowledge_base is not None and self.knowledge_base.has_documents

    def capabilities(self) -> set[str]:
        """当前服务具备哪些可选能力（评测据此跳过不可用的用例）。

        为什么要显式暴露：没有知识库时把检索类用例判为"失败"，
        会让人误读成"模型不行"，而真相是"没配这个能力"。
        """
        caps: set[str] = set()
        if self._has_knowledge():
            caps.add("knowledge")
        if self._image_provider_factory is not None:
            caps.add("image")
        if self._enable_builtin_tools:
            caps.add("tool")
        if self._mcp_manager is not None and self._mcp_manager.enabled:
            caps.add("mcp")
        if self._skill_catalog:
            caps.add("skills")
        if self._memory_service is not None:
            caps.add("memory")
        if self._context_compaction:
            caps.add("context_compaction")
        if self._dynamic_workflow in {"adaptive", "always"}:
            caps.add("dynamic_workflow")
        if self._delegation:
            caps.add("delegation")
        return caps

    def _tool_map(self, task: Task | None = None) -> dict[str, Tool]:
        """本次任务可用的工具（名字 → Tool）。单 agent 与编排共用同一份。"""
        tools: dict[str, Tool] = {}
        # MCP 工具名带 ``mcp__server__tool`` 前缀，不会与内置工具撞名；
        # 先放 MCP，再放本地工具，确保本地同名工具（如果有）优先。
        if self._mcp_manager is not None:
            tools.update(self._mcp_manager.tools_snapshot())
        if self._has_knowledge():
            tools["knowledge_search"] = build_knowledge_search_tool(
                self.knowledge_base.retriever  # type: ignore[union-attr]
            )
        if self._enable_builtin_tools:
            for tool in build_builtin_tools(self._builtin_workspace):
                tools[tool.name] = tool
        if self._memory_service is not None and task is not None:
            for tool in self._memory_service.build_tools(
                scope="session" if task.session_id else "global",
                scope_id=task.session_id or "global",
                source_task_id=task.id,
            ):
                tools[tool.name] = tool
        return tools

    def _build_workflow_runner(
        self, task: Task, *, memory_prompt: str = ""
    ) -> WorkflowRunner:
        model = resolve_model(task.model_id)
        stream = EventStreamProcessor()
        tools = self._tool_map(task)
        # 按 agent 类型构造 client：让调用方可以给 critic 换视觉模型、
        # 或给某些节点单独限流/计量（默认所有节点同一个模型）
        make_client = self._workflow_client_factory or (
            lambda agent_type: self._client_factory(model)
        )

        def make_skills() -> SkillManager | None:
            if not self._skill_catalog:
                return None
            return SkillManager(self._skill_catalog, tool_provider=tools.get)

        def make_delegation(
            agent_type: str,
            node_stream: EventStreamProcessor,
            _manager: ToolManager,
        ) -> DelegationService | None:
            # planner/critic 是编排控制节点，不需要再 delegation；
            # research/direct 是真正执行任务的节点，给它们按需派发能力。
            if not self._delegation or agent_type not in {"research", "direct"}:
                return None
            return DelegationService(
                parent_event_stream=node_stream,
                parent_task_id=task.id,
                tool_provider=tools.get,
                tool_names=tuple(tools),
                client_factory=self._client_factory,
                default_model_id=self._subagent_model or task.model_id,
                max_subagents=self._delegation_max_subagents,
                max_parallel=self._delegation_max_parallel,
                default_max_iterations=self._subagent_max_iterations,
                approval_attacher=lambda agent: self._attach_approval_gate(agent, task),
                enable_summary_compaction=self._context_compaction,
                compaction_max_chars=self._compaction_max_chars,
                context_window_override=self._context_window_override,
            )

        runtime = AgentRuntime(
            client_factory=make_client,
            event_stream=stream,
            tool_provider=tools.get,
            operator_factory=self._operator_factory,
            image_provider_factory=self._image_provider_factory,
            model_id=task.model_id,
            on_agent_created=lambda agent: self._attach_approval_gate(agent, task),
            skill_manager_factory=make_skills,
            extra_context=memory_prompt,
            context_compaction=self._context_compaction,
            compaction_max_chars=self._compaction_max_chars,
            context_window_override=self._context_window_override,
            delegation_factory=make_delegation,
        )
        available = {
            step
            for step in PLANNABLE_STEPS
            if runtime.can_run(step) and (step != "vision")  # 没有图片输入就不规划"看图"
        }

        # 意图明确时直接给定计划、跳过 planner：省一次 LLM 往返。
        # 只对"关键词就能唯一确定"的情况这么做；多意图（如"查资料并画图"）交给 planner。
        preset = self._preset_plan(task, available)
        graph = build_orchestrator(
            runtime,
            available_steps=available,
            preset_plan=preset,
            dynamic=self._dynamic_workflow,
            max_steps=self._workflow_max_steps,
            max_replans=self._workflow_max_replans,
        )

        async def _fallback_image(prompt: str) -> bytes | None:
            provider = self._image_provider_factory()
            try:
                return await provider.generate(prompt)
            except Exception:
                return None
            finally:
                close = getattr(provider, "close", None)
                if close is not None:
                    await close()

        return WorkflowRunner(
            graph=graph,
            runtime=runtime,
            task_id=task.id,
            fallback_image=_fallback_image,
            initial_state={"plan_steps": preset} if preset is not None else None,
        )

    @staticmethod
    def _preset_plan(task: Task, available: set[str]) -> list[str] | None:
        """能靠关键词唯一确定计划时返回它（跳过 planner）；否则 ``None``。

        - 纯图像意图（不含检索词）→ ``["image"]``
        - 纯检索意图（不含图像词）→ ``["research"]``
        - 两者都有（如"查资料并画图"）→ ``None``，交给 planner 决定顺序
        """
        wants_image = is_image_goal(task.goal)
        wants_research = _looks_like_research(task.goal)
        if wants_image and not wants_research and "image" in available:
            return ["image"]
        if wants_research and not wants_image and "research" in available:
            return ["research"]
        return None

    def _token_budget(self) -> TokenBudget | None:
        """验证/测试用的窗口覆盖；None 表示按模型声明值。"""
        if self._context_window_override is None:
            return None
        return TokenBudget(context_window=int(self._context_window_override))

    def _make_skills(self, task: Task | None = None) -> SkillManager | None:
        """每个 Agent 一个 SkillManager（装载状态不跨节点共享）。"""
        if not self._skill_catalog:
            return None
        return SkillManager(
            self._skill_catalog, tool_provider=self._tool_map(task).get
        )

    def _make_delegation(
        self, task: Task, stream: EventStreamProcessor
    ) -> DelegationService | None:
        """本次任务是否给主 Agent 挂 delegation 工具。"""
        if not self._delegation:
            return None
        tool_map = self._tool_map(task)
        return DelegationService(
            parent_event_stream=stream,
            parent_task_id=task.id,
            tool_provider=tool_map.get,
            tool_names=tuple(tool_map),
            client_factory=self._client_factory,
            default_model_id=self._subagent_model or task.model_id,
            max_subagents=self._delegation_max_subagents,
            max_parallel=self._delegation_max_parallel,
            default_max_iterations=self._subagent_max_iterations,
            approval_attacher=lambda agent: self._attach_approval_gate(agent, task),
            enable_summary_compaction=self._context_compaction,
            compaction_max_chars=self._compaction_max_chars,
            context_window_override=self._context_window_override,
            require_delegation=(
                self._delegation_force_complex and needs_delegation(task.goal)
            ),
        )

    def _build_agent(self, task: Task, *, memory_prompt: str = "") -> Agent:
        model = resolve_model(task.model_id)
        client = self._client_factory(model)
        skills = self._make_skills(task)
        token_budget = self._token_budget()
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
                skills=skills,
                enable_summary_compaction=self._context_compaction,
                compaction_max_chars=self._compaction_max_chars,
                token_budget=token_budget,
            )

        stream = EventStreamProcessor()
        tool_manager = self._build_tool_manager(task)
        delegation = self._make_delegation(task, stream)
        instructions = self._agent_instructions() + memory_prompt
        if delegation is not None:
            for tool in delegation.tools():
                tool_manager.add_tool(tool)
            instructions += build_delegation_hint()

        agent = Agent(
            instructions=instructions,
            model=model,
            client=client,
            tool_manager=tool_manager,
            operator=self._operator_factory(),
            event_stream=stream,
            skills=skills,
            enable_summary_compaction=self._context_compaction,
            compaction_max_chars=self._compaction_max_chars,
            token_budget=token_budget,
            delegation_guard=(
                delegation.should_force if delegation is not None else None
            ),
        )
        if delegation is not None:
            delegation.attach(agent)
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
