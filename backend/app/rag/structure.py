"""结构解析：从抽取的页面文本里恢复章节结构（对应 ITERATIONS 主题 1 的结构化切块）。

**多信号融合，每个信号都有真实文档的实测依据**：

    信号 A｜目录标题词典（最可靠）
        LIMS 手册是传统点线目录（20 条"标题……页码"）；NIO ESG 报告的目录页把
        标题与页码**分成两块**输出（先 79 行标题、再一堆 02/03/04），页码无法配对，
        **但标题列表本身完整**——做词典足够。且 NIO 的正文标题恰好全是
        "页面首行 ∧ 出现在目录中"（关于本报告 / 来自李斌的一封信 / 执行摘要 …）。

    信号 B｜编号正则（补充目录未覆盖的小节）
        必须收紧：未收紧时实测有 224 处误报——"2025 年环境、社会及公司治理报告"、
        "8.8 台 / 次，同比提升 115%"、"2020  -  -" 都被当成了标题。
        另外 NIO 的一级章节写作 "4用户与社区"（编号后**没有**空格），必须兼容。

    信号 C｜版式（精度最低，兜底）
        独占一行、短、不含句末标点、前后是长段落。用于抓 NIO"执行摘要"里的
        分点小标题（如"推动低碳发展与生态保护"），这类标题既不在目录里也无编号。

**识别不出来时不硬凑**：返回低置信度，让上层降级为按页切块，并在 chunk 元数据里
标注 ``section_source="fallback"``——"知道自己没识别出来"是可度量的，
比假装成功更可靠。

**职责边界（踩过的坑）**：本模块**不做页脚过滤**。我一开始加了个"长行 + 空格少 → 页脚"
的启发式，结果把中文正文整段吃掉了（中文本来就不用空格，实测 65 字的正文行
`len>60 且 空格≤4` 完全命中），导致 6 个标题只切出 2 个 section。
页脚是 cleaner 的职责——按跨页频率识别（实测有效，某手册移除 21.2%）。
同一个问题在两处解决，只会互相伤害。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.evaluator.retrieval_cases import normalize

# 目录页标识（**必须只看页首**：NIO 每页页脚都含"目录"二字，
# 用全页搜索会把正文页全判成目录页）
_TOC_WORD = re.compile(r"^目\s*录$|^CONTENTS$", re.IGNORECASE)
_TOC_LOOKAHEAD_LINES = 3
_MIN_DOT_LEADER_ENTRIES = 3
# 点线目录条目："标题 ........ 12"
_DOT_LEADER_ENTRY = re.compile(r"^(?P<title>.+?)[\s.．·…]{4,}\s*(?P<page>\d{1,3})\s*$")
# 编号："3.2 延迟交付" / "4用户与社区" / "1.1.2 密码忘记如何处理"
_NUMBERED = re.compile(r"^(?P<num>\d+(?:\.\d+){0,3})\s*[、.．]?\s*(?P<title>\S.{0,28})$")
# 中文编号："第一章" "（一）" "一、"
_CN_NUMBERED = re.compile(r"^(?:第[一二三四五六七八九十]+[章节条]|[（(][一二三四五六七八九十]+[）)]"
                          r"|[一二三四五六七八九十]+[、.])\s*(?P<title>\S.{0,28})$")

# 标题行里不该出现的东西（用来杀误报）
_BAD_IN_TITLE = re.compile(r"[。！？；：!?;:]|★|%|％|/|\\|——|\d\s*[-~]\s*\d")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_LATIN = re.compile(r"[A-Za-z]")
_SENTENCE_END = "。！？；：!?;:"
_LONG_LINE = 40  # 超过这个长度基本是正文
_MAX_TITLE_CHARS = 30
_MIN_HEADINGS = 3


@dataclass(frozen=True)
class Line:
    """带页码的一行文本。"""

    page: int
    text: str


@dataclass(frozen=True)
class Heading:
    """识别出的一个标题。"""

    level: int
    number: str
    title: str
    text: str
    page: int
    line_index: int
    source: str  # toc | numbering | layout
    script: str = "neutral"  # cjk | latin | neutral


@dataclass(frozen=True)
class Section:
    """两个标题之间的正文区间。"""

    heading: Heading
    section_path: list[str]
    lines: list[Line]
    lang: str = "neutral"

    @property
    def section(self) -> str:
        return self.heading.text

    @property
    def parent_section(self) -> str:
        return self.section_path[-2] if len(self.section_path) >= 2 else ""


@dataclass(frozen=True)
class StructureResult:
    """结构解析结果。

    ``strategy`` / ``confidence`` 用于让上层决定是否降级：
    识别到的标题太少（或一个都没有）时不应假装成功。
    """

    sections: list[Section]
    headings: list[Heading]
    toc_titles: list[str] = field(default_factory=list)
    strategy: str = "fallback"
    confidence: float = 0.0

    @property
    def usable(self) -> bool:
        return self.strategy != "fallback" and len(self.headings) >= _MIN_HEADINGS


def to_lines(pages: list[str]) -> list[Line]:
    """把页面文本摊平成带页码的行序列（去空行）。"""
    lines: list[Line] = []
    for page_no, page_text in enumerate(pages, start=1):
        for raw in page_text.splitlines():
            stripped = raw.strip()
            if stripped:
                lines.append(Line(page=page_no, text=stripped))
    return lines


def is_heading_like(line: str) -> bool:
    """版式层面像标题：短、不含句末标点、不是纯数字、不是页脚导航。"""
    text = line.strip()
    if not text or len(text) > _MAX_TITLE_CHARS:
        return False
    if text.isdigit():
        return False
    if text[-1] in _SENTENCE_END:
        return False
    return not _BAD_IN_TITLE.search(text)


def is_toc_page(page_text: str) -> bool:
    """判断某页是否为目录页。

    判据（两者取或）：
        - **页首**（前 3 个非空行）出现独立的"目录"/"CONTENTS"；
        - 该页有 ≥3 条点线目录条目。
    刻意不做全页搜索：NIO 每页页脚都含"目录"二字，全页搜索会把正文页误判成目录页，
    进而把正文标题从词典里污染掉。
    """
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    if not lines:
        return False
    if any(_TOC_WORD.match(ln) for ln in lines[:_TOC_LOOKAHEAD_LINES]):
        return True
    dotted = sum(1 for ln in lines if _DOT_LEADER_ENTRY.match(ln))
    return dotted >= _MIN_DOT_LEADER_ENTRIES


def extract_toc_titles(pages: list[str]) -> list[str]:
    """从目录页提取标题词典。

    同时支持两种排版：
        - 点线目录（LIMS）：``标题 .......... 12`` → 取标题部分；
        - 分块目录（NIO）：标题与页码分成两块 → 只收"像标题"的短行，页码行被过滤掉。
    """
    titles: list[str] = []
    seen: set[str] = set()
    for page_text in pages[:12]:  # 目录一般在前若干页
        if not is_toc_page(page_text):
            continue
        for raw in page_text.splitlines():
            text = raw.strip()
            if not text:
                continue
            entry = _DOT_LEADER_ENTRY.match(text)
            if entry:
                candidate = entry.group("title").strip()
            elif is_heading_like(text):
                candidate = text
            else:
                continue
            key = normalize(candidate)
            if len(key) < 2 or key in seen:
                continue
            seen.add(key)
            titles.append(candidate)
    return titles


def parse_numbering(line: str) -> tuple[str, int, str] | None:
    """解析编号，返回 (编号, 层级, 标题)；不像编号标题则返回 None。

    收紧要点：排除 4 位数字开头的年份、标题里带标点/百分号/区间/斜杠的行。
    """
    text = line.strip()
    if not text or len(text) > _MAX_TITLE_CHARS:
        return None
    if _BAD_IN_TITLE.search(text):
        return None

    match = _NUMBERED.match(text)
    if match:
        num = match.group("num")
        head = num.split(".")[0]
        # 年份（2025）与超过 4 段的编号都不是章节号
        if len(head) == 4 and head.isdigit():
            return None
        if num.count(".") > 3:
            return None
        title = match.group("title").strip("、.． ")
        if not title or title.isdigit():
            return None
        return num, num.count(".") + 1, title

    match = _CN_NUMBERED.match(text)
    if match:
        title = match.group("title").strip()
        if not title:
            return None
        prefix = text[: len(text) - len(match.group("title"))].strip()
        return prefix, 1, title
    return None


def _first_line_indexes(lines: list[Line]) -> set[int]:
    """返回"每页第一行"在行序列中的下标。

    版式信号的强约束：实测 NIO ESG 报告的正文标题**全部是页面第一行**
    （关于本报告 / 来自李斌的一封信 / 执行摘要 / 可持续发展相关荣誉 …），
    而误报（人名"沈峰 曲玉"、页脚残留、图表标题"图 1"）都出现在页面中部。
    """
    firsts: set[int] = set()
    seen_pages: set[int] = set()
    for index, line in enumerate(lines):
        if line.page not in seen_pages:
            seen_pages.add(line.page)
            firsts.add(index)
    return firsts


def _is_layout_heading(lines: list[Line], index: int, firsts: set[int]) -> bool:
    """版式信号：**页面第一行的**独占短行，且后面紧跟长正文。"""
    if index not in firsts:
        return False
    text = lines[index].text
    if not is_heading_like(text) or len(text) > 20:
        return False
    next_long = index + 1 < len(lines) and len(lines[index + 1].text) >= _LONG_LINE
    return next_long


def detect_headings(pages: list[str]) -> StructureResult:
    """识别标题并切出章节区间。

    **目录页本身不参与标题检测**（否则目录里的标题行会把正文标题"挤掉"，
    实测表现为大量空章节）。目录页只用于构建标题词典。
    """
    lines = to_lines(pages)
    firsts = _first_line_indexes(lines)
    toc_page_nos = {i for i, text in enumerate(pages, start=1) if is_toc_page(text)}
    toc_titles = extract_toc_titles(pages)
    toc_set = {normalize(t) for t in toc_titles}

    headings: list[Heading] = []
    for index, line in enumerate(lines):
        if line.page in toc_page_nos:
            continue
        key = normalize(line.text)
        numbering = parse_numbering(line.text)

        if key in toc_set and len(key) >= 2:
            number, level, title = numbering if numbering else ("", 1, line.text)
            source = "toc"
        elif numbering:
            number, level, title = numbering
            source = "numbering"
        elif _is_layout_heading(lines, index, firsts):
            number, level, title = "", 3, line.text
            source = "layout"
        else:
            continue

        headings.append(
            Heading(
                level=level,
                number=number,
                title=title,
                text=line.text,
                page=line.page,
                line_index=index,
                source=source,
                script=detect_script(line.text),
            )
        )

    sections = _build_sections(lines, headings)

    toc_hits = sum(1 for h in headings if h.source == "toc")
    if len(headings) < _MIN_HEADINGS:
        strategy, confidence = "fallback", 0.0
    elif toc_hits >= _MIN_HEADINGS:
        strategy, confidence = "toc", 0.9
    elif any(h.source == "numbering" for h in headings):
        strategy, confidence = "numbering", 0.6
    else:
        strategy, confidence = "layout", 0.3

    return StructureResult(
        sections=sections,
        headings=headings,
        toc_titles=toc_titles,
        strategy=strategy,
        confidence=confidence,
    )


def detect_script(text: str) -> str:
    """判断文本属于哪种字符脚本（``cjk`` / ``latin`` / ``neutral``）。

    用途：中英对照文档（如《吉利供应商行为准则》）里中文与英文**各自有编号体系**，
    若不区分就会把英文小节挂到中文章节下（实测出现 `6. Working Hours >
    ⚫ Health and Safety` 这种错乱）。按脚本分轨后跨语言不再建立父子关系。
    """
    cjk = len(_CJK.findall(text))
    latin = len(_LATIN.findall(text))
    if cjk == 0 and latin == 0:
        return "neutral"
    return "cjk" if cjk >= latin else "latin"


def _compatible(parent: Heading, child: Heading) -> bool:
    """判断 ``child`` 能否挂在 ``parent`` 之下。

    三条约束（每条都对应一次实测踩坑）：
        1. 层级必须更浅；
        2. **编号命名空间一致**：子编号必须是父编号的后代（``1.1`` 可挂 ``1``，
           但 ``1.4`` 不能挂 ``循环经济``）——修复 NIO 报告里
           `循环经济 > 1.4 重要性议题分析` 这类父子错乱；
        3. **脚本一致**：中英不互相嵌套——修复中英对照文档的层级错乱。
    """
    if parent.level >= child.level:
        return False
    if child.number and not parent.number:
        return False
    if child.number and parent.number:
        if not (child.number == parent.number or child.number.startswith(parent.number + ".")):
            return False
    if parent.script != child.script and "neutral" not in (parent.script, child.script):
        return False
    return True


def _build_sections(lines: list[Line], headings: list[Heading]) -> list[Section]:
    """按标题把行序列切成章节区间，并维护层级路径栈。"""
    if not headings:
        return []

    sections: list[Section] = []
    stack: list[Heading] = []

    for position, heading in enumerate(headings):
        while stack and not _compatible(stack[-1], heading):
            stack.pop()
        stack.append(heading)
        path = [h.text for h in stack]

        start = heading.line_index + 1
        end = headings[position + 1].line_index if position + 1 < len(headings) else len(lines)
        body = lines[start:end]

        sections.append(
            Section(heading=heading, section_path=path, lines=body, lang=heading.script)
        )

    # 丢弃完全空白的章节（只有标题没有正文，常见于"父标题紧跟子标题"）
    return [s for s in sections if s.lines]
