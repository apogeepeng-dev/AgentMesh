"""Agent 执行状态机（ExecutionController，对应 tarko `AgentStatus` + 执行控制）。

管理单 Agent 一次 run 的生命周期，并提供 abort 信号供主循环轮询。
同一时刻只能有一个 run 处于活动态（EXECUTING / PAUSED / APPROVAL_PENDING）。
"""

from __future__ import annotations

import asyncio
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
    """Agent 执行状态机。

    除了状态本身，还持有一个 **abort 信号**（``asyncio.Event``）：状态只能被"轮询"，
    而信号可以被 ``await``。长耗时的 IO（流式 chunk、工具调用）需要后者才能在
    毫秒级响应中止，而不是等当前整个 await 返回。
    """

    _ACTIVE = {AgentStatus.EXECUTING, AgentStatus.PAUSED, AgentStatus.APPROVAL_PENDING}

    def __init__(self) -> None:
        self._status = AgentStatus.IDLE
        self._error: str | None = None
        self._abort_event = asyncio.Event()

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

    @property
    def abort_event(self) -> asyncio.Event:
        """中止信号：``is_set()`` 为真表示已请求中止。

        供流式循环 / 工具执行等"高频检查点"使用；也可 ``await`` 它做阻塞等待。
        """
        return self._abort_event

    def should_abort(self) -> bool:
        """检查点用：是否应中止。等价于 ``is_aborted``，但语义是"询问"。"""
        return self._status is AgentStatus.ABORTED

    def start(self) -> None:
        """开始一次执行；活动态中重复 start 抛错（防止并发 run）。"""
        if self._status in self._ACTIVE:
            raise RuntimeError(f"Cannot start while status is {self._status.value}")
        self._status = AgentStatus.EXECUTING
        self._error = None
        self._abort_event.clear()  # 重新开始时要清掉上一次的中止信号

    def finish(self) -> None:
        self._status = AgentStatus.FINISHED

    def abort(self) -> bool:
        """请求中止，返回"本次是否真的改变了状态"。

        - 已成功结束（FINISHED）/ 已失败（ERROR）的执行**不再**被中止：
          否则用户对已完成的任务点"停止"，会把落库状态从 finished 改写成 aborted。
        - 重复中止是幂等的（返回 False），信号仍保持 set。
        """
        if self._status in (AgentStatus.FINISHED, AgentStatus.ERROR):
            return False
        already = self._status is AgentStatus.ABORTED
        self._status = AgentStatus.ABORTED
        self._abort_event.set()
        return not already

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
