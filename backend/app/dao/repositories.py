"""仓储抽象 + 内存实现（Repository 模式，后续换 PostgreSQL）。

IO 边界一律 async（§5）：内存实现无需真正 await，但接口保持 async，
这样将来换成 asyncpg 实现时调用方无需改动。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.dao.entities import Session, StoredEvent, Task, TaskStatus


# 它依赖 entities.py 来明确方法的参数和返回值类型
# 仓储抽象
class TaskRepository(ABC):
    """任务仓储。"""

    @abstractmethod
    async def create(self, task: Task) -> Task:
        """创建任务并返回（含自动生成的 id）。"""

    @abstractmethod
    async def get(self, task_id: str) -> Task | None:
        """按 id 查任务，不存在返回 None。"""

    @abstractmethod
    async def list(self, session_id: str | None = None) -> list[Task]:
        """列出任务，可按 session_id 过滤。"""

    @abstractmethod
    async def update_status(self, task_id: str, status: TaskStatus) -> None:
        """更新任务状态。"""


class SessionRepository(ABC):
    """会话仓储。"""

    @abstractmethod
    async def create(self, session: Session) -> Session:
        """创建会话。"""

    @abstractmethod
    async def get(self, session_id: str) -> Session | None:
        """按 id 查会话，不存在返回 None。"""

    @abstractmethod
    async def list(self) -> list[Session]:
        """列出全部会话。"""


class EventStore(ABC):
    """事件仓储：追加 + 按 seq 回放（SSE 断线重连的关键）。"""

    @abstractmethod
    async def append(self, event: StoredEvent) -> StoredEvent:
        """追加一条事件，由本仓库分配 per-task 单调 seq，并**返回落库后的那条**。

        必须返回带已分配 seq 的副本：SSE 推流要用这个 seq 作为断线重连游标。
        若推流方自己编 seq，就会出现"流上的 seq"与"回放的 seq"两套编号，
        `events?after=` 的语义随之失效（详见 ``AgentSession._drain``）。
        """

    @abstractmethod
    async def get_events(self, task_id: str, after_seq: int = 0) -> list[StoredEvent]:
        """返回某 task 中 seq > after_seq 的事件（按 seq 升序）。"""

    @abstractmethod
    async def latest_seq(self, task_id: str) -> int:
        """返回某 task 当前最大 seq（无事件时为 0）。"""

# 内存实现
class InMemoryTaskRepository(TaskRepository):
    def __init__(self) -> None:
        self._tasks: dict[str, Task] = {}

    async def create(self, task: Task) -> Task:
        self._tasks[task.id] = task
        return task

    async def get(self, task_id: str) -> Task | None:
        return self._tasks.get(task_id)

    async def list(self, session_id: str | None = None) -> list[Task]:
        tasks = list(self._tasks.values())
        if session_id is not None:
            tasks = [t for t in tasks if t.session_id == session_id]
        return tasks

    async def update_status(self, task_id: str, status: TaskStatus) -> None:
        task = self._tasks.get(task_id)
        if task is not None:
            task.status = status


class InMemorySessionRepository(SessionRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    async def create(self, session: Session) -> Session:
        self._sessions[session.id] = session
        return session

    async def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    async def list(self) -> list[Session]:
        return list(self._sessions.values())


class InMemoryEventStore(EventStore):
    def __init__(self) -> None:
        self._events: dict[str, list[StoredEvent]] = {}
        self._seqs: dict[str, int] = {}

    async def append(self, event: StoredEvent) -> StoredEvent:
        seq = self._seqs.get(event.task_id, 0) + 1
        self._seqs[event.task_id] = seq
        stored = event.model_copy(update={"seq": seq})
        self._events.setdefault(event.task_id, []).append(stored)
        return stored

    async def get_events(self, task_id: str, after_seq: int = 0) -> list[StoredEvent]:
        return [e for e in self._events.get(task_id, []) if e.seq > after_seq]

    async def latest_seq(self, task_id: str) -> int:
        return self._seqs.get(task_id, 0)
