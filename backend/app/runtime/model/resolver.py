"""模型解析与客户端工厂（对应 tarko `model-resolver` + `llm-client`）。
runtime/model 目录的路由与工厂层

把用户给的 model_id（可能只是一个字符串，比如 "deepseek-chat"）
解析成完整的 AgentModel 配置，再据此创建真正的客户端实例
"""

from __future__ import annotations

import os

from app.core.config import DEFAULT_MODEL_PROVIDERS
from app.runtime.model.base import AgentModel
from app.runtime.model.openai import OpenAICompatibleClient


def _api_key_for(provider: str) -> str | None:
    """按供应商读环境变量，缺省回退到 OPENAI_API_KEY（兼容本地/聚合网关）。"""
    return os.environ.get(f"{provider.upper()}_API_KEY") or os.environ.get("OPENAI_API_KEY")


#: 已知模型的上下文窗口（token）。声明出来是为了让上下文预算有据可依，
#: 而不是靠一个全局默认值去猜。
CONTEXT_WINDOWS: dict[str, int] = {
    "deepseek-chat": 64 * 1024,
    "deepseek-reasoner": 64 * 1024,
    "gpt-4o": 128 * 1024,
    "gpt-4o-mini": 128 * 1024,
}


def _window_for(model_id: str) -> int | None:
    return CONTEXT_WINDOWS.get(model_id)


def resolve_model(model_id: str, provider: str | None = None) -> AgentModel:
    """把 model_id 解析成带 base_url/api_key 的 AgentModel。

    显式传 provider 时按名查找；否则在所有供应商里按 model_id 反查。
    自定义 base_url 的模型可跳过此函数，直接构造 AgentModel 传给 create_client。
    """
    if provider is not None:
        prov = DEFAULT_MODEL_PROVIDERS.get(provider)
        if prov is None:
            raise ValueError(f"未知供应商: {provider}")
        return AgentModel(
            id=model_id,
            provider=prov.name,
            base_url=prov.base_url,
            api_key=_api_key_for(prov.name),
            context_window=_window_for(model_id),
        )
    # 没传 provider，按 model_id 反查
    for prov in DEFAULT_MODEL_PROVIDERS.values():
        if model_id in prov.models:
            return AgentModel(
                id=model_id,
                provider=prov.name,
                base_url=prov.base_url,
                api_key=_api_key_for(prov.name),
                context_window=_window_for(model_id),
            )
    # 都找不到
    known = ", ".join(DEFAULT_MODEL_PROVIDERS)
    raise ValueError(f"未知模型: {model_id}（已注册供应商: {known}）")


def create_client(model: AgentModel) -> OpenAICompatibleClient:
    """按 AgentModel 构造真实客户端。base_url 必须已设置。"""
    if not model.base_url:
        raise ValueError(f"模型 {model.id} 缺少 base_url，无法创建客户端")
    return OpenAICompatibleClient(base_url=model.base_url, api_key=model.api_key)
