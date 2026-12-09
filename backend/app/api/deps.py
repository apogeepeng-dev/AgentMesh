"""FastAPI 依赖注入（薄封装，进程内单例）。

存储后端由配置切换：``AGENTMESH_DAO=memory``（默认）| ``AGENTMESH_DAO=sqlite``。
sqlite 模式数据落在 ``AGENTMESH_DB_PATH``（缺省 backend/data/agentmesh.db）。
知识库由 ``AGENTMESH_KNOWLEDGE=off|auto|on`` 切换（默认 off）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.auth.deps import get_approval_service
from app.core.config import get_settings
from app.dao.factory import DAOFactory, InMemoryDAOFactory
from app.dao.sqlite import SqliteDAOFactory
from app.rag.knowledge_base import KnowledgeBase, resolve_knowledge_base
from app.runtime.memory.long_term import MemoryService, SQLiteMemoryStore
from app.runtime.skill.loader import SkillCatalog
from app.runtime.tool.mcp_manager import MCPManager, load_mcp_configs
from app.services.agent_service import AgentService

_DEFAULT_DB_PATH = str(Path(__file__).resolve().parents[2] / "data" / "agentmesh.db")


@lru_cache
def get_dao_factory() -> DAOFactory:
    """按配置返回 DAO 工厂单例（内存 或 SQLite 持久化）。"""
    settings = get_settings()
    if settings.dao == "sqlite":
        return SqliteDAOFactory(settings.db_path or _DEFAULT_DB_PATH)
    return InMemoryDAOFactory()


@lru_cache
def get_knowledge_base_service() -> KnowledgeBase | None:
    """知识库单例；``None`` 表示未启用（路由据此返回 503）。"""
    return resolve_knowledge_base()


@lru_cache
def get_mcp_manager() -> MCPManager:
    """MCP 连接管理器单例。

    配置错误（JSON 写坏、stdio 缺 command）在这里直接抛错：与其悄悄少接一个
    server、让模型以为工具不存在，不如启动时就暴露配置问题。
    """
    settings = get_settings()
    if not settings.mcp_enabled:
        return MCPManager([])
    configs = load_mcp_configs(
        inline=settings.mcp_servers,
        path=settings.mcp_config_path,
    )
    return MCPManager(configs)


@lru_cache
def get_skill_catalog() -> SkillCatalog | None:
    """Skill 目录单例；未启用返回 None。"""
    settings = get_settings()
    if not settings.skills:
        return None
    root = (
        Path(settings.skills_dir)
        if settings.skills_dir
        else Path(__file__).resolve().parents[2] / "skills"
    )
    return SkillCatalog.from_directory(root)


@lru_cache
def get_memory_service() -> MemoryService | None:
    """长期记忆单例；未启用返回 None。"""
    settings = get_settings()
    if not settings.memory:
        return None
    path = settings.memory_db_path or str(
        Path(__file__).resolve().parents[2] / "data" / "memory.db"
    )
    return MemoryService(SQLiteMemoryStore(path))


@lru_cache
def get_agent_service() -> AgentService:
    """AgentService 单例（真实客户端 + 可选知识库 + 审批门 + MCP）。

    审批服务与 ``/api/approvals`` 路由**共用同一个实例**——否则前端批准了，
    运行中的 Agent 也收不到（这是 HITL 最容易接错的一处）。
    """
    settings = get_settings()
    return AgentService(
        get_dao_factory(),
        knowledge_base=get_knowledge_base_service(),
        approval_service=get_approval_service(),
        enable_builtin_tools=settings.builtin_tools,
        approval_timeout=settings.hitl_timeout_seconds,
        workflow=settings.workflow,
        mcp_manager=get_mcp_manager(),
        skill_catalog=get_skill_catalog(),
        memory_service=get_memory_service(),
        context_compaction=settings.context_compaction,
        compaction_max_chars=settings.context_compaction_max_chars,
        dynamic_workflow=settings.workflow_dynamic,
        workflow_max_steps=settings.workflow_max_steps,
        workflow_max_replans=settings.workflow_max_replans,
        context_window_override=settings.context_window_override,
        delegation=settings.delegation,
        delegation_max_subagents=settings.delegation_max_subagents,
        delegation_max_parallel=settings.delegation_max_parallel,
        subagent_max_iterations=settings.subagent_max_iterations,
        subagent_model=settings.subagent_model,
        delegation_force_complex=settings.delegation_force_complex,
    )
