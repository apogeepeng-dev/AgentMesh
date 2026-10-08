"""文档清洗测试。

清洗规则的核心是"跨页频率识别噪声行 + 非对称移除预算"，因此用例集中在三处：
    - 页眉/页脚/水印能否被识别（含页码变化时的数字归一化）
    - 正文能否被保留（不过度清洗）
    - **洗过头时必须降级**——这是曾经把整篇文档删成空字符串的回归防护

两条造数原则（否则测的是假问题）：
    1. **正文逐页实质不同**，且长度按真实手册比例远大于页眉页脚。若正文只差一个页码，
       第 2 级数字归一化会（正确地）把它判成噪声。
    2. 断言用下面这些**精确子串常量**，不要手打近似句子。
"""

from __future__ import annotations

from app.rag.cleaner import (
    clean_pages,
    detect_noise_lines,
    is_page_number,
    normalize_for_frequency,
)

WATERMARK = "4•3•10战略 践行质量领先 Quality leading strategy 坚守质量十条"

# 逐页实质不同的标题与正文（正文长度按真实手册比例，远长于页眉页脚）
_SECTIONS = [
    (
        "供应商申请",
        "供应商须在提交申请时上传营业执照、IATF 16949 体系证书、PPAP 文件包与最近一次的"
        "过程审核报告。采购部门完成资质初筛后流转至质量部门复核，复核不通过的须在系统中"
        "写明具体驳回理由，并通知供应商在十个工作日内补充材料，逾期未补充的申请自动关闭。",
    ),
    (
        "文件审核",
        "文审环节由采购、质量、工艺三方分别确认资料完整性，任一方驳回即退回供应商。"
        "选择免审核的供应商，文审通过后流程从【文审中】直接进入【评审报告总结】，"
        "免审核的供应商等级维持前次认可等级不变，不重新评定等级，但仍需每年复核一次。",
    ),
    (
        "评审总结",
        "评审报告需填写供应商等级建议、存在的风险项与后续跟踪措施。等级评定采用百分制，"
        "得分低于六十分的供应商进入辅导期。评审结论提交后由质量总监审批，审批通过后"
        "供应商状态更新为合格并纳入合格供应商清单，同时同步至采购系统供下单使用。",
    ),
    (
        "年度试验",
        "年度试验计划由实验室依据量产零件台账创建，试验项目通过模板批量导入。计划编辑"
        "阶段可调整测试项目名称、数量与计划开始时间，调整后须重新提交计划审批。未按期"
        "完成的试验项目在月报中列为逾期项并计入实验室绩效，连续两个月逾期须提交说明。",
    ),
    (
        "试验执行",
        "委托单提交后实验室安排排期，测试周期与费用在委托确认时同步告知委托方。试验"
        "过程中若发现样品不符合要求，实验室须在二十四小时内通知委托方并暂停试验，"
        "等待补充样品后再恢复，暂停期间不计入测试周期，也不额外收取费用。",
    ),
    (
        "结果归档",
        "试验完成后须上传试验报告并填写结论，不合格项须发起整改并跟踪至关闭。报告与"
        "原始记录由实验室归档保存，保存期限不少于十年。归档数据可供后续批次追溯与"
        "客户审核调用，任何修改须留痕并记录修改人与修改时间，禁止直接覆盖原始记录。",
    ),
]

# 用于断言"正文被保留"的稳定子串
KEY_PAGE1 = "供应商须在提交申请时上传营业执照"
KEY_PAGE1_ALT = "IATF 16949 体系证书"
KEY_PAGE6 = "试验完成后须上传试验报告"
KEY_PAGE3 = "评审报告需填写供应商等级建议"


def _pages(count: int, *, watermark: bool = True, page_number: bool = True) -> list[str]:
    pages = []
    for index in range(1, count + 1):
        title, body = _SECTIONS[(index - 1) % len(_SECTIONS)]
        lines = []
        if watermark:
            lines.append(WATERMARK)
        lines.append(f"第 {index} 节 {title}")
        lines.append(body)
        if page_number:
            lines.append(f"- {index} -")
        pages.append("\n".join(lines))
    return pages


def test_detect_noise_finds_repeated_watermark() -> None:
    noise = detect_noise_lines(_pages(6))
    key = normalize_for_frequency(WATERMARK, digits=False)

    assert key in noise
    assert noise[key] == 6


def test_detect_noise_ignores_too_few_pages() -> None:
    """页数不足 min_pages 时不判定噪声——样本太少，重复也可能是正常结构。"""
    assert detect_noise_lines(_pages(3)) == {}


def test_detect_noise_keeps_unique_lines_out() -> None:
    noise = detect_noise_lines(_pages(6))

    assert all(KEY_PAGE1 not in pattern for pattern in noise)
    assert all(KEY_PAGE6 not in pattern for pattern in noise)


def test_digit_normalization_option() -> None:
    pages = [f"第 {index} 页 / 共 6 页" for index in range(1, 7)]

    assert detect_noise_lines(pages, normalize_digits=True) != {}
    assert detect_noise_lines(pages, normalize_digits=False) == {}


def test_page_number_forms() -> None:
    for line in ["12", "- 1 -", "— 9 —", "第 3 页", "Page 5", "p.7"]:
        assert is_page_number(line), line

    for line in ["1. 供应商申请", "2024年4月25日", "15 至 25 天", "", "第一节"]:
        assert not is_page_number(line), line


def test_clean_removes_watermark_and_page_numbers() -> None:
    result = clean_pages(_pages(6))

    assert WATERMARK not in result.text
    assert "- 1 -" not in result.text
    assert KEY_PAGE1 in result.text
    assert KEY_PAGE6 in result.text
    assert result.degraded is False


def test_clean_records_removed_lines_with_page_counts() -> None:
    result = clean_pages(_pages(6))

    removed = dict(result.removed_lines)
    assert WATERMARK in removed
    assert removed[WATERMARK] == 6


def test_clean_catches_footer_whose_number_changes() -> None:
    """页脚只差一个数字（第 3 页 / 共 6 页）时，必须靠数字归一化抓住。"""
    pages = []
    for index in range(1, 7):
        title, body = _SECTIONS[index - 1]
        pages.append(f"第 {index} 页 / 共 6 页\n第 {index} 节 {title}\n{body}")

    result = clean_pages(pages)

    assert "共 6 页" not in result.text
    assert KEY_PAGE1_ALT in result.text
    assert result.degraded is False
    assert result.removed_char_ratio < 0.3


def test_identical_footer_across_pages_is_removed_by_level1() -> None:
    pages = []
    for index in range(1, 7):
        _title, body = _SECTIONS[index - 1]
        pages.append(f"此版本生效日期：2024年4月25日\n{body}")

    result = clean_pages(pages)

    assert "此版本生效日期" not in result.text
    assert KEY_PAGE1_ALT in result.text
    assert result.degraded is False


def test_clean_keeps_body_when_no_noise() -> None:
    pages = []
    for index in range(1, 7):
        title, body = _SECTIONS[index - 1]
        pages.append(f"第 {index} 节 {title}\n{body}")

    result = clean_pages(pages)

    assert KEY_PAGE1 in result.text
    assert KEY_PAGE6 in result.text
    assert result.removed_char_ratio == 0.0
    assert result.degraded is False


def test_clean_gives_up_when_identical_lines_dominate() -> None:
    """模板化文档（每页正文逐字相同）时，第 1 级就超预算 → 彻底放弃清洗。"""
    pages = ["本页内容逐字相同\n" + "正文内容" * 20 for _ in range(6)]

    result = clean_pages(pages)

    assert result.degraded is True
    assert "放弃清洗" in result.degraded_reason
    assert "本页内容逐字相同" in result.text
    assert result.removed_char_ratio == 0.0


def test_clean_falls_back_to_level1_when_normalized_cleaning_overshoots() -> None:
    """第 2 级（数字归一化）大面积误判时，应保留第 1 级的成果而不是回退到完全不洗。

    造数要点：每页短行都带页码前缀，逐页不完全相同 → 第 1 级抓不到；
    只有数字归一化后才暴露成同一模式 → 由第 2 级触发预算回退。
    """
    noise_line = "机密文件 请勿外传"
    pages = []
    for page in range(1, 7):
        items = "\n".join(f"P{page} 第 {i} 项要求" for i in range(1, 20))
        pages.append(f"{noise_line}\n{items}")

    result = clean_pages(pages)

    assert result.degraded is True
    assert "回退" in result.degraded_reason
    assert noise_line not in result.text  # 第 1 级的成果被保留
    assert "第 1 项要求" in result.text  # 第 2 级的误判被拦下


def test_clean_handles_empty_input() -> None:
    result = clean_pages([])

    assert result.text == ""
    assert result.removed_char_ratio == 0.0
    assert result.degraded is False


def test_clean_collapses_excess_blank_lines() -> None:
    pages = ["第一段内容\n\n\n\n第二段内容\n\n\n第三段内容"]

    result = clean_pages(pages)

    assert "\n\n\n" not in result.text
    assert "第一段内容" in result.text and "第三段内容" in result.text
