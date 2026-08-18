"""Session 路由：创建 / 列出会话。"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_dao_factory
from app.api.schemas import SessionCreate
from app.dao.entities import Session
from app.dao.factory import DAOFactory

router = APIRouter(prefix="/api/sessions", tags=["sessions"])


@router.post("", response_model=Session, status_code=201)
async def create_session(
    payload: SessionCreate,
    dao: Annotated[DAOFactory, Depends(get_dao_factory)],
) -> Session:
    """创建会话。"""
    return await dao.session_repository().create(Session(title=payload.title))


@router.get("", response_model=list[Session])
async def list_sessions(
    dao: Annotated[DAOFactory, Depends(get_dao_factory)],
) -> list[Session]:
    """列出全部会话。"""
    return await dao.session_repository().list()
