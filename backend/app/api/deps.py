"""FastAPI 依赖注入（薄封装，进程内单例）。

存储后端由配置切换：``AGENTMESH_DAO=memory``（默认）| ``AGENTMESH_DAO=sqlite``。
sqlite 模式数据落在 ``AGENTMESH_DB_PATH``（缺省 backend/data/agentmesh.db）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings
from app.dao.factory import DAOFactory, InMemoryDAOFactory
from app.dao.sqlite import SqliteDAOFactory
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
def get_agent_service() -> AgentService:
    """AgentService 单例（真实 OpenAI 客户端工厂）。"""
    return AgentService(get_dao_factory())
