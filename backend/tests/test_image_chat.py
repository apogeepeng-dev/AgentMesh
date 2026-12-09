"""图像聊天链路单测：意图识别 + 图像 Agent 组装 + 完整会话（截图不进模型历史）。"""

from __future__ import annotations

import base64
import json
import os
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.dao.entities import Task, TaskStatus
from app.dao.factory import InMemoryDAOFactory
from app.operators.image_provider import ImageProvider
from app.runtime.model.client import ModelClient
from app.services import agent_service as svc

_TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


class FakeImageProvider(ImageProvider):
    async def generate(self, prompt: str) -> bytes:
        return _TINY_PNG


class RecordingClient(ModelClient):
    """脚本化模型客户端：记录每次请求的消息体，按序返回预设响应。"""

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = responses
        self.requests: list[dict[str, Any]] = []

    @staticmethod
    def _resp(content: str) -> dict[str, Any]:
        return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        self.requests.append(request)
        return self._responses.pop(0)


def _has_image_url(messages: list[dict[str, Any]]) -> bool:
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str) and "image_url" in content:
            return True
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and "image_url" in part:
                    return True
    return False


def test_image_goal_detection() -> None:
    assert svc.is_image_goal("画一只赛博朋克猫")
    assert svc.is_image_goal("生成一张海报")
    assert svc.is_image_goal("draw a cat")
    assert svc.is_image_goal("生成一张图片")
    assert not svc.is_image_goal("帮我查一下明天的天气")
    assert not svc.is_image_goal("介绍一下 AgentMesh")
    # “生成”是泛动词，不能把代码/方案误判成图像任务
    assert not svc.is_image_goal("生成一段 Python 代码")
    assert not svc.is_image_goal("生成一个高并发订单系统方案")


def test_build_agent_image_goal_uses_image_operator() -> None:
    service = svc.AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda m: RecordingClient([]),
        image_provider_factory=FakeImageProvider,
    )
    task = Task(goal="画一只猫", model_id="deepseek-chat")
    agent = service._build_agent(task)
    assert agent.max_images_count == 0
    assert agent.operator.name == "image"
    assert agent.operator._provider is not None  # 真实 ImageProvider 已注入


def test_build_agent_normal_goal_uses_noop() -> None:
    service = svc.AgentService(InMemoryDAOFactory(), client_factory=lambda m: RecordingClient([]))
    agent = service._build_agent(Task(goal="查询天气", model_id="deepseek-chat"))
    assert agent.operator.name == "noop"
    assert agent.max_images_count == 5


async def test_image_chat_full_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """完整会话：generate_image → 生成 → finished；截图事件进流但绝不进模型历史。"""
    artifact_dir = Path(__file__).resolve().parents[1] / f".test_artifacts_{uuid.uuid4().hex}"
    monkeypatch.setattr(svc, "ARTIFACTS_DIR", artifact_dir)

    client = RecordingClient(
        [
            RecordingClient._resp(
                json.dumps({"action_type": "generate_image", "inputs": {"prompt": "a cat"}})
            ),
            RecordingClient._resp(
                json.dumps(
                    {
                        "action_type": "finished",
                        "answer": "已生成图片，可在 backend/artifacts/ 目录查看",
                    }
                )
            ),
        ]
    )

    service = svc.AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda model: client,
        image_provider_factory=FakeImageProvider,
        # 本文件测的是**单 Agent 图像链路**（含"必然出图"兜底）。
        # 多智能体图像链路（critic/refine）见 tests/test_workflow_graph.py。
        # 这里用 workflow="off" 锁定链路，避免两种路径的行为差异污染断言。
        workflow="off",
    )
    task = await service.create_task("画一只猫")
    await service.run_task(task.id)

    # 收集 SSE 队列事件直到 DONE
    queue = service.get_queue(task.id)
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            break
        events.append(item)

    # 断言
    types = [e["type"] for e in events]
    assert "environment_input" in types  # 截图事件推给前端
    assert "final_answer" in types
    screenshots = [
        e
        for e in events
        if e["type"] == "environment_input" and e["data"].get("type") == "screenshot"
    ]
    assert len(screenshots) == 1  # 生成后有一张截图事件
    assert screenshots[0]["data"]["content"].startswith("data:image/png;base64,")

    # 截图从未进入发给模型的 messages
    assert not _has_image_url(client.requests[-1]["messages"])

    assert (await service.get_task(task.id)).status is TaskStatus.FINISHED

    # 图片已落盘到 artifacts
    saved = list(artifact_dir.glob("task_*.jpg"))
    assert len(saved) == 1
    assert saved[0].read_bytes() == _TINY_PNG

    for f in artifact_dir.glob("*.jpg"):
        os.remove(f)
    try:
        os.rmdir(artifact_dir)
    except OSError:
        pass


async def test_fallback_generates_when_model_answers_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模型不配合（直接回文字，没发 generate_image）时，兜底仍要出图。"""
    artifact_dir = Path(__file__).resolve().parents[1] / f".test_artifacts_{uuid.uuid4().hex}"
    monkeypatch.setattr(svc, "ARTIFACTS_DIR", artifact_dir)

    # 模型输出普通文字（模拟不遵循 JSON 指令的情况）
    client = RecordingClient(
        [
            RecordingClient._resp(
                "如果你想生成图片，可以这样引导 AI 绘画工具…（这是文字回答，不含 JSON）"
            )
        ]
    )
    service = svc.AgentService(
        InMemoryDAOFactory(),
        client_factory=lambda model: client,
        image_provider_factory=FakeImageProvider,
        workflow="off",  # 同上：锁定单 Agent 链路
    )
    task = await service.create_task("画一只毛球生物")
    await service.run_task(task.id)

    queue = service.get_queue(task.id)
    events: list[dict[str, Any]] = []
    while True:
        item = await queue.get()
        if item is None:
            break
        events.append(item)

    # 兜底截图事件已推送
    screenshots = [
        e
        for e in events
        if e["type"] == "environment_input" and e["data"].get("type") == "screenshot"
    ]
    assert len(screenshots) == 1
    assert screenshots[0]["data"].get("metadata", {}).get("fallback") is True
    assert screenshots[0]["data"]["content"].startswith("data:image/png;base64,")

    # 模型文字回答保留为 final_answer（不被覆盖）
    finals = [e for e in events if e["type"] == "final_answer"]
    assert len(finals) == 1
    assert "如果你想生成图片" in finals[0]["data"]["content"]

    assert (await service.get_task(task.id)).status is TaskStatus.FINISHED
    assert len(list(artifact_dir.glob("task_*.jpg"))) == 1

    for f in artifact_dir.glob("*.jpg"):
        os.remove(f)
    try:
        os.rmdir(artifact_dir)
    except OSError:
        pass
