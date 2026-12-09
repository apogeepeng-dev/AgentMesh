"""API 请求/响应 schema（Pydantic） 定义出入参
"""

from __future__ import annotations

from pydantic import BaseModel

from app.auth.users import UserRole


class TaskCreate(BaseModel):
    """创建任务的请求体。"""

    goal: str
    model_id: str = "deepseek-chat"
    session_id: str | None = None


class SessionCreate(BaseModel):
    """创建会话的请求体。"""

    title: str = "新会话"


class RegisterRequest(BaseModel):
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str


class UserPublic(BaseModel):
    """对外暴露的用户（不含密码哈希）。"""

    id: str
    email: str
    role: UserRole
    created_at: float


# ---------------- 知识库（RAG） ----------------


class KnowledgeDocumentCreate(BaseModel):
    """知识库入库请求。

    ``text`` 与 ``path`` 二选一：``text`` 直接给正文；``path`` 给本地文件路径
    （PDF 走分页解析，结构识别才拿得到章节）。
    """

    title: str
    document_id: str | None = None
    text: str | None = None
    path: str | None = None


class KnowledgeDocumentResult(BaseModel):
    """入库结果。"""

    document_id: str
    title: str
    chunks: int


class KnowledgeSearchRequest(BaseModel):
    """知识库检索请求。"""

    query: str
    top_k: int = 5


class KnowledgeHit(BaseModel):
    """一条检索命中（带溯源字段，供答案标注引用）。"""

    text: str
    score: float
    document_id: str
    doc_title: str | None = None
    section_path: list[str] = []
    page_start: int | None = None
    page_end: int | None = None


class KnowledgeSearchResponse(BaseModel):
    """检索结果。"""

    query: str
    hits: list[KnowledgeHit]
    reranked: bool


class KnowledgeStatsResponse(BaseModel):
    """知识库状态：用来解释"为什么检索不到"。"""

    documents: int
    chunks: int
    embedder: str
    sparse: bool
    rerank: bool


# ---------------- 长期记忆 ----------------


class MemoryCreate(BaseModel):
    """写入一条长期记忆。"""

    content: str
    scope: str = "session"
    scope_id: str | None = None
    tags: list[str] = []
    importance: float = 0.5
