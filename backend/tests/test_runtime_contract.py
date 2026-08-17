"""Runtime 契约层冒烟测试：核心契约模型可实例化。"""

from __future__ import annotations

from app.runtime.event.events import BaseEvent, EventType
from app.runtime.model.base import AgentModel, TextContentPart
from app.runtime.operator.base import Action, ActionResult, Observation
from app.runtime.tool.base import Tool


async def _noop(*args: object, **kwargs: object) -> None:
    """测试用的空工具函数。"""
    return None


def test_contract_models_instantiate() -> None:
    tool = Tool(name="echo", description="echo", parameters={"type": "object"}, function=_noop)
    assert tool.name == "echo"
    assert tool.parameters == {"type": "object"}

    model = AgentModel(id="deepseek-chat", provider="deepseek", base_url="https://api.deepseek.com/v1")
    assert model.provider == "deepseek"

    observation = Observation(type="text", content="hi")
    assert observation.content == "hi"

    action = Action(type="finished", thought="done")
    assert action.type == "finished"

    result = ActionResult(success=True)
    assert result.success

    event = BaseEvent(type=EventType.AGENT_RUN_START)
    assert event.type == EventType.AGENT_RUN_START
    assert event.id

    part = TextContentPart(text="hello")
    assert part.type == "text"
    assert part.text == "hello"
