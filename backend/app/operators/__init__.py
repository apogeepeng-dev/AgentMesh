"""Operator 实现（对应 PROJECT_PLAN §10）。"""

from app.operators.image import ImageOperator
from app.operators.noop import NoopOperator

__all__ = ["ImageOperator", "NoopOperator"]
