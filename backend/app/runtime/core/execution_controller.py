"""Agent 执行状态机（ExecutionController，对应 tarko `AgentStatus` + 执行控制）。

管理单 Agent 一次 run 的生命周期，并提供 abort 信号供主循环轮询。
同一时刻只能有一个 run 处于活动态（EXECUTING / PAUSED / APPROVAL_PENDING）。
"""

from __future__ import annotations

from enum import StrEnum


class AgentStatus(StrEnum):
    IDLE = "idle"
    EXECUTING = "executing"
    PAUSED = "paused"
    APPROVAL_PENDING = "approval_pending"
    FINISHED = "finished"
    ABORTED = "aborted"
    ERROR = "error"


class ExecutionController:
    """Agent 执行状态机。"""

    _ACTIVE = {AgentStatus.EXECUTING, AgentStatus.PAUSED, AgentStatus.APPROVAL_PENDING}

    def __init__(self) -> None:
        self._status = AgentStatus.IDLE
        self._error: str | None = None

    @property
    def status(self) -> AgentStatus:
        return self._status

    @property
    def error(self) -> str | None:
        return self._error

    @property
    def is_running(self) -> bool:
        return self._status in self._ACTIVE

    @property
    def is_aborted(self) -> bool:
        return self._status is AgentStatus.ABORTED

    def start(self) -> None:
        """开始一次执行；活动态中重复 start 抛错（防止并发 run）。"""
        if self._status in self._ACTIVE:
            raise RuntimeError(f"Cannot start while status is {self._status.value}")
        self._status = AgentStatus.EXECUTING
        self._error = None

    def finish(self) -> None:
        self._status = AgentStatus.FINISHED

    def abort(self) -> None:
        """请求中止：主循环下一次轮询 is_aborted 时退出。"""
        self._status = AgentStatus.ABORTED

    def fail(self, error: str) -> None:
        self._status = AgentStatus.ERROR
        self._error = error

    def pause(self) -> None:
        if self._status is AgentStatus.EXECUTING:
            self._status = AgentStatus.PAUSED

    def resume(self) -> None:
        if self._status is AgentStatus.PAUSED:
            self._status = AgentStatus.EXECUTING

    def request_approval(self) -> None:
        if self._status is AgentStatus.EXECUTING:
            self._status = AgentStatus.APPROVAL_PENDING

    def approve(self) -> None:
        if self._status is AgentStatus.APPROVAL_PENDING:
            self._status = AgentStatus.EXECUTING

    def reject(self) -> None:
        if self._status is AgentStatus.APPROVAL_PENDING:
            self._status = AgentStatus.ABORTED
