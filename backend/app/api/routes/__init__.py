"""API 路由集合。"""

from app.api.routes.approvals import router as approvals_router
from app.api.routes.auth import router as auth_router
from app.api.routes.knowledge import router as knowledge_router
from app.api.routes.sessions import router as sessions_router
from app.api.routes.tasks import router as tasks_router
from app.api.routes.traces import router as traces_router

__all__ = [
    "approvals_router",
    "auth_router",
    "knowledge_router",
    "sessions_router",
    "tasks_router",
    "traces_router",
]
