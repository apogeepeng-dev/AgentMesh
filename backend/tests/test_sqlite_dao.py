"""SQLite DAO 单测：落盘 + 跨实例持久化 + seq 回放（与内存版同场景对齐）。"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from app.dao.entities import Session, StoredEvent, Task, TaskStatus
from app.dao.sqlite import SqliteDAOFactory

_TMP_DIR = Path(__file__).resolve().parents[1] / ".sqlite_test_tmp"


@pytest.fixture
def db_path() -> str:
    _TMP_DIR.mkdir(parents=True, exist_ok=True)
    path = str(_TMP_DIR / f"test_{uuid.uuid4().hex}.db")
    yield path
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(path + suffix)
        except FileNotFoundError:
            pass


async def test_task_crud(db_path: str) -> None:
    repo = SqliteDAOFactory(db_path).task_repository()
    task = Task(goal="查天气", session_id="s1")
    await repo.create(task)

    fetched = await repo.get(task.id)
    assert fetched is not None
    assert fetched.goal == "查天气"
    assert fetched.status is TaskStatus.PENDING

    tasks = await repo.list(session_id="s1")
    assert [t.id for t in tasks] == [task.id]

    await repo.update_status(task.id, TaskStatus.RUNNING)
    assert (await repo.get(task.id)).status is TaskStatus.RUNNING

    assert await repo.get("no-such-id") is None


async def test_session_crud(db_path: str) -> None:
    repo = SqliteDAOFactory(db_path).session_repository()
    await repo.create(Session(title="会话A"))
    await repo.create(Session(title="会话B"))
    assert len(await repo.list()) == 2
    assert (await repo.get("no-such-id")) is None


async def test_event_store_seq_and_replay(db_path: str) -> None:
    store = SqliteDAOFactory(db_path).event_store()
    for i in range(3):
        await store.append(StoredEvent(id=f"e{i}", task_id="t1", type="tool_result", data={"i": i}))

    assert await store.latest_seq("t1") == 3

    events = await store.get_events("t1", after_seq=1)
    assert [e.seq for e in events] == [2, 3]
    assert events[0].data == {"i": 1}  # data JSON 往返一致（seq 2 = 第 2 条）
    assert events[1].data == {"i": 2}

    # 不同 task 的 seq 互不影响
    await store.append(StoredEvent(id="x", task_id="t2", type="user_message"))
    assert await store.latest_seq("t2") == 1
    assert await store.latest_seq("t1") == 3


async def test_persistence_across_factory_instances(db_path: str) -> None:
    """核心验证：换一个工厂实例（新连接）仍能读到之前写入的数据。"""
    factory_a = SqliteDAOFactory(db_path)
    task = Task(goal="持久化验证", model_id="deepseek-chat")
    await factory_a.task_repository().create(task)
    await factory_a.event_store().append(
        StoredEvent(id="e1", task_id=task.id, type="user_message", data={"content": "hi"})
    )

    # 模拟进程重启：全新工厂实例 + 全新连接
    factory_b = SqliteDAOFactory(db_path)
    fetched = await factory_b.task_repository().get(task.id)
    assert fetched is not None
    assert fetched.goal == "持久化验证"

    events = await factory_b.event_store().get_events(task.id)
    assert len(events) == 1
    assert events[0].data == {"content": "hi"}


async def test_agent_service_with_sqlite_factory(db_path: str) -> None:
    """AgentService 桥接 sqlite 工厂：建任务 → 落库 → 可取回。"""
    from app.services.agent_service import AgentService

    service = AgentService(SqliteDAOFactory(db_path))
    task = await service.create_task("目标", session_id="s9")
    assert (await service.get_task(task.id)).goal == "目标"
    assert len(await service.list_tasks(session_id="s9")) == 1
