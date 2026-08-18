"""DAO 层单测：Task/Session 仓储 + EventStore 的 seq 分配与 after= 过滤。"""

from __future__ import annotations

from app.dao.entities import Session, StoredEvent, Task, TaskStatus
from app.dao.factory import InMemoryDAOFactory


async def test_task_create_get_and_list() -> None:
    repo = InMemoryDAOFactory().task_repository()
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


async def test_task_get_missing_returns_none() -> None:
    repo = InMemoryDAOFactory().task_repository()
    assert await repo.get("no-such-id") is None


async def test_session_create_and_list() -> None:
    repo = InMemoryDAOFactory().session_repository()
    await repo.create(Session(title="会话A"))
    await repo.create(Session(title="会话B"))
    assert len(await repo.list()) == 2


async def test_event_store_assigns_seq_and_replays_after() -> None:
    store = InMemoryDAOFactory().event_store()
    for i in range(3):
        await store.append(StoredEvent(id=f"e{i}", task_id="t1", type="tool_result"))

    assert await store.latest_seq("t1") == 3

    events = await store.get_events("t1", after_seq=1)
    assert [e.seq for e in events] == [2, 3]

    # 不同 task 的 seq 互不影响
    await store.append(StoredEvent(id="x", task_id="t2", type="user_message"))
    assert await store.latest_seq("t2") == 1
    assert await store.latest_seq("t1") == 3
