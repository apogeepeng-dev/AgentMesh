"""SQLite 持久化 DAO（Task/Session/EventStore 的真实落盘实现）。

后端 DAO 层持久化实现：用标准库 sqlite3 把 Task、Session、EventStore 三类数据真正落到 
SQLite 数据库文件里。它和内存版 DAO 提供同样的接口，上层业务代码不需要关心底层是内存还是 SQLite，
只要替换 DAOFactory 即可切换持久化方式

设计：
- 用标准库 ``sqlite3`` 封装 async 接口（``asyncio.to_thread``），零新增依赖；
- 每个操作独立短连接 + WAL + busy_timeout，避免跨线程连接状态问题；
- 表结构与 ``dao/entities.py`` 一一对应；切换内存/持久化 = 换 DAOFactory。
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

# 它 import 了 entities.py 中的实体，将数据库的 dict 转换回 Task、Session 等实体
from app.dao.entities import Session, StoredEvent, Task, TaskStatus
from app.dao.factory import DAOFactory
from app.dao.repositories import EventStore, SessionRepository, TaskRepository

# 建表
_SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id         TEXT PRIMARY KEY,
    goal       TEXT NOT NULL,
    session_id TEXT,
    model_id   TEXT NOT NULL,
    status     TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id         TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id        TEXT NOT NULL,
    task_id   TEXT NOT NULL,
    type      TEXT NOT NULL,
    data      TEXT NOT NULL,   -- JSON 序列化的字典（SQL 注释用 --，不是 //）
    seq       INTEGER NOT NULL,
    timestamp REAL NOT NULL,
    PRIMARY KEY (task_id, seq)
);
"""

# 轻量级异步 SQLite 封装：每个操作开一个短连接，放进线程池执行
class _Sqlite:
    """轻量 async 封装：每个操作一个短连接。"""
    # 数据库路径
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
    # 创建SQLite连接
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def init_sync(self) -> None:
        """建表（同步；仅在工厂初始化时调用一次）。"""
        conn = self._connect()
        try:
            conn.executescript(_SCHEMA)
            conn.commit()
        finally:
            conn.close()

    """异步执行写操作，例如 INSERT、UPDATE。内部用 asyncio.to_thread 
    调同步 SQLite，执行后 commit，最后关闭连接。"""
    async def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        def _run() -> None:
            conn = self._connect()
            try:
                conn.execute(sql, params)
                conn.commit()
            finally:
                conn.close()

        await asyncio.to_thread(_run)
    # 异步查询单行
    async def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        def _run() -> dict[str, Any] | None:
            conn = self._connect()
            try:
                row = conn.execute(sql, params).fetchone()
                return dict(row) if row is not None else None
            finally:
                conn.close()

        return await asyncio.to_thread(_run)
    # 异步查询多行
    '''
    因为 sqlite3 是同步阻塞库，如果直接在协程里写：
    conn.execute(sql, params).fetchall()
    会卡住整个事件循环，导致其他协程无法运行。
    所以这里用 asyncio.to_thread 把它丢到线程池执行
    async def:这表示它是一个协程函数。调用它不会立刻执行，
    而是返回一个协程对象，需要 await 才会真正运行
    self._connect()：创建一个新的 SQLite 连接。
    同步函数 _run
        设置 row_factory = sqlite3.Row；
        开启 WAL；
        设置 busy_timeout=5000。
        conn.execute(sql, params)：执行查询，使用参数化 SQL，防止注入。
        .fetchall()：取出所有结果行。
        [dict(r) for r in ...]：把每一行 sqlite3.Row 转成普通 dict。
        finally: conn.close()：无论查询成功还是抛异常，都关闭连接。
    这里每个操作都使用独立短连接，避免跨线程复用连接带来的状态问题
    '''
    async def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        def _run() -> list[dict[str, Any]]:
            conn = self._connect()
            try:
                return [dict(r) for r in conn.execute(sql, params).fetchall()]
            finally:
                conn.close()
# asyncio.to_thread把 _run 提交到默认线程池执行，并返回一个可等待对象。
# 先把 _run 放到线程池里执行，等它执行完后再返回结果。这样就不会阻塞事件循环。
        return await asyncio.to_thread(_run)

# 实现 TaskRepository 接口，负责任务表的读写
class SqliteTaskRepository(TaskRepository):
    def __init__(self, db: _Sqlite) -> None:
        self._db = db

    async def create(self, task: Task) -> Task:
        await self._db.execute(
            "INSERT INTO tasks (id, goal, session_id, model_id, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                task.id,
                task.goal,
                task.session_id,
                task.model_id,
                task.status.value,
                task.created_at,
            ),
        )
        return task

    async def get(self, task_id: str) -> Task | None:
        row = await self._db.fetchone("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return Task(**row) if row else None

    async def list(self, session_id: str | None = None) -> list[Task]:
        if session_id is None:
            rows = await self._db.fetchall("SELECT * FROM tasks ORDER BY created_at")
        else:
            rows = await self._db.fetchall(
                "SELECT * FROM tasks WHERE session_id = ? ORDER BY created_at", (session_id,)
            )
        return [Task(**r) for r in rows]

    async def update_status(self, task_id: str, status: TaskStatus) -> None:
        await self._db.execute(
            "UPDATE tasks SET status = ? WHERE id = ?", (status.value, task_id)
        )


class SqliteSessionRepository(SessionRepository):
    def __init__(self, db: _Sqlite) -> None:
        self._db = db

    async def create(self, session: Session) -> Session:
        await self._db.execute(
            "INSERT INTO sessions (id, title, created_at) VALUES (?, ?, ?)",
            (session.id, session.title, session.created_at),
        )
        return session

    async def get(self, session_id: str) -> Session | None:
        row = await self._db.fetchone("SELECT * FROM sessions WHERE id = ?", (session_id,))
        return Session(**row) if row else None

    async def list(self) -> list[Session]:
        rows = await self._db.fetchall("SELECT * FROM sessions ORDER BY created_at")
        return [Session(**r) for r in rows]


class SqliteEventStore(EventStore):
    def __init__(self, db: _Sqlite) -> None:
        self._db = db

    async def append(self, event: StoredEvent) -> StoredEvent:
        # per-task 单调 seq：取当前最大 seq + 1（锁外单语句，WAL + busy_timeout 兜底并发）
        await self._db.execute(
            "INSERT INTO events (id, task_id, type, data, seq, timestamp) "
            "SELECT ?, ?, ?, ?, COALESCE(MAX(seq), 0) + 1, ? FROM events WHERE task_id = ?",
            (
                event.id,
                event.task_id,
                event.type,
                json.dumps(event.data, ensure_ascii=False),
                event.timestamp,
                event.task_id,
            ),
        )
        # 回读本行以拿到实际分配的 seq（并发下 MAX+1 才是权威值），
        # 供 SSE 推流当断线重连游标用。
        row = await self._db.fetchone(
            "SELECT * FROM events WHERE task_id = ? AND id = ?", (event.task_id, event.id)
        )
        if row is None:  # 理论上不可达：刚插入的行读不到
            raise RuntimeError(f"事件写入后回读失败: task={event.task_id} id={event.id}")
        return self._row_to_event(row)

    async def get_events(self, task_id: str, after_seq: int = 0) -> list[StoredEvent]:
        rows = await self._db.fetchall(
            "SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq",
            (task_id, after_seq),
        )
        return [self._row_to_event(r) for r in rows]

    async def latest_seq(self, task_id: str) -> int:
        row = await self._db.fetchone(
            "SELECT COALESCE(MAX(seq), 0) AS seq FROM events WHERE task_id = ?", (task_id,)
        )
        return int(row["seq"]) if row else 0

    @staticmethod
    def _row_to_event(row: dict[str, Any]) -> StoredEvent:
        return StoredEvent(
            id=row["id"],
            task_id=row["task_id"],
            type=row["type"],
            data=json.loads(row["data"]) if row["data"] else {},
            seq=row["seq"],
            timestamp=row["timestamp"],
        )


class SqliteDAOFactory(DAOFactory):
    """SQLite 持久化工厂（内存工厂的同接口替代）。"""

    def __init__(self, db_path: str | Path) -> None:
        self._db = _Sqlite(db_path)
        self._db.init_sync()  # 建表（启动期同步一次，量级毫秒）
        self._tasks = SqliteTaskRepository(self._db)
        self._sessions = SqliteSessionRepository(self._db)
        self._events = SqliteEventStore(self._db)

    def task_repository(self) -> TaskRepository:
        return self._tasks

    def session_repository(self) -> SessionRepository:
        return self._sessions

    def event_store(self) -> EventStore:
        return self._events
