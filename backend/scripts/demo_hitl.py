"""Demo 3b：高危操作审批（HITL）。"""

from __future__ import annotations

import asyncio
from typing import Any

from app.auth.approvals import ApprovalService, InMemoryApprovalStore
from app.runtime.event.bus import EventStreamProcessor
from app.runtime.tool.base import Tool, ToolCall
from app.runtime.tool.processor import ToolProcessor
from app.runtime.tool.registry import ToolManager


async def main() -> None:
    print("=== Demo 3b：高危操作审批（HITL）===")
    service = ApprovalService(InMemoryApprovalStore())

    async def delete_files(**kwargs: Any) -> Any:
        return "已删除"

    processor = ToolProcessor(
        ToolManager(
            [
                Tool(
                    name="delete_files",
                    description="删除文件",
                    parameters={},
                    function=delete_files,
                    requires_approval=True,
                )
            ]
        ),
        EventStreamProcessor(),
        approval_gate=lambda name: service.is_approved(name),
    )

    print("[Agent] 尝试调用高危工具 delete_files …")
    result = (await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})]))[0]
    print(f"[ToolProcessor] 结果: {result.error}（未批准，已阻止）\n")

    req = await service.request("delete_files")
    print(f"[审批] 创建审批请求 {req.id}（pending）")
    await service.approve(req.id)
    print("[审批] 人工批准\n")

    result = (await processor.process_tool_calls([ToolCall(name="delete_files", arguments={})]))[0]
    print(f"[ToolProcessor] 结果: {result.result}（已批准，放行执行）")
    print("\n=== Demo 3b 完成：高危工具触发审批 → 批准后执行 ===")


if __name__ == "__main__":
    asyncio.run(main())
