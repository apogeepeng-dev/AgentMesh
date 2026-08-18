"""FastAPI 依赖注入（薄封装，进程内单例）。"""

from __future__ import annotations

from functools import lru_cache

from app.dao.factory import DAOFactory, InMemoryDAOFactory
from app.services.agent_service import AgentService


@lru_cache
def get_dao_factory() -> DAOFactory:
    """数据访问工厂单例（内存实现，Phase 4+ 换 PostgreSQL）。"""
    return InMemoryDAOFactory()


@lru_cache
def get_agent_service() -> AgentService:
    """AgentService 单例（真实 OpenAI 客户端工厂）。"""
    return AgentService(get_dao_factory())
