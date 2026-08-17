"""上下文工程（对应 tarko `context-engineer.ts` + `compress-image.ts`）。

两件事：
1. 展开 ``@file:path`` / ``@dir:path`` 引用，让 Agent 能读取本地文件（带路径穿越防护）。
2. 把截图压缩为 webp，降低发给模型的 token 成本。
"""

from __future__ import annotations

import io
import re
from pathlib import Path

from PIL import Image

# @file:path / @dir:path 引用（路径暂不支持空格，后续可扩展引号包裹）
_REFERENCE_PATTERN = re.compile(r"@(file|dir):(\S+)")

_DEFAULT_MAX_FILE_CHARS = 2000


def compress_image_to_webp(
    image_bytes: bytes,
    max_width: int = 1280,
    quality: int = 80,
) -> bytes:
    """把图片（png/jpg 等）压缩为 webp 并限制宽度，返回 webp 字节。"""
    with Image.open(io.BytesIO(image_bytes)) as img_file:
        img: Image.Image = img_file.convert("RGB")
        if img.width > max_width:
            ratio = max_width / img.width
            img = img.resize((max_width, int(img.height * ratio)))
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=quality)
        return buf.getvalue()


class ContextEngineer:
    """把用户输入里的文件/目录引用展开成内容。"""

    def __init__(
        self, workspace_dir: str | Path, max_file_chars: int = _DEFAULT_MAX_FILE_CHARS
    ) -> None:
        self.workspace_dir = Path(workspace_dir).resolve()
        self.max_file_chars = max_file_chars

    def expand_references(self, text: str) -> str:
        """展开文本中所有的 @file:path / @dir:path 引用。"""
        return _REFERENCE_PATTERN.sub(self._replace, text)

    def _replace(self, match: re.Match[str]) -> str:
        kind = match.group(1)
        raw_path = match.group(2)
        path = self._safe_resolve(raw_path)
        if path is None:
            return f"[拒绝访问：{raw_path} 超出工作区]"
        if kind == "file":
            return self._read_file(path)
        return self._read_dir(path)

    def _safe_resolve(self, raw_path: str) -> Path | None:
        """解析路径并做穿越防护：结果必须位于 workspace_dir 内。"""
        candidate = (self.workspace_dir / raw_path).resolve()
        return candidate if candidate.is_relative_to(self.workspace_dir) else None

    def _read_file(self, path: Path) -> str:
        if not path.is_file():
            return f"[文件不存在：{path}]"
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"[读取失败：{exc}]"
        if len(content) > self.max_file_chars:
            return content[: self.max_file_chars] + f"\n...（已截断，共 {len(content)} 字符）"
        return content

    def _read_dir(self, path: Path) -> str:
        if not path.is_dir():
            return f"[目录不存在：{path}]"
        entries = sorted(path.iterdir(), key=lambda p: p.name)
        lines = [f"{e.name}/" if e.is_dir() else e.name for e in entries]
        return "[目录内容]\n" + "\n".join(lines)
