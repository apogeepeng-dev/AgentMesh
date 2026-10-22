"""模型抽象与内容片段（对应 tarko `model-provider` + OpenAI 兼容协议）。

用 Pydantic 模型把模型配置和消息内容结构化，让上层 Agent 可以面向强类型对象编程，而不是裸字典。

关键边界：Agent 只调用 OpenAI 兼容的 `chat.completions.create`（含 stream），
图片用 `data:image/...;base64` 内联。换模型 = 换 `base_url` + `model_id`。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# 为什么用 Pydantic 而不是裸 dict？
#   类型安全：拼错字段名、传错类型会立刻报错，而不是运行时才发现。
#   自动校验：Literal["text"] 保证 type 只能是 "text"，防止非法值。
#   序列化方便：.model_dump() 直接转成 dict，发给 API。
#   IDE 友好：字段补全、类型提示、跳转定义。
#   文档自解释：字段类型和默认值就是最好的文档。
#
# 注意：本文件及全仓库的 `from __future__ import annotations` 必须是第一条语句
# （前面只允许 docstring 与注释）。学习笔记请写成 `#` 注释——写成裸 `"""..."""`
# 字符串会占掉这个位置并触发 SyntaxError: from __future__ imports must occur
# at the beginning of the file，且它本身只是无人读取的死代码。


class AgentModel(BaseModel):
    """一个具体的模型配置（对应 tarko `AgentModel`）。"""

    id: str
    provider: str
    base_url: str | None = None
    api_key: str | None = None
    display_name: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    #: 上下文窗口（token）。用于上下文预算与裁剪。
    #: 未声明时按 ``token_budget.DEFAULT_CONTEXT_WINDOW`` 保守处理——
    #: 宁可多裁一点，也不要撞上游的 ``context_length_exceeded``（那会让整个任务失败）。
    context_window: int | None = None


# ---- 多模态内容片段 ----
class TextContentPart(BaseModel):
    """文本内容片段。"""

    type: Literal["text"] = "text"
    text: str


class ImageUrl(BaseModel):
    """图片 URL（data URL）。"""

    url: str  # data:image/...;base64,...


class ImageContentPart(BaseModel):
    """图片内容片段。"""

    type: Literal["image_url"] = "image_url"
    image_url: ImageUrl


# 一条消息的 content 可以是纯文本或内容片段列表
ContentPart = TextContentPart | ImageContentPart

# OpenAI 的 message 结构：
# {
#   "role": "user",
#   "content": [
#     {"type": "text", "text": "这张图里有什么？"},
#     {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
#   ]
# }
# 对应到本文件：
#   ContentPart        = 上面列表里的每个元素
#   TextContentPart    = 文本元素
#   ImageContentPart   = 图片元素
#   ImageUrl           = image_url 字段的值
# 所以本文件是 OpenAI 多模态消息协议的 Python 类型化表达。


# ---------------- 模型能力矩阵 ----------------
#
# 为什么需要它：**纯文本模型收到 image_url 内容块会被上游 400 拒绝**
# （项目真实踩过，见 ITERATIONS 回��条目）。而在多智能体编排里，
# "评审 agent 看生成图"天然会给模型塞图片——于是必须能判断"这个模型看不看得懂图"。
#
# 这比"发送前先试一次、失败再降级"可靠：试错要付一次真实请求的代价，
# 而且 400 的报错信息在不同供应商间并不统一。
# 代价是需要维护这张表——但它是**能力声明**，本来就该显式。

#: 已知支持图像输入的模型（OpenAI 兼容协议下的多模态模型）
VISION_CAPABLE_MODELS: frozenset[str] = frozenset(
    {
        "gpt-4o",
        "gpt-4o-mini",
        "qwen-vl-max",
        "qwen-vl-plus",
        "glm-4v",
        "glm-4v-plus",
        "deepseek-vl2",
    }
)


def model_supports_vision(model_id: str) -> bool:
    """该模型是否支持图像输入。

    保守默认：**不在白名单里就当作不支持**。宁可让评审走像素启发式（零成本、
    确定性），也不要给纯文本模型发图片、换一个 400 让整个任务失败。
    新增多模态模型时把它加进白名单即可。
    """
    return model_id.lower() in VISION_CAPABLE_MODELS

