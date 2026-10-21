"""HITL 端到端：高危工具让 Agent **挂起**，审批后**从原地恢复**。

这是"审批流程"真正的验收标准：
- 拒绝时工具**没有执行**（副作用没发生），模型收到错误并改道；
- 批准时工具执行、任务正常收尾；
- 等待期间任务状态是 ``APPROVAL_PENDING``，不是 finished/aborted；
- 事件流里有可回放的审计痕迹（approval_required / approval_decided）；
- 没人审批会超时收敛，用户点"停止"也能把等待打断。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.api.deps import get_agent_service, get_dao_factory
from app.auth.approvals import ApprovalService, ApprovalStatus, InMemoryApprovalStore
from app.auth.deps import get_approval_service
from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.main import app
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService
from app.tools.builtin import build_builtin_tools

WRITE_TOOL = "write_workspace_file"


class WriteThenFinishClient(ModelClient):
    """第一轮调高危写文件工具；第二轮根据工具结果给最终答案。"""

    supports_streaming = True

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.tool_results: list[str] = []

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("应走流式路径")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        if len(self.requests) == 1:
            yield {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call-write",
                                    "function": {
                                        "name": WRITE_TOOL,
                                        "arguments": json.dumps(
                                            {"path": "note.txt", "content": "hello hitl"}
                                        ),
                                    },
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
            return
        for message in request.get("messages") or []:
            if message.get("role") == "tool":
                self.tool_results.append(str(message.get("content") or ""))
        answer = json.dumps({"action_type": "finished", "answer": "已处理"})
        yield {"choices": [{"index": 0, "delta": {"content": answer}}]}
        yield {"choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "stop"}]}


def _service(
    tmp_path: Path, *, timeout: float = 5.0
) -> tuple[AgentService, ApprovalService, InMemoryDAOFactory, WriteThenFinishClient]:
    dao = InMemoryDAOFactory()
    approvals = ApprovalService(InMemoryApprovalStore())
    client = WriteThenFinishClient()
    service = AgentService(
        dao,
        client_factory=lambda model: client,
        approval_service=approvals,
        enable_builtin_tools=True,
        approval_timeout=timeout,
        # 写文件工具只能落在这个临时目录，避免污染 backend/artifacts
        builtin_workspace=tmp_path,
    )
    return service, approvals, dao, client


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


async def _wait_pending(approvals: ApprovalService, timeout: float = 3.0) -> Any:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        pending = await approvals.list_pending()
        if pending:
            return pending[0]
        await asyncio.sleep(0.01)
    raise AssertionError("等待超时：没有出现待审批请求")


async def _wait_task_status(
    dao: InMemoryDAOFactory, task_id: str, expected: TaskStatus, timeout: float = 3.0
) -> TaskStatus:
    deadline = asyncio.get_running_loop().time() + timeout
    status = TaskStatus.PENDING
    while asyncio.get_running_loop().time() < deadline:
        task = await dao.task_repository().get(task_id)
        if task is not None:
            status = task.status
            if status is expected:
                return status
        await asyncio.sleep(0.01)
    return status


# ---------------- 工具集 ----------------


def test_write_tool_is_marked_high_risk() -> None:
    tools = {tool.name: tool for tool in build_builtin_tools()}
    assert WRITE_TOOL in tools
    assert tools[WRITE_TOOL].requires_approval is True
    # 安全工具不应该要求审批，否则审批会变成噪音
    assert tools["current_time"].requires_approval is False


# ---------------- 批准 ----------------


async def test_approve_executes_tool_and_finishes(tmp_path: Path) -> None:
    service, approvals, dao, _client = _service(tmp_path)
    task = await service.create_task("把 hello 写进 note.txt")
    await service.run_task(task.id)

    pending = await _wait_pending(approvals)
    assert pending.tool_name == WRITE_TOOL
    assert pending.task_id == task.id
    assert "note.txt" in str(pending.arguments)
    # 挂起期间任务不是终态
    stored = await dao.task_repository().get(task.id)
    assert stored is not None
    assert stored.status is TaskStatus.RUNNING

    await approvals.approve(pending.id, decided_by="alice")
    assert await _wait_task_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED

    # 副作用真的发生了
    written = tmp_path / "note.txt"
    assert written.exists()
    assert written.read_text(encoding="utf-8") == "hello hitl"

    decided = await approvals.list_all(ApprovalStatus.APPROVED)
    assert len(decided) == 1
    assert decided[0].decided_by == "alice"


# ---------------- 拒绝 ----------------


async def test_deny_skips_tool_and_model_is_told(tmp_path: Path) -> None:
    service, approvals, dao, client = _service(tmp_path)
    task = await service.create_task("把 hello 写进 note.txt")
    await service.run_task(task.id)

    pending = await _wait_pending(approvals)
    await approvals.deny(pending.id, decided_by="bob", note="不允许写盘")

    assert await _wait_task_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED

    # 副作用没有发生
    assert not (tmp_path / "note.txt").exists()

    # 模型收到了"被拒绝"并继续（任务不是失败）
    assert client.tool_results, "第二轮请求里应带上工具结果"
    assert "未获批准" in client.tool_results[0]
    denied = await approvals.list_all(ApprovalStatus.DENIED)
    assert denied[0].note == "不允许写盘"

    # 拒绝一个工具不等于任务失败
    stored = await dao.task_repository().get(task.id)
    assert stored is not None and stored.status is TaskStatus.FINISHED


# ---------------- 超级路径 ----------------


async def test_timeout_converges_as_denied(tmp_path: Path) -> None:
    service, _approvals, dao, _client = _service(tmp_path, timeout=0.05)
    task = await service.create_task("写文件")
    await service.run_task(task.id)

    assert await _wait_task_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED
    assert not (tmp_path / "note.txt").exists()


async def test_stop_during_pending_approval_does_not_hang(tmp_path: Path) -> None:
    """等待审批时点"停止"必须能收敛，否则任务永久挂住。"""
    service, approvals, dao, _client = _service(tmp_path, timeout=30.0)
    task = await service.create_task("写文件")
    await service.run_task(task.id)

    pending = await _wait_pending(approvals)
    stopped_task, aborted = await service.stop_task(task.id)

    assert aborted is True
    assert await _wait_task_status(dao, task.id, TaskStatus.ABORTED) is TaskStatus.ABORTED
    assert not (tmp_path / "note.txt").exists()

    # 未决审批被标成 expired 而不是永远 pending
    decided = await approvals.list_all(ApprovalStatus.EXPIRED)
    assert len(decided) == 1
    assert decided[0].id == pending.id


# ---------------- 审计 ----------------


async def test_events_record_the_whole_approval_trail(tmp_path: Path) -> None:
    service, approvals, dao, _client = _service(tmp_path)
    task = await service.create_task("写文件")
    await service.run_task(task.id)

    pending = await _wait_pending(approvals)
    await approvals.approve(pending.id, decided_by="alice")
    await _wait_task_status(dao, task.id, TaskStatus.FINISHED)
    await _drain(service.get_queue(task.id))

    events = await service.replay(task.id, after_seq=0)
    system_events = [
        e.data for e in events if e.type == "system" and e.data.get("event")
    ]
    kinds = [e["event"] for e in system_events]

    assert "approval_required" in kinds
    assert "approval_decided" in kinds

    required = next(e for e in system_events if e["event"] == "approval_required")
    assert required["tool_name"] == WRITE_TOOL
    assert required["task_id"] == task.id
    assert "note.txt" in required["arguments"]["summary"]

    decided = next(e for e in system_events if e["event"] == "approval_decided")
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "alice"
    assert isinstance(decided["decision_latency_ms"], (int, float))


async def test_no_gate_configured_still_blocks_high_risk_tool(tmp_path: Path) -> None:
    """没有审批服务时，高危工具仍然被拒绝（安全默认，不会"忘了配就放行"）。"""
    dao = InMemoryDAOFactory()
    client = WriteThenFinishClient()
    service = AgentService(
        dao, client_factory=lambda model: client, enable_builtin_tools=True
    )
    task = await service.create_task("写文件")
    await service.run_task(task.id)

    assert await _wait_task_status(dao, task.id, TaskStatus.FINISHED) is TaskStatus.FINISHED
    assert not (tmp_path / "note.txt").exists()
    assert client.tool_results and "未获批准" in client.tool_results[0]


# ---------------- API ----------------


@pytest.fixture
async def hitl_client():
    dao = InMemoryDAOFactory()
    approvals = ApprovalService(InMemoryApprovalStore())
    service = AgentService(
        dao,
        client_factory=lambda model: WriteThenFinishClient(),
        approval_service=approvals,
        enable_builtin_tools=True,
        approval_timeout=30.0,
    )
    app.dependency_overrides[get_agent_service] = lambda: service
    app.dependency_overrides[get_dao_factory] = lambda: dao
    app.dependency_overrides[get_approval_service] = lambda: approvals
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c, approvals, dao, service
    app.dependency_overrides.clear()


async def test_api_lists_and_approves_pending(hitl_client: Any) -> None:
    client, approvals, dao, service = hitl_client
    resp = await client.post("/api/tasks", json={"goal": "写文件"})
    task_id = resp.json()["id"]
    await client.post(f"/api/tasks/{task_id}/run")

    pending = await _wait_pending(approvals)

    resp = await client.get("/api/approvals")
    assert resp.status_code == 200
    listed = resp.json()
    assert [item["id"] for item in listed] == [pending.id]
    assert listed[0]["tool_name"] == WRITE_TOOL

    resp = await client.post(f"/api/approvals/{pending.id}/approve?decided_by=alice")
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"
    assert resp.json()["decided_by"] == "alice"

    assert await _wait_task_status(dao, task_id, TaskStatus.FINISHED) is TaskStatus.FINISHED


async def test_api_lists_history_with_status_filter(hitl_client: Any) -> None:
    client, approvals, _dao, _service = hitl_client
    resp = await client.post("/api/tasks", json={"goal": "写文件"})
    task_id = resp.json()["id"]
    await client.post(f"/api/tasks/{task_id}/run")
    pending = await _wait_pending(approvals)
    await approvals.deny(pending.id, decided_by="bob")

    resp = await client.get("/api/approvals?status=all")
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    resp = await client.get("/api/approvals?status=denied")
    assert [item["id"] for item in resp.json()] == [pending.id]

    resp = await client.get("/api/approvals?status=bogus")
    assert resp.status_code == 400


async def test_api_approve_unknown_returns_404(hitl_client: Any) -> None:
    client, _approvals, _dao, _service = hitl_client
    resp = await client.post("/api/approvals/nope/approve")
    assert resp.status_code == 404
