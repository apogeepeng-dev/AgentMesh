"""内置工具（对应 PROJECT_PLAN §9.2 / §15 敏感操作）。

只放三个：一个安全的、两个有真实副作用的。**写文件那条刻意标了
``requires_approval=True``**——HITL 需要一个真实的高危动作才能被演示和测试，
否则"审批流程"永远只是 PPT。

安全边界：
- 所有文件操作都被限制在 ``workspace`` 目录内（路径穿越直接拒绝）；
- 写操作需要人工审批；
- 不提供执行任意 shell 命令的能力（那是沙箱的事，不该长在产品进程里）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from app.runtime.tool.base import Tool

#: 默认工作区：backend/artifacts/workspace（artifacts 已在 .gitignore 里）
DEFAULT_WORKSPACE = Path(__file__).resolve().parents[2] / "artifacts" / "workspace"

#: 单次写入上限，避免模型往工作区灌几百 MB
MAX_WRITE_BYTES = 256 * 1024


def _resolve_within(workspace: Path, relative: str) -> Path:
    """把相对路径解析到工作区内；越界抛错（防路径穿越）。"""
    workspace_root = workspace.resolve()
    target = (workspace_root / relative).resolve()
    if target != workspace_root and workspace_root not in target.parents:
        raise ValueError(f"路径越界（只允许工作区内）: {relative}")
    return target


def build_builtin_tools(workspace: Path | None = None) -> list[Tool]:
    """构建内置工具集。"""
    root = (workspace or DEFAULT_WORKSPACE).resolve()
    root.mkdir(parents=True, exist_ok=True)

    async def current_time() -> str:
        """当前时间（UTC + 本地偏移），安全工具。"""
        now = datetime.now(UTC).astimezone()
        return now.isoformat(timespec="seconds")

    async def read_workspace_file(path: str) -> str:
        """读取工作区内的文件。"""
        target = _resolve_within(root, path)
        if not target.exists():
            raise FileNotFoundError(f"文件不存在: {path}")
        return target.read_text(encoding="utf-8", errors="replace")

    async def write_workspace_file(path: str, content: str) -> str:
        """在工作区内写文件（高危：会产生持久副作用，需人工审批）。"""
        data = content or ""
        if len(data.encode("utf-8")) > MAX_WRITE_BYTES:
            raise ValueError(f"内容过大（上限 {MAX_WRITE_BYTES} 字节）")
        target = _resolve_within(root, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data, encoding="utf-8")
        return f"已写入 {path}（{len(data.encode('utf-8'))} 字节）"

    return [
        Tool(
            name="current_time",
            description="获取当前时间",
            parameters={"type": "object", "properties": {}},
            function=current_time,
        ),
        Tool(
            name="read_workspace_file",
            description="读取工作区内的文件内容",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string", "description": "工作区内的相对路径"}},
                "required": ["path"],
            },
            function=read_workspace_file,
        ),
        Tool(
            name="write_workspace_file",
            description=(
                "在工作区内写入文件。**高危操作**：会持久化改动磁盘内容，需要人工审批后才能执行。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "工作区内的相对路径"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            function=write_workspace_file,
            # ★ 高危标记：这是整条 HITL 链路的触发条件
            requires_approval=True,
        ),
    ]


def workspace_path(workspace: Path | None = None) -> Path:
    """工作区路径（供脚本/测试确认写到了哪）。"""
    return (workspace or DEFAULT_WORKSPACE).resolve()
