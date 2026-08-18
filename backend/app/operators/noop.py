"""占位执行环境（Phase 10 接入真实浏览器/电脑/文件/图像 Operator）。"""

from __future__ import annotations

from app.runtime.operator.base import Action, ActionResult, Observation, Operator


class NoopOperator(Operator):
    """空操作环境：observe 返回空、execute 恒成功。

    用于 Phase 3/4 的编排链路验证；Phase 10 起各 Agent 换成真实 Operator。
    """

    name = "noop"

    async def observe(self) -> Observation:
        return Observation(type="text", content="")

    async def execute(self, action: Action) -> ActionResult:
        return ActionResult(success=True)
