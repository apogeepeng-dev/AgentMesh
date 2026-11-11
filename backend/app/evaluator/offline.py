"""离线模式：用**脚本化模型**驱动真实链路，验证评测框架本身。

为什么需要 offline：真实模型有随机性、要花钱、要等。
如果只有 `--live`，那么"判分器写对了没有"这件事就永远依赖一次昂贵的真实运行。
离线模式用一个"完美执行期望"的假模型跑通 **除模型推理之外的全部链路**
（工具注册与执行、事件流、落库、判分、报告），因此它应当接近 100% 通过；
不通过就说明**框架**有 bug，而不是模型不行。

它的价值是回归保护：以后改 judge/runner 时，离线跑一遍就知道有没有把框架改坏。
"""

from __future__ import annotations

import json
from typing import Any

from app.evaluator.cases import EvalCase
from app.runtime.model.client import ModelClient

#: 工具参数模板（离线脚本要真的能执行，否则工具会报参数错误）
_ARGUMENTS: dict[str, dict[str, Any]] = {
    "current_time": {},
    "knowledge_search": {"query": "离线自测查询"},
    "read_workspace_file": {"path": "demo_note.txt"},
}


def _tool_call(name: str, name_index: int) -> dict[str, Any]:
    return {
        "choices": [
            {
                "index": 0,
                "delta": {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": f"call_{name}_{name_index}",
                            "function": {
                                "name": name,
                                "arguments": json.dumps(_ARGUMENTS.get(name, {})),
                            },
                        }
                    ]
                },
                "finish_reason": "tool_calls",
            }
        ]
    }


def _content(
    text: str,
    finish_reason: str | None = None,
    *,
    usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    chunk: dict[str, Any] = {
        "choices": [
            {"index": 0, "delta": {"content": text}, "finish_reason": finish_reason}
        ]
    }
    if usage is not None:
        # 流式下 usage 只在最后一个 chunk 出现。离线也带上它，
        # 这样指标管道的"prompt/completion 分开统计"能被真实验证到，
        # 而不是永远显示 0。
        chunk["usage"] = usage
    return chunk


def answer_for(case: EvalCase) -> str:
    """给这条用例编一个"满足期望"的答案。

    直接拼 ``must_contain``（以及 ``must_contain_any`` 的第一项），并**避开**
    ``must_not_contain``——离线模式的目的是验证"框架能正确识别通过"，
    答案内容不需要像人写的。
    """
    facts = list(case.expect.must_contain)
    # OR 组：如果已有的事实没覆盖它，补第一个选项（"模型选择了这种说法"）
    if case.expect.must_contain_any:
        joined = "".join(facts).lower()
        if not any(token.lower() in joined for token in case.expect.must_contain_any):
            facts.append(case.expect.must_contain_any[0])
    text = "，".join(facts) if facts else "已完成"
    answer = f"（离线自测）{text}。"
    for forbidden in case.expect.must_not_contain:
        answer = answer.replace(forbidden, "")
    return answer


def scripted_responses(case: EvalCase) -> list[dict[str, Any]]:
    """构造该用例的"完美执行"脚本：先调该调的工具，再给答案。"""
    responses: list[dict[str, Any]] = []

    # 图像链路必须先触发生成动作，否则 operator 不会产出图片
    if "image" in case.requires:
        responses.append(
            _content(
                json.dumps(
                    {"action_type": "generate_image", "inputs": {"prompt": "cyberpunk cat"}}
                )
            )
        )

    for index, tool_name in enumerate(case.expect.must_call_tools):
        responses.append(_tool_call(tool_name, index))

    # usage 挂在**带正文**的那一片上：脚本是"一次调用消费一片"，
    # 若把 usage 放在末尾的空 stop 片，模型答完就结束、那一片永远不会被读到，
    # 指标里 token 就会一直是 0（第一版就这么错了）。
    usage = {"prompt_tokens": 640, "completion_tokens": 96, "total_tokens": 736}
    if "image" in case.requires:
        responses.append(
            _content(
                json.dumps({"action_type": "finished", "answer": answer_for(case)}),
                usage=usage,
            )
        )
    else:
        responses.append(_content(answer_for(case), usage=usage))

    # 末尾补一个 finish_reason，模拟真实流式的收尾分片；顺带带上 usage，
    # 让离线也能验证 token 的 prompt/completion 拆分统计
    responses.append(
        _content(
            "",
            "stop",
            usage={"prompt_tokens": 640, "completion_tokens": 96, "total_tokens": 736},
        )
    )
    return responses


class ScriptedClient(ModelClient):
    """按脚本逐条返回的假客户端。

    实现的是 ``stream_chat``（而不是只实现 ``chat``）——因为产品默认走流式，
    离线模式要覆盖**真实的那条路径**。若只实现 ``chat``，默认的
    ``stream_chat`` 会把非流式响应适配成单个 chunk，而本模块的脚本本身就是
    chunk 形状（含 ``delta``），适配器找不到 ``message`` 就会产出空内容
    （第一版就这么踩了：全部用例被判"答案为空"）。
    """

    supports_streaming = True

    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self._responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    async def stream_chat(self, request: dict[str, Any]):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        if not self._responses:
            # 脚本用尽：给一个收尾，避免把"脚本不够"误判成模型失败
            yield _content("已完成")
            return
        yield self._responses.pop(0)

    async def chat(self, request: dict[str, Any]) -> dict[str, Any]:
        """备用（非流式）：把脚本里的 delta 拼成 message 形状。"""
        if not self._responses:
            return {"choices": [{"message": {"content": "已完成"}, "finish_reason": "stop"}]}
        chunk = self._responses.pop(0)
        choice = (chunk.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}
        message: dict[str, Any] = {"content": delta.get("content") or ""}
        if delta.get("tool_calls"):
            message["tool_calls"] = [
                {
                    "id": call.get("id", ""),
                    "type": "function",
                    "function": call.get("function", {}),
                }
                for call in delta["tool_calls"]
            ]
        return {
            "choices": [{"message": message, "finish_reason": choice.get("finish_reason")}]
        }


def offline_client_factory_factory() -> Any:
    """返回"按用例生成 client"的工厂（供脚本与测试复用）。"""

    def factory_for(case: EvalCase):  # type: ignore[no-untyped-def]
        def build(model: Any) -> ModelClient:
            return ScriptedClient(scripted_responses(case))

        return build

    return factory_for
