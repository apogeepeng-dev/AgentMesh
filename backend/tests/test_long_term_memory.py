"""长期记忆测试：写入/召回、作用域隔离、SQLite 持久化、工具与 prompt 注入。"""

from __future__ import annotations

from pathlib import Path

from app.dao.entities import Task
from app.dao.factory import InMemoryDAOFactory
from app.runtime.memory.long_term import (
    InMemoryMemoryStore,
    MemoryService,
    SQLiteMemoryStore,
)
from app.services.agent_service import AgentService


async def test_remember_recall_and_scope_isolation() -> None:
    service = MemoryService(InMemoryMemoryStore())
    await service.remember(
        "用户偏好中文回答",
        scope="session",
        scope_id="s1",
        tags=["preference"],
    )
    await service.remember(
        "项目使用 Python 3.12",
        scope="session",
        scope_id="s1",
        tags=["project"],
    )
    await service.remember(
        "另一个会话的记忆",
        scope="session",
        scope_id="s2",
    )

    hits = await service.recall("中文偏好", scope="session", scope_id="s1")
    assert hits
    assert "中文" in hits[0].content

    # 不同 session 不能互相看到
    other = await service.recall("中文偏好", scope="session", scope_id="s2")
    assert all("另一个会话" in hit.content for hit in other)


async def test_duplicate_content_is_deduplicated() -> None:
    service = MemoryService(InMemoryMemoryStore())
    first = await service.remember("记住这个", scope="global")
    second = await service.remember("记住这个", scope="global", importance=0.9)
    assert first.id == second.id
    assert second.importance == 0.9
    assert len(await service.list_memories(scope="global")) == 1


async def test_sqlite_persists_across_instances(tmp_path: Path) -> None:
    db_path = tmp_path / "memory.db"
    first = MemoryService(SQLiteMemoryStore(db_path))
    record = await first.remember(
        "跨进程保留的记忆",
        scope="session",
        scope_id="s1",
        tags=["fact"],
    )

    second = MemoryService(SQLiteMemoryStore(db_path))
    hits = await second.recall("跨进程", scope="session", scope_id="s1")
    assert [hit.id for hit in hits] == [record.id]
    assert "跨进程" in hits[0].content


async def test_tools_and_prompt_rendering() -> None:
    service = MemoryService(InMemoryMemoryStore())
    tools = {tool.name: tool for tool in service.build_tools(scope="global")}
    assert set(tools) == {"remember", "recall"}

    result = await tools["remember"].function(content="用户喜欢简洁回答", tags="preference")
    assert "已记住" in result

    recalled = await tools["recall"].function(query="简洁")
    assert "用户喜欢简洁回答" in recalled

    memories = await service.list_memories(scope="global")
    prompt = service.format_for_prompt(memories)
    assert "Long-term memory" in prompt
    assert "用户喜欢简洁回答" in prompt


async def test_agent_service_injects_memory_and_tools() -> None:
    memory = MemoryService(InMemoryMemoryStore())
    await memory.remember(
        "历史约定：回答要带引用",
        scope="session",
        scope_id="session-1",
    )
    service = AgentService(InMemoryDAOFactory(), memory_service=memory)

    task = Task(goal="解释一下政策", session_id="session-1")
    tool_names = set(service._tool_map(task))
    assert {"remember", "recall"} <= tool_names

    agent = service._build_agent(task, memory_prompt=memory.format_for_prompt(
        await memory.recall(task.goal, scope="session", scope_id="session-1")
    ))
    assert "Long-term memory" in agent.instructions
    assert agent.tool_manager.get_tool("remember") is not None
    assert agent.tool_manager.get_tool("recall") is not None
