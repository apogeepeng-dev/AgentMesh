"""Subagent 子系统：主 Agent 按需派生子 Agent。"""

from app.runtime.subagent.runner import SubagentResult, SubagentRunner
from app.runtime.subagent.service import DelegationService
from app.runtime.subagent.specs import (
    DEFAULT_SUBAGENT_SPECS,
    SubagentSpec,
    get_subagent_spec,
)

__all__ = [
    "DEFAULT_SUBAGENT_SPECS",
    "DelegationService",
    "SubagentResult",
    "SubagentRunner",
    "SubagentSpec",
    "get_subagent_spec",
]
