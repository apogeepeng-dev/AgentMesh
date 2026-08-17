"""ExecutionController 单测：状态机流转 + abort + 防并发。"""

from __future__ import annotations

import pytest

from app.runtime.core.execution_controller import AgentStatus, ExecutionController


def test_initial_status_idle() -> None:
    controller = ExecutionController()
    assert controller.status is AgentStatus.IDLE
    assert not controller.is_running
    assert not controller.is_aborted


def test_start_finish_flow() -> None:
    controller = ExecutionController()
    controller.start()
    assert controller.status is AgentStatus.EXECUTING
    assert controller.is_running
    controller.finish()
    assert controller.status is AgentStatus.FINISHED
    assert not controller.is_running


def test_abort_flow() -> None:
    controller = ExecutionController()
    controller.start()
    controller.abort()
    assert controller.status is AgentStatus.ABORTED
    assert controller.is_aborted


def test_fail_flow() -> None:
    controller = ExecutionController()
    controller.start()
    controller.fail("boom")
    assert controller.status is AgentStatus.ERROR
    assert controller.error == "boom"


def test_restart_after_terminal_state() -> None:
    controller = ExecutionController()
    controller.start()
    controller.finish()
    controller.start()  # 终端态允许重新开始
    assert controller.status is AgentStatus.EXECUTING
    assert controller.error is None


def test_concurrent_start_raises() -> None:
    controller = ExecutionController()
    controller.start()
    with pytest.raises(RuntimeError):
        controller.start()


def test_pause_resume() -> None:
    controller = ExecutionController()
    controller.start()
    controller.pause()
    assert controller.status is AgentStatus.PAUSED
    controller.resume()
    assert controller.status is AgentStatus.EXECUTING


def test_approval_approve() -> None:
    controller = ExecutionController()
    controller.start()
    controller.request_approval()
    assert controller.status is AgentStatus.APPROVAL_PENDING
    controller.approve()
    assert controller.status is AgentStatus.EXECUTING


def test_approval_reject() -> None:
    controller = ExecutionController()
    controller.start()
    controller.request_approval()
    controller.reject()
    assert controller.status is AgentStatus.ABORTED
