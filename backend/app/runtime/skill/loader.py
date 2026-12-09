"""Skill 加载：从 ``skills/<name>/SKILL.md`` 读取指令包。

设计对标 Claude Code 的 Skills：

1. **渐进式披露**：system prompt 里只放 ``name + description`` 的目录，
   完整指令由模型在需要时调用 ``load_skill`` 工具取回；
2. **可声明工具**：``allowed-tools`` 指定该 skill 需要哪些工具，装载时
   把这些工具挂进当前 Agent 的 ToolManager；
3. **文件即契约**：SKILL.md 顶部用 YAML frontmatter 描述元数据，正文就是
   给模型看的指令。新增 skill 不需要改 Python。

与 Claude Code 的差异：这里没有插件市场/安装流程，只做本地目录发现；
但目录结构和 frontmatter 语义保持兼容，后续要加远程分发不需要改运行时。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


@dataclass(frozen=True)
class Skill:
    """一个可装载的 skill。"""

    name: str
    description: str
    instructions: str
    allowed_tools: tuple[str, ...] = ()
    path: Path | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_path(cls, path: Path) -> Skill:
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        name = str(meta.get("name") or path.parent.name).strip()
        if not _NAME_RE.match(name):
            raise ValueError(
                f"Skill 名不合法: {name!r}（只允许小写字母、数字、连字符，最长 64）"
            )
        description = str(meta.get("description") or "").strip()
        if not description:
            # 没写 description 时用正文第一行兜底，保证目录里能看出它是干什么的
            description = next(
                (line.strip() for line in body.splitlines() if line.strip()), name
            )
        allowed = _as_str_tuple(
            meta.get("allowed-tools") or meta.get("allowed_tools") or meta.get("tools")
        )
        return cls(
            name=name,
            description=description,
            instructions=body.strip(),
            allowed_tools=allowed,
            path=path,
            metadata={k: v for k, v in meta.items() if k not in {"name", "description"}},
        )


def _parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """解析 YAML frontmatter；没有 frontmatter 时返回空元数据 + 全文。"""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    import yaml  # type: ignore[import-untyped]

    raw = yaml.safe_load(match.group(1)) or {}
    if not isinstance(raw, dict):
        raise ValueError("SKILL.md frontmatter 必须是 YAML 对象")
    return {str(k): v for k, v in raw.items()}, text[match.end() :]


def _as_str_tuple(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        # 支持 "a, b" 这种写法；单个工具名也走这里
        return tuple(item.strip() for item in value.split(",") if item.strip())
    if isinstance(value, (list, tuple, set)):
        return tuple(str(item).strip() for item in value if str(item).strip())
    raise ValueError(f"allowed-tools 必须是字符串或列表: {value!r}")


class SkillCatalog:
    """一个目录下全部 skill 的只读目录。"""

    def __init__(self, skills: list[Skill] | None = None, *, root: Path | None = None) -> None:
        self._skills: dict[str, Skill] = {}
        for skill in skills or []:
            if skill.name in self._skills:
                raise ValueError(f"Skill 名重复: {skill.name}")
            self._skills[skill.name] = skill
        self.root = root

    @classmethod  # 解析目录与 frontmatter
    def from_directory(cls, root: str | Path) -> SkillCatalog:
        """扫描 ``root/*/SKILL.md``（也兼容小写 ``skill.md``）。"""
        root_path = Path(root).resolve()
        if not root_path.exists() or not root_path.is_dir():
            return cls([], root=root_path)

        skills: list[Skill] = []
        for directory in sorted(root_path.iterdir(), key=lambda p: p.name):
            if not directory.is_dir():
                continue
            skill_file = directory / "SKILL.md"
            if not skill_file.is_file():
                skill_file = directory / "skill.md"
            if not skill_file.is_file():
                continue
            resolved = skill_file.resolve()
            # 路径穿越/符号链接防护：SKILL.md 必须真的位于 skills 根目录内
            if not resolved.is_relative_to(root_path):
                continue
            skills.append(Skill.from_path(resolved))
        return cls(skills, root=root_path)

    def __len__(self) -> int:
        return len(self._skills)

    def __bool__(self) -> bool:
        return bool(self._skills)

    def get(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def all(self) -> list[Skill]:
        return sorted(self._skills.values(), key=lambda skill: skill.name)

    def catalog_text(self) -> str:
        """注入 system prompt 的短目录（只含 name + description）。"""
        if not self._skills:
            return ""
        lines = [
            "",
            "## Available Skills",
            "Skills are reusable instruction packs. When a skill matches the user's "
            "request, call `load_skill` with its name first; the tool returns the full "
            "instructions and activates the skill's tools.",
        ]
        for skill in self.all():
            lines.append(f"- `{skill.name}`: {skill.description}")
        return "\n".join(lines)
