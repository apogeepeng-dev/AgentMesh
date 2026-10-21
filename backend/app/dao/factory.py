"""DAO 工厂（对应 tarko `IDAOFactory`）。

切换存储后端 = 换一个 DAOFactory 实现（内存 → PostgreSQL），服务层不变。

它是上层业务代码（如 FastAPI 的路由、Service 层）唯一需要关心的入口

    决定当前系统到底使用内存存储还是 SQLite 存储，并负责实例化仓储供上层调用
    它把 repositories.py 和 sqlite.py 组装起来。业务层只管跟它要 
    task_repository()、event_store()，拿到手的是抽象类型，不关心底层到底是内存还是 SQLite
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.dao.repositories import (
    EventStore,
    InMemoryEventStore,
    InMemorySessionRepository,
    InMemoryTaskRepository,
    SessionRepository,
    TaskRepository,
)


class DAOFactory(ABC):
    """数据访问对象工厂。"""

    @abstractmethod
    def task_repository(self) -> TaskRepository:
        """任务仓储。"""

    @abstractmethod
    def session_repository(self) -> SessionRepository:
        """会话仓储。"""

    @abstractmethod
    def event_store(self) -> EventStore:
        """事件仓储。"""


class InMemoryDAOFactory(DAOFactory):
    """内存实现（Phase 3 MVP；PostgreSQL 实现后续替换）。"""

    def __init__(self) -> None:
        self._tasks = InMemoryTaskRepository()
        self._sessions = InMemorySessionRepository()
        self._events = InMemoryEventStore()

    def task_repository(self) -> TaskRepository:
        return self._tasks

    def session_repository(self) -> SessionRepository:
        return self._sessions

    def event_store(self) -> EventStore:
        return self._events
