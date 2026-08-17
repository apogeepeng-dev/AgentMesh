"""执行环境抽象（Operator / Environment）。

融合 UI-TARS 两代架构：旧版 `Operator`（observe/execute）+ 新版 `Environment`
（生命周期 hook）。本文件先落 `Operator` 契约；`Environment` 生命周期并入 P2.8 组装。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal

from pydantic import BaseModel, Field


class Observation(BaseModel):
    """一次观察结果（对应 tarko `EnvironmentInputEvent` 的元数据）。"""

    type: Literal["screenshot", "dom", "text", "image", "file", "codebase"] = "text"
    content: Any = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Action(BaseModel):
    """一次动作（对应 UI-TARS 的 action 结构）。"""

    type: str  # click / type / scroll / browse / generate_image / finished / ...
    inputs: dict[str, Any] = Field(default_factory=dict)
    thought: str = ""
    reflection: str | None = None


class ActionResult(BaseModel):
    """动作执行结果。"""

    success: bool
    output: Any = None
    error: str | None = None


class ActionSpace(BaseModel):
    """Operator 声明的能力（对应旧版 `Operator.MANUAL.ACTION_SPACES`）。"""

    actions: list[str] = Field(default_factory=list)


class Operator(ABC):
    """执行环境抽象：观察 → 执行。

    这是 Runtime 与具体环境（浏览器/电脑/文件/图像）之间的边界，
    保证 Runtime 内核与执行环境解耦。
    """

    name: str = "base"
    action_space: ActionSpace = ActionSpace()

    @abstractmethod
    async def observe(self) -> Observation:
        """观察当前环境，返回 Observation。"""

    @abstractmethod
    async def execute(self, action: Action) -> ActionResult:
        """在环境中执行动作，返回结果。"""

    async def close(self) -> None:
        """释放资源（默认无操作，子类可覆盖）。"""
        return None
