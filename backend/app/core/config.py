"""应用配置与模型供应商注册表。

Phase 1 只提供骨架；Phase 2 的模型客户端将复用 ``DEFAULT_MODEL_PROVIDERS``。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

# 把 backend/.env 加载进 os.environ（模型客户端 resolver 通过 os.environ 读 API key）。
# 注意：pydantic-settings 只把 .env 读进 Settings 对象，并不会写入 os.environ。
load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class ModelProvider(BaseModel):
    """一个 OpenAI 兼容的模型供应商。"""

    name: str
    base_url: str
    models: tuple[str, ...] = ()


# 国内外主流模型供应商（均为 OpenAI 兼容协议，换 base_url + model_id 即可切换）。
DEFAULT_MODEL_PROVIDERS: dict[str, ModelProvider] = {
    "openai": ModelProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        models=("gpt-4o", "gpt-4o-mini"),
    ),
    "deepseek": ModelProvider(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        models=("deepseek-chat", "deepseek-reasoner"),
    ),
    "qwen": ModelProvider(
        name="qwen",
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        models=("qwen-vl-max", "qwen-max"),
    ),
}


class Settings(BaseSettings):
    """全局配置，可用环境变量覆盖（前缀 ``AGENTMESH_``）。"""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="AGENTMESH_", extra="ignore")

    app_name: str = "AgentMesh"
    app_version: str = "0.1.0"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    secret_key: str = "dev-secret-change-me-0123456789abcdef"  # 生产环境需覆盖
    # 数据访问后端：memory（默认，进程内）| sqlite（落盘持久化）
    dao: str = "memory"
    # sqlite 模式下的数据库文件路径；缺省用 backend/data/agentmesh.db
    db_path: str | None = None
    # 向量库：memory（默认，内存全量余弦）| qdrant（真实向量库）
    vector_store: str = "memory"
    # qdrant_url 走服务端；只给 qdrant_path 则用本地进程内持久化模式
    qdrant_url: str | None = None
    qdrant_path: str | None = None
    qdrant_collection: str = "agentmesh_chunks"


@lru_cache
def get_settings() -> Settings:
    """返回单例配置（进程内缓存）。"""
    return Settings()
