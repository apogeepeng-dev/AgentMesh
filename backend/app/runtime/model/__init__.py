"""模型抽象与供应商。"""

from app.runtime.model.base import AgentModel, ContentPart, ImageContentPart, TextContentPart
from app.runtime.model.client import ModelClient
from app.runtime.model.openai import OpenAICompatibleClient
from app.runtime.model.resolver import create_client, resolve_model

__all__ = [
    "AgentModel",
    "ContentPart",
    "ImageContentPart",
    "ModelClient",
    "OpenAICompatibleClient",
    "TextContentPart",
    "create_client",
    "resolve_model",
]
"""
runtime/model 是整个 Agent 运行时中唯一与 LLM 打交道的层
作用：把“用户想用哪个模型”翻译成“一次真实的 HTTP 请求”，
      再把模型返回的流式 chunk 翻译成上层可消费的统一格式
它向上屏蔽了三件事：
供应商差异：OpenAI、DeepSeek、Qwen、GLM 的差异；
协议差异：流式 vs 非流式、SSE 解析、chunk 拼接；
配置差异：base_url、api_key、环境变量从哪来。
上层 Agent 只需要知道：给我一个 model_id，我还你一个能 stream_chat 的客户端。

1 agent传来model_id,text,image_bytes
2 调用 resolve_model(model_id) 得到 AgentModel（带 base_url/api_key），按 AgentModel 构造真实客户端
3 调用 image_bytes_to_data_url 把图片字节流编码成 base64 data URL(content.py,构造多模态消息)
4 调用 build_multimodal_user_message 把文本和图片 data URL 拼成 OpenAI 多模态消息格式的字典
    结构对应 base.py 里的 ContentPart 定义  message=build_multimodal_user_message(text, [data_url]) 
组装请求：request = {"model": model.id, "messages": [message], "stream": True}
5 调用客户端的 stream_chat 方法发给模型，得到流式响应
  openai.py 继承自 client.py 的 ModelClient 抽象契约
6 把流式响应 chunk 解析成统一格式，再传给上层 Agent
resolver.py->openai.py(继承client.py) 创建agent客户端——>产出chunk流

"""