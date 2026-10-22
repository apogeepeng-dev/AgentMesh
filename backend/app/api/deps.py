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
def get_agent_service() -> AgentService:
    """AgentService 单例（真实客户端 + 可选知识库 + 审批门）。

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
    )
