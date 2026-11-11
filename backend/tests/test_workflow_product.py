"""多智能体接入**产品链路**的集成测试（D 迭代验收）。

前面几个文件测的是"内核对不对"（spec、共享流、critic 契约）。
这里测的是"接进产品后还对不对"：
- `AgentService` 会不会选路；
- 一次任务的所有事件是否落在**同一条流、同一套 seq**（断线重连的前提）；
- B 迭代的停止能否**穿透图**；
- 图像任务会不会白付一次 planner 调用（预设计划）。
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService
from app.services.runner import SingleAgentRunner, WorkflowRunner

# ---------------- 测试替身 ----------------


class TypeRecordingClient(ModelClient):
    """按 agent 类型返回脚本，并记录每种类型被调了几次。"""

    def __init__(self, script: dict[str, list[str]], agent_type: str, calls: dict[str, int]):
        self._script = script
        self._agent_type = agent_type
        self._calls = calls

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self._calls[self._agent_type] = self._calls.get(self._agent_type, 0) + 1
        responses = self._script.get(self._agent_type) or ["done"]
        index = min(self._calls[self._agent_type] - 1, len(responses) - 1)
        return {"choices": [{"message": {"content": responses[index]}, "finish_reason": "stop"}]}


class FakeProvider:
    """可解码的 256×256 PNG（像素评审不会判缺陷 → 不触发 refine）。"""

    def __init__(self, size: int = 256) -> None:
        self._size = size

    async def generate(self, prompt: str) -> bytes:
        import io

        from PIL import Image

        image = Image.new("RGB", (self._size, self._size))
        image.putdata(
            [
                (x * 3 % 256, y * 5 % 256, (x + y) % 256)
                for y in range(self._size)
                for x in range(self._size)
            ]
        )
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()


def _image_script() -> dict[str, list[str]]:
    return {
        "planner": [json.dumps({"steps": ["image"], "reason": "要图"})],
        "image": [
            json.dumps({"action_type": "generate_image", "inputs": {"prompt": "cat"}}),
            json.dumps({"action_type": "finished", "answer": "图片已生成"}),
        ],
        "critic": [json.dumps({"passed": True, "score": 0.9, "suggestions": ""})],
    }


def _make_service(
    script: dict[str, list[str]],
    *,
    workflow: str = "auto",
    provider: Any = None,
    knowledge_base: Any = None,
) -> tuple[AgentService, dict[str, int]]:
    calls: dict[str, int] = {}
    service = AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda model: TypeRecordingClient(script, model[0] if False else "", calls),
        image_provider_factory=lambda: (provider or FakeProvider()),
        workflow=workflow,
        knowledge_base=knowledge_base,
    )
    return service, calls


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


async def _wait_status(dao: Any, task_id: str, expected: TaskStatus, timeout: float = 5.0) -> Any:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    status = TaskStatus.PENDING
    while loop.time() < deadline:
        task = await dao.task_repository().get(task_id)
        if task is not None:
            status = task.status
            if status is expected:
                return status
        await asyncio.sleep(0.01)
    return status


# ---------------- 选路 ----------------


def test_auto_routes_image_goal_to_workflow() -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {}),
        image_provider_factory=lambda: FakeProvider(), workflow="auto",
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="画一只猫", model_id="deepseek-chat"))
    assert isinstance(runner, WorkflowRunner)


def test_auto_routes_plain_qa_to_single_agent() -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {}),
        workflow="auto",
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="介绍一下你自己", model_id="deepseek-chat"))
    assert isinstance(runner, SingleAgentRunner)


def test_off_mode_never_uses_workflow() -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {}),
        image_provider_factory=lambda: FakeProvider(), workflow="off",
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="画一只猫", model_id="deepseek-chat"))
    assert isinstance(runner, SingleAgentRunner)


def test_force_mode_always_uses_workflow() -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {}),
        workflow="force",
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="随便聊聊", model_id="deepseek-chat"))
    assert isinstance(runner, WorkflowRunner)


def test_preset_plan_for_pure_image_goal() -> None:
    """纯图像意图能唯一确定计划 → 传预设计划以**跳过 planner**（省一次 LLM 调用）。"""
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {})
    )
    from app.dao.entities import Task

    plan = service._preset_plan(Task(goal="画一只猫"), {"image", "research"})
    assert plan == ["image"]


def test_no_preset_plan_for_ambiguous_goal() -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: TypeRecordingClient({}, "x", {})
    )
    from app.dao.entities import Task

    plan = service._preset_plan(Task(goal="查一下政策并画个流程图"), {"image", "research"})
    assert plan is None  # 两种意图都要 → 交给 planner 决定顺序


# ---------------- 端到端：一条流、一套 seq ----------------


async def test_image_task_runs_workflow_and_persists_one_seq_space() -> None:
    script = _image_script()

    dao = InMemoryDAOFactory()
    service = AgentService(
        dao,
        client_factory=lambda model: TypeRecordingClient(script, "node", {}),
        # 按 agent 类型注入 client：这样 image 节点拿到自己的脚本
        workflow_client_factory=lambda agent_type: TypeRecordingClient(
            script, agent_type, {}
        ),
        image_provider_factory=lambda: FakeProvider(),
        workflow="auto",
    )
    task = await service.create_task("画一只猫")
    await service.run_task(task.id)
    events = await _drain(service.get_queue(task.id))

    assert await _wait_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED

    # 图像真的生成了（截图事件来自 workflow 的 image 节点，不是兜底）
    screenshots = [
        e for e in events
        if e["type"] == "environment_input" and e["data"].get("type") == "screenshot"
    ]
    assert screenshots, "workflow 图像节点应产出截图事件"
    assert not screenshots[0]["data"].get("metadata", {}).get("fallback"), (
        "应该是 image 节点产出的图，而不是运行结束后的兜底生成"
    )

    # 落库事件只有一套单调递增的 seq（断线重连的前提）
    stored = await service.replay(task.id, 0)
    seqs = [e.seq for e in stored]
    assert seqs == sorted(seqs)
    assert len(set(seqs)) == len(seqs), "seq 不允许重复"

    # 评审结论必须进事件流（它驱动 refine、影响成本，事后要能查）
    verdicts = [
        e.data for e in stored
        if e.type == "system" and e.data.get("event") == "critic_verdict"
    ]
    assert verdicts, "评审结论应作为 SYSTEM 事件留痕"
    assert verdicts[0]["evaluator"] == "pixel-heuristic"
    assert verdicts[0]["model"] == "deepseek-chat"


async def test_preset_plan_skips_planner_llm_call() -> None:
    """纯图像任务不应为"要不要生图"再付一次 planner 调用。"""
    calls: dict[str, int] = {}
    script = _image_script()
    agent_types: list[str] = []

    def factory(model: Any) -> ModelClient:
        # 按创建顺序记录类型，用闭包里的 agent_type 无法直接拿到，故用计数推断
        agent_types.append("x")
        return TypeRecordingClient(script, "node", calls)

    dao = InMemoryDAOFactory()
    service = AgentService(
        dao, client_factory=factory, image_provider_factory=lambda: FakeProvider(),
        workflow="auto",
    )
    task = await service.create_task("画一只猫")
    await service.run_task(task.id)
    await _drain(service.get_queue(task.id))
    await _wait_status(dao, task.id, TaskStatus.FINISHED)

    # 预设计划生效时，图的第一个节点就是 image（没有 planner）
    runner = service._sessions[task.id].runner
    assert isinstance(runner, WorkflowRunner)
    first_agent = runner.runtime.agents[0]
    assert "图像生成" in first_agent.instructions


# ---------------- 停止穿透图 ----------------


class SlowClient(ModelClient):
    """每轮都等一会儿，给"停止"留出介入窗口。"""

    def __init__(self, delay: float = 0.02) -> None:
        self._delay = delay
        self.calls = 0

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.calls += 1
        await asyncio.sleep(self._delay)
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"action_type": "finished", "answer": "ok"})
                    },
                    "finish_reason": "stop",
                }
            ]
        }


async def test_stop_aborts_workflow_and_marks_task_aborted() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(
        dao, client_factory=lambda model: SlowClient(), workflow="force",
    )
    task = await service.create_task("随便聊聊")
    await service.run_task(task.id)
    await asyncio.sleep(0.01)

    stopped, aborted = await service.stop_task(task.id)

    assert aborted is True
    assert await _wait_status(dao, task.id, TaskStatus.ABORTED) is TaskStatus.ABORTED


async def test_workflow_abort_does_not_mark_task_error() -> None:
    """用户主动停止是 ABORTED，不是 ERROR——两者在 Trace/告警里语义完全不同。"""
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: SlowClient(), workflow="force")
    task = await service.create_task("随便聊聊")
    await service.run_task(task.id)
    await asyncio.sleep(0.01)
    await service.stop_task(task.id)

    status = await _wait_status(dao, task.id, TaskStatus.ABORTED)
    assert status is TaskStatus.ABORTED
    assert status is not TaskStatus.ERROR


async def test_workflow_emits_stop_requested_audit_event() -> None:
    dao = InMemoryDAOFactory()
    service = AgentService(dao, client_factory=lambda model: SlowClient(), workflow="force")
    task = await service.create_task("随便聊聊")
    await service.run_task(task.id)
    await asyncio.sleep(0.01)
    await service.stop_task(task.id)
    await _wait_status(dao, task.id, TaskStatus.ABORTED)

    stored = await service.replay(task.id, 0)
    assert any(
        e.type == "system" and e.data.get("event") == "stop_requested" for e in stored
    )


def test_invalid_workflow_mode_is_rejected_or_ignored() -> None:
    """非法取值不应静默变成"走图"——这里只断言它不会崩溃。"""
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: SlowClient(), workflow="bogus"
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="随便聊聊", model_id="deepseek-chat"))
    assert isinstance(runner, SingleAgentRunner)


def test_direct_node_has_safe_tools() -> None:
    """回归：`direct` 兜底节点必须有最小安全工具集。

    没有它时，`workflow=force` 下的"现在几点"会被规划成空步骤 → 落到 direct
    → 无工具可用 → 任务失败（基准里表现为 tool 类任务 SR=0）。
    """
    from app.workflows.agents import default_specs

    direct = default_specs()["direct"]
    assert "current_time" in direct.tools
    assert "read_workspace_file" in direct.tools
    # 写文件需要审批，不属于"兜底回答"该干的事
    assert "write_workspace_file" not in direct.tools


def test_direct_agent_receives_tools_via_runtime() -> None:
    service = AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda m: TypeRecordingClient({}, "x", {}),
        enable_builtin_tools=True,
        workflow="force",
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="现在几点", model_id="deepseek-chat"))
    assert isinstance(runner, WorkflowRunner)
    agent = runner.runtime.create_agent("direct")
    assert "current_time" in agent.tool_manager.get_tool_names()


@pytest.mark.parametrize("mode", ["off", "auto", "force"])
def test_all_modes_construct_runner(mode: str) -> None:
    service = AgentService(
        InMemoryDAOFactory(), client_factory=lambda m: SlowClient(),
        image_provider_factory=lambda: FakeProvider(), workflow=mode,
    )
    from app.dao.entities import Task

    runner = service._build_runner(Task(goal="画一只猫", model_id="deepseek-chat"))
    assert isinstance(runner, (SingleAgentRunner, WorkflowRunner))
