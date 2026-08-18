"""用户模型与存储（对应 PROJECT_PLAN §15 / §16.1 users 表）。"""

from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from enum import StrEnum

from pydantic import BaseModel, Field


class UserRole(StrEnum):
    USER = "user"
    ADMIN = "admin"


class User(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    email: str
    hashed_password: str
    role: UserRole = UserRole.USER
    created_at: float = Field(default_factory=time.time)


class UserStore(ABC):
    """用户存储抽象。PostgreSQL 后置（Phase 12），MVP 内存。"""

    @abstractmethod
    async def create(self, user: User) -> User:
        """创建用户。"""

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None:
        """按邮箱查用户。"""

    @abstractmethod
    async def get(self, user_id: str) -> User | None:
        """按 id 查用户。"""


class InMemoryUserStore(UserStore):
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._by_email: dict[str, User] = {}

    async def create(self, user: User) -> User:
        self._users[user.id] = user
        self._by_email[user.email] = user
        return user

    async def get_by_email(self, email: str) -> User | None:
        return self._by_email.get(email)

    async def get(self, user_id: str) -> User | None:
        return self._users.get(user_id)
