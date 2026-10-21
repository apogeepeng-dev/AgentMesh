"""AgentMesh FastAPI 应用入口。"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    approvals_router,
    auth_router,
    knowledge_router,
    sessions_router,
    tasks_router,
    traces_router,
)
from app.core.config import get_settings


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    settings = get_settings()

    app = FastAPI(title=settings.app_name, version=settings.app_version)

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
    app.include_router(sessions_router)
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
