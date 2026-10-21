"""Demo 3b：高危操作审批（HITL）——真实产品链路，无需 API key。

演示的是一条**真的会挂起再恢复**的链路，而不是"记一笔审批然后继续"：

    AgentService → Agent（内置工具含高危 write_workspace_file）
      → 模型决定调用高危工具
      → ApprovalGate：建审批请求 → 发 approval_required 事件 → 状态切 APPROVAL_PENDING
      → Agent 协程**停在原地等待**
      → 人工 approve / deny
      → approve：工具执行、Agent 从原地继续；deny：工具不执行，模型收到错误并改道

模型用脚本化的流式客户端（不消耗额度、可复现），因此只看 HITL 行为本身。

运行：cd backend && python -m scripts.demo_hitl
"""

from __future__ import annotations

import asyncio
import json
import shutil
from typing import Any

from app.auth.approvals import ApprovalService, ApprovalStatus, InMemoryApprovalStore
from app.dao.entities import TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.runtime.model.client import ModelClient
from app.services.agent_service import AgentService
from app.tools.builtin import workspace_path

DEMO_WORKSPACE = workspace_path().parent / "hitl_demo"


class ScriptedWriteClient(ModelClient):
    """第一轮调高危写文件工具，第二轮根据工具结果收尾。"""

    supports_streaming = True

    def __init__(self) -> None:
        self.rounds = 0
        self.tool_feedback = ""

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover
        raise AssertionError("应走流式路径")

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.rounds += 1
        if self.rounds == 1:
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
                                        "name": "write_workspace_file",
                                        "arguments": json.dumps(
                                            {"path": "report.md", "content": "# 季度报告\n已生成。"}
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
                self.tool_feedback = str(message.get("content") or "")
        answer = json.dumps(
            {
                "action_type": "finished",
                "answer": (
                    "报告已写入 report.md"
                    if "已写入" in self.tool_feedback
                    else "已取消写入"
                ),
            }
        )
        yield {"choices": [{"index": 0, "delta": {"content": answer}}]}
        yield {"choices": [{"index": 0, "delta": {"content": ""}, "finish_reason": "stop"}]}


async def _drain(queue: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            return events
        events.append(item)


async def _wait_pending(approvals: ApprovalService, timeout: float = 5.0) -> Any:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        pending = await approvals.list_pending()
        if pending:
            return pending[0]
        await asyncio.sleep(0.01)
    raise AssertionError("等待超时：没有出现待审批请求")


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


def _build(approvals: ApprovalService, client: ScriptedWriteClient) -> tuple[Any, Any]:
    dao = InMemoryDAOFactory()
    service = AgentService(
        dao,
        client_factory=lambda model: client,
        approval_service=approvals,
        enable_builtin_tools=True,
        approval_timeout=30.0,
        builtin_workspace=DEMO_WORKSPACE,
    )
    return service, dao


async def _run_once(decision: str) -> None:
    """跑一轮：发起任务 → 等审批 → 按 decision 决策 → 观察结果。"""
    print(f"\n{'=' * 60}\n场景：人工 {decision}\n{'=' * 60}")
    approvals = ApprovalService(InMemoryApprovalStore())
    client = ScriptedWriteClient()
    service, dao = _build(approvals, client)

    target = DEMO_WORKSPACE / "report.md"
    target.unlink(missing_ok=True)

    task = await service.create_task("把季度报告写入 report.md")
    await service.run_task(task.id)
    print(f"[任务] {task.id} 已启动（PENDING → RUNNING）")

    pending = await _wait_pending(approvals)
    stored = await dao.task_repository().get(task.id)
    print(f"[挂起] 待审批 {pending.id[:8]}：{pending.tool_name}")
    print(f"       参数: {pending.arguments.get('summary', '')[:100]}")
    status_now = stored.status if stored else "?"
    print(f"       此刻任务状态: {status_now}（不是 finished —— Agent 真的停住了）")

    if decision == "approve":
        await approvals.approve(pending.id, decided_by="demo-alice")
    else:
        await approvals.deny(pending.id, decided_by="demo-bob", note="演示拒绝")

    final_status = await _wait_status(dao, task.id, TaskStatus.FINISHED)
    events = await _drain(service.get_queue(task.id))

    print(f"[恢复] 决策后任务状态: {final_status}")
    print(f"[副作用] report.md 存在: {target.exists()}")
    if target.exists():
        print(f"         内容: {target.read_text(encoding='utf-8')!r}")

    print("[审计] SYSTEM 事件：")
    for event in events:
        data = event.get("data") or {}
        if event["type"] == "system" and data.get("event"):
            print(f"         - {data['event']}: {json.dumps(data, ensure_ascii=False)[:160]}")

    print(f"[反馈] 模型收到的工具结果: {client.tool_feedback[:120] or '（无）'}")
    final = next((e for e in events if e["type"] == "final_answer"), None)
    if final:
        print(f"[回答] {final['data'].get('content')}")

    wanted = ApprovalStatus.APPROVED if decision == "approve" else ApprovalStatus.DENIED
    decided = await approvals.list_all(wanted)
    if decided:
        record = decided[0]
        latency = (
            round((record.decided_at - record.created_at) * 1000, 1)
            if record.decided_at
            else None
        )
        print(
            f"[记录] status={record.status} decided_by={record.decided_by} "
            f"note={record.note} latency_ms={latency}"
        )


async def main() -> None:
    print("=== Demo 3b：高危操作审批（HITL）——真实挂起与恢复 ===")
    if DEMO_WORKSPACE.exists():
        shutil.rmtree(DEMO_WORKSPACE, ignore_errors=True)
    DEMO_WORKSPACE.mkdir(parents=True, exist_ok=True)
    print(f"[工作区] {DEMO_WORKSPACE}")

    await _run_once("approve")
    await _run_once("deny")

    print("\n=== 结论 ===")
    print("· approve：工具真的执行了，Agent 从挂起点继续并收尾")
    print("· deny   ：工具没执行（无副作用），模型收到「未获批准」并改道，任务不算失败")
    print("· 两个场景都留下了可回放的 approval_required / approval_decided 审计事件")


if __name__ == "__main__":
    asyncio.run(main())
