"""Token / Cost 统计（对应 PROJECT_PLAN §14.2）。"""

from __future__ import annotations

# 每 1M tokens 的单价（美元，示例值，input/output）。可配置。
DEFAULT_PRICES: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.14, 0.28),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o": (2.5, 10.0),
    "qwen-vl-max": (0.8, 2.0),
}


class CostCalculator:
    """按模型单价表计算一次调用的成本。"""

    def __init__(self, prices: dict[str, tuple[float, float]] | None = None) -> None:
        self._prices = prices or DEFAULT_PRICES

    def cost(self, model_id: str, prompt_tokens: int, completion_tokens: int) -> float:
        """返回本次调用的成本（美元）。未知模型返回 0。"""
        input_price, output_price = self._prices.get(model_id, (0.0, 0.0))
        return (prompt_tokens / 1e6) * input_price + (completion_tokens / 1e6) * output_price
