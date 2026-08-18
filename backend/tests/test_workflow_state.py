"""WorkflowState 契约单测：partial 状态 + 字段可缺省。"""

from __future__ import annotations

from app.workflows.state import WorkflowState


def test_workflow_state_partial() -> None:
    state: WorkflowState = {"goal": "生成图片"}
    assert state["goal"] == "生成图片"
    assert state.get("retry_count", 0) == 0
    assert "final_result" not in state


def test_workflow_state_full() -> None:
    state: WorkflowState = {
        "goal": "生成图片",
        "plan": ["画一只猫"],
        "retry_count": 0,
        "planner_result": "plan",
        "image_result": "img",
        "critic_result": "pass",
        "final_result": "img",
    }
    assert state["retry_count"] == 0
    assert state["critic_result"] == "pass"
