"""应用配置与模型供应商注册表。

Phase 1 只提供骨架；Phase 2 的模型客户端将复用 ``DEFAULT_MODEL_PROVIDERS``。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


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


@lru_cache
def get_settings() -> Settings:
    """返回单例配置（进程内缓存）。"""
    return Settings()
