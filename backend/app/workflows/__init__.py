"""LangGraph 多 Agent 编排层（对应 PROJECT_PLAN §6）。

只负责把多个 Runtime Agent 编排成图；节点内部一律调用 Runtime Agent，
LangGraph 不触碰"单 Agent 如何循环"。
"""
