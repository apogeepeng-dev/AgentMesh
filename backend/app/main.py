"""AgentMesh FastAPI 应用入口。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import get_mcp_manager
from app.api.routes import (
    approvals_router,
    auth_router,
    knowledge_router,
    mcp_router,
    memories_router,
    sessions_router,
    skills_router,
    tasks_router,
    traces_router,
)
from app.core.config import get_settings


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动时校验 MCP 配置，关闭时释放子进程 / HTTP 连接。"""
    manager = get_mcp_manager()  # 配置错误在启动阶段暴露，而不是第一条任务才炸
    yield
    await manager.close()


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=_lifespan,
    )

    # Phase 10 再收紧 CORS 为白名单；骨架阶段先放开。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router)
    app.include_router(approvals_router)
    app.include_router(tasks_router)
    app.include_router(knowledge_router)
    app.include_router(mcp_router)
    app.include_router(memories_router)
    app.include_router(sessions_router)
    app.include_router(skills_router)
    app.include_router(traces_router)

    @app.get("/api/health", tags=["system"])
    async def health() -> dict[str, str]:
        """健康检查。"""
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
        }

    return app


app = create_app()
