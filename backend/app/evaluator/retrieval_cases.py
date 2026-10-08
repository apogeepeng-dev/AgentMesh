"""检索评测数据集：汽车供应链语料 + 标注查询（对应 ITERATIONS 主题 5）。

为什么单独建文件而不用 ``cases.py``：
    ``cases.py`` 是**端到端 Agent 用例**（goal → 需要真实模型 → 有成本与随机性）；
    本文件是**检索用例**（query → 标注片段 → 不需要模型 → 可反复跑）。
    两者评测对象、运行成本、失败模式都不同，混在一起会让 ``load_cases()`` 的语义含糊。

标注方式（关键设计决策）：
    标注的是**原文片段（quote）**，不是 chunk id。
    chunk id 依赖分块参数（chunk_size / overlap），一旦调整分块策略（例如从定长切块
    改为结构感知切块），按 chunk id 标注的数据集就会整体失效；按 quote 标注则与
    分块策略解耦——检索结果只要**覆盖**该 quote 即算命中。

数据性质：
    语料为**合成**的汽车供应链业务文本（采购/交付/库存/物流/成本/质量/变更/计划），
    非任何真实企业文档；查询为人工编写并逐一标注，规模刻意保持小（20 条），
    以保证标注质量可人工复核。
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class CorpusDoc:
    """一篇语料文档。

    ``source`` / ``page_count`` / ``pages`` 供**真实语料**使用（合成语料留空）：
    引用溯源需要知道内容来自哪个文件、哪一页，而 ``text`` 拼接后已丢失页边界。
    """

    id: str
    title: str
    text: str
    source: str = ""
    page_count: int = 0
    pages: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievalCase:
    """一条检索评测用例。

    ``relevant_quotes`` 是**唯一的相关性真值**：只要某条检索结果覆盖其中任一 quote，
    该结果即判为与本次查询相关。
    """

    id: str
    category: str
    query: str
    relevant_quotes: list[str] = field(default_factory=list)
    note: str = ""


# ---------------------------------------------------------------------------
# 语料（合成数据，覆盖汽车供应链 8 个业务域）
# ---------------------------------------------------------------------------

CORPUS: list[CorpusDoc] = [
    CorpusDoc(
        id="doc-01",
        title="采购与供应商准入",
        text=(
            "供应商准入必须完成资质审核：营业执照、IATF 16949 体系证书、PPAP 文件包。"
            "潜在供应商须通过现场审核（VDA 6.3 过程审核）后进入合格供应商清单（AVL）。"
            "单一来源物料的二级供应商变更，须由采购总监与质量部共同批准，"
            "并重新提交 PPAP 等级 3 文件。"
            "新增供应商的报价须包含含税单价、最小起订量（MOQ）、付款账期与物流交付方式。"
        ),
    ),
    CorpusDoc(
        id="doc-02",
        title="交付与考核",
        text=(
            "客户订单交付考核以 OTD（On-Time Delivery，准时交付率）为核心指标，"
            "按月统计，目标值不低于 98%。"
            "承诺交期由 ATP（可承诺量）与 CTP（可承诺能力）共同决定："
            "成品与半成品可用库存可直接承诺，"
            "产能约束需经计划部门确认。延期交付须在承诺交期前 5 个工作日发出预警，"
            "未按期预警的订单计入交付事故。紧急插单须由销售、计划、生产三方会签。"
        ),
    ),
    CorpusDoc(
        id="doc-03",
        title="库存管理",
        text=(
            "库存健康度以 DOS（Days of Supply，供应天数）衡量，成品 DOS 目标区间为 15 至 25 天。"
            "安全库存按需求波动与采购提前期计算，提前期每增加 1 周，安全库存上浮 10%。"
            "超过 180 天未发生领用的物料判定为呆滞库存，须纳入月度处置清单。"
            "库存周转率按月核算，低于目标值 5% 时触发库存复盘会议。"
        ),
    ),
    CorpusDoc(
        id="doc-04",
        title="物流与关务",
        text=(
            "循环取货（Milk-run）路线每周三固定执行，覆盖 5 家一级供应商。"
            "JIT 与 JIS 排序供货的标准箱标签必须包含物料号、批次号、数量与排序序号。"
            "进口报关须提供装箱单、发票、提单与原产地证（COO），四单信息不一致时不得申报。"
            "紧急空运需采购总监审批，单次运费超过 5 万元人民币须报财务总监备案。"
        ),
    ),
    CorpusDoc(
        id="doc-05",
        title="成本管理",
        text=(
            "采购价格差异（PPV）按月归因，拆分为价差、量差、汇率差与运费差四部分。"
            "原材料价格联动条款适用于铜、铝、钢材三类物料，价格波动超过 5% 时启动重新议价。"
            "模具与专用检具的摊销周期为 36 个月，提前终止合作须一次性结清未摊销余额。"
            "总落地成本（Landed Cost）包含采购价、运费、关税、保险与仓储费用。"
        ),
    ),
    CorpusDoc(
        id="doc-06",
        title="质量与问题解决",
        text=(
            "批量质量问题须在 24 小时内提交临时遏制措施，并在 10 个工作日内提交 8D 报告。"
            "客户退回件须完成批次追溯，追溯范围覆盖原材料批次、生产工单、检验记录与发运记录。"
            "重复发生的同类问题升级为 TOP 问题，由质量总监牵头整改。"
            "供应商质量绩效按 PPM（百万件不良率）季度评分，低于 80 分的供应商进入辅导阶段。"
        ),
    ),
    CorpusDoc(
        id="doc-07",
        title="工程变更",
        text=(
            "工程变更（ECN）须经变更评审委员会批准，评审成员包含研发、工艺、质量、采购与计划。"
            "ECN 生效前须完成旧件库存清理方案与切换时间点确认，避免断点造成停线。"
            "涉及安全件与法规件的变更须重新进行 PPAP 与型式试验。"
            "变更实施后 30 天内须跟踪首批交付质量数据。"
        ),
    ),
    CorpusDoc(
        id="doc-08",
        title="计划与主数据",
        text=(
            "主生产计划（MPS）由需求预测与客户订单共同驱动，MRP 运算每周一与每周四各执行一次。"
            "物料主数据中的采购提前期、最小起订量与安全库存字段的修改须经计划部门审批。"
            "BOM 层级变更须同步更新替代料组，替代料组中必须标注替代优先级与互换性等级。"
        ),
    ),
    CorpusDoc(
        id="doc-09",
        title="需求预测与 S&OP",
        text=(
            "销售与运营计划（S&OP）每月召开一次，由需求评审、供应评审与财务对齐三段组成。"
            "需求预测采用滚动 12 周加权平均，近 4 周权重为 0.5。"
            "预测准确率以 MAPE 衡量，目标值不高于 15%，连续两个月超过 25% 时触发预测模型复盘。"
            "新品爬坡阶段的预测偏差允许放宽至 30%，量产 6 个月后并入常规考核口径。"
        ),
    ),
    CorpusDoc(
        id="doc-10",
        title="供应商风险管理",
        text=(
            "供应商风险按财务健康度、地域集中度、单一来源占比与产能弹性四个维度季度评估，"
            "综合得分低于 60 分列为高风险供应商。"
            "单一来源物料必须建立备选供应商清单，备选供应商须在 12 个月内完成 PPAP 认证。"
            "二级及以下供应商的数据由一级供应商按季度申报，未申报的纳入年度审核扣分项。"
        ),
    ),
    CorpusDoc(
        id="doc-11",
        title="循环包装与装载",
        text=(
            "循环包装（可周转料箱）由物流服务商统一管理，单次周转周期不得超过 7 天，"
            "丢失率高于 2% 时启动专项整改。"
            "标准箱的装载率目标为 85%，低于 70% 的线路须重新评估包装或拼载方案。"
            "出口木质托盘须提供熏蒸证明或热处理标识，否则不得装运。"
        ),
    ),
    CorpusDoc(
        id="doc-12",
        title="逆向物流与退货",
        text=(
            "客户退货须在 3 个工作日内完成收货登记与初判，质量责任判定在 10 个工作日内出具结论。"
            "判定为供应商责任的退货，费用由供应商承担并在次月对账中扣减。"
            "退货品禁止直接回用，须经返工与全检后重新入库，返工批次不得与原批次混装。"
        ),
    ),
    CorpusDoc(
        id="doc-13",
        title="关务与原产地",
        text=(
            "原产地证（COO）的申请须在货物出运前完成，涉及区域贸易协定的物料须逐项核对税则归类。"
            "HS 编码由关务与研发共同确认，编码变更须同步更新报关要素与系统主数据。"
            "加工贸易手册的进出口数量必须保持平衡，差异超过 3% 时须在关账前完成核查。"
        ),
    ),
    CorpusDoc(
        id="doc-14",
        title="EDI 与系统集成",
        text=(
            "EDI 报文覆盖预测（DELFOR）、订单（DELJIT）、发运通知（ASN）与发票四类，"
            "报文失败须在 30 分钟内告警并重传。"
            "物料主数据以 ERP 为唯一源头，WMS 与 MES 通过接口同步，禁止在子系统中直接修改主数据。"
            "接口变更须经联调与灰度验证，新旧逻辑并行运行不少于 5 个工作日。"
        ),
    ),
    CorpusDoc(
        id="doc-15",
        title="产能与生产计划",
        text=(
            "产能评估按瓶颈工序的可用工时计算，设备综合效率（OEE）目标不低于 85%，"
            "低于 75% 时须提交改善计划。"
            "产能预留按客户分级设置：A 级客户预留 20% 弹性产能，B 级 10%，C 级不预留。"
            "节假日与集中休假期间的产能须提前 8 周确认并锁定。"
        ),
    ),
    CorpusDoc(
        id="doc-16",
        title="指标治理与报表",
        text=(
            "供应链指标分为交付、库存、成本、质量四类，按日、周、月三个频次发布。"
            "日报关注缺料与在途异常，周报关注 OTDC（对客户承诺达成率）与库存周转，"
            "月报关注 PPV、呆滞金额与供应商绩效。"
            "指标口径由供应链管理部统一维护，口径变更须经数据治理评审并保留版本记录。"
        ),
    ),
]


# ---------------------------------------------------------------------------
# 用例（20 条，覆盖 8 个业务域 + 跨文档场景）
# ---------------------------------------------------------------------------

CASES: list[RetrievalCase] = [
    RetrievalCase(
        id="sc-01",
        category="采购",
        query="更换二级供应商需要谁批准？",
        relevant_quotes=["须由采购总监与质量部共同批准"],
    ),
    RetrievalCase(
        id="sc-02",
        category="采购",
        query="供应商准入要审哪些资质文件？",
        relevant_quotes=["营业执照、IATF 16949 体系证书、PPAP 文件包"],
    ),
    RetrievalCase(
        id="sc-03",
        category="交付",
        query="准时交付率是怎么考核的？",
        relevant_quotes=["OTD（On-Time Delivery，准时交付率）为核心指标，按月统计"],
    ),
    RetrievalCase(
        id="sc-04",
        category="交付",
        query="可承诺交期由什么决定？",
        relevant_quotes=["承诺交期由 ATP（可承诺量）与 CTP（可承诺能力）共同决定"],
    ),
    RetrievalCase(
        id="sc-05",
        category="交付",
        query="订单可能延期时，最晚什么时候要发预警？",
        relevant_quotes=["须在承诺交期前 5 个工作日发出预警"],
    ),
    RetrievalCase(
        id="sc-06",
        category="库存",
        query="成品 DOS 的目标区间是多少？",
        relevant_quotes=["成品 DOS 目标区间为 15 至 25 天"],
    ),
    RetrievalCase(
        id="sc-07",
        category="库存",
        query="采购提前期变长，安全库存要怎么调？",
        relevant_quotes=["提前期每增加 1 周，安全库存上浮 10%"],
    ),
    RetrievalCase(
        id="sc-08",
        category="库存",
        query="什么样的物料会被判为呆滞库存？",
        relevant_quotes=["超过 180 天未发生领用的物料判定为呆滞库存"],
    ),
    RetrievalCase(
        id="sc-09",
        category="物流",
        query="进口报关需要提交哪些单据？",
        relevant_quotes=["装箱单、发票、提单与原产地证（COO）"],
    ),
    RetrievalCase(
        id="sc-10",
        category="物流",
        query="紧急空运和超额运费分别由谁审批？",
        relevant_quotes=[
            "紧急空运需采购总监审批",
            "单次运费超过 5 万元人民币须报财务总监备案",
        ],
        note="一条查询对应两个标注，用于检验 Recall 的多标注语义",
    ),
    RetrievalCase(
        id="sc-11",
        category="成本",
        query="PPV 由哪几部分构成？",
        relevant_quotes=["拆分为价差、量差、汇率差与运费差四部分"],
    ),
    RetrievalCase(
        id="sc-12",
        category="成本",
        query="模具的摊销周期是多久？",
        relevant_quotes=["模具与专用检具的摊销周期为 36 个月"],
    ),
    RetrievalCase(
        id="sc-13",
        category="质量",
        query="8D 报告要在多久内提交？",
        relevant_quotes=["10 个工作日内提交 8D 报告"],
    ),
    RetrievalCase(
        id="sc-14",
        category="质量",
        query="批次追溯要覆盖哪些记录？",
        relevant_quotes=["原材料批次、生产工单、检验记录与发运记录"],
    ),
    RetrievalCase(
        id="sc-15",
        category="变更",
        query="ECN 评审委员会由哪些部门组成？",
        relevant_quotes=["评审成员包含研发、工艺、质量、采购与计划"],
    ),
    RetrievalCase(
        id="sc-16",
        category="变更",
        query="ECN 生效前要确认库存清理，目的是什么？",
        relevant_quotes=["避免断点造成停线"],
    ),
    RetrievalCase(
        id="sc-17",
        category="计划",
        query="MRP 多久运算一次？",
        relevant_quotes=["MRP 运算每周一与每周四各执行一次"],
    ),
    RetrievalCase(
        id="sc-18",
        category="计划",
        query="替代料组必须标注哪些属性？",
        relevant_quotes=["替代优先级与互换性等级"],
    ),
    RetrievalCase(
        id="sc-19",
        category="综合",
        query="PPV 归因和 OTD 考核分别是什么周期？",
        relevant_quotes=[
            "采购价格差异（PPV）按月归因",
            "OTD（On-Time Delivery，准时交付率）为核心指标，按月统计",
        ],
        note="跨文档检索：两个标的分属 doc-05 与 doc-02",
    ),
    RetrievalCase(
        id="sc-20",
        category="计划",
        query="修改物料主数据里的采购提前期需要谁审批？",
        relevant_quotes=["采购提前期、最小起订量与安全库存字段的修改须经计划部门审批"],
    ),
    RetrievalCase(
        id="sc-21",
        category="计划",
        query="S&OP 多久召开一次？",
        relevant_quotes=["销售与运营计划（S&OP）每月召开一次"],
    ),
    RetrievalCase(
        id="sc-22",
        category="计划",
        query="需求预测是怎么算出来的？",
        relevant_quotes=["需求预测采用滚动 12 周加权平均"],
    ),
    RetrievalCase(
        id="sc-23",
        category="计划",
        query="预测准确率的考核标准是什么？",
        relevant_quotes=["预测准确率以 MAPE 衡量，目标值不高于 15%"],
    ),
    RetrievalCase(
        id="sc-24",
        category="风险",
        query="供应商风险从哪几个维度评估？",
        relevant_quotes=["供应商风险按财务健康度、地域集中度、单一来源占比与产能弹性四个维度季度评估"],
    ),
    RetrievalCase(
        id="sc-25",
        category="风险",
        query="单一来源物料要做哪些准备？",
        relevant_quotes=["单一来源物料必须建立备选供应商清单"],
    ),
    RetrievalCase(
        id="sc-26",
        category="物流",
        query="循环包装的周转周期和丢失率有什么要求？",
        relevant_quotes=["单次周转周期不得超过 7 天", "丢失率高于 2% 时启动专项整改"],
        note="同一文档内跨句子的多标注",
    ),
    RetrievalCase(
        id="sc-27",
        category="物流",
        query="标准箱装载率的目标是多少？",
        relevant_quotes=["标准箱的装载率目标为 85%"],
    ),
    RetrievalCase(
        id="sc-28",
        category="质量",
        query="客户退货多久要完成登记？",
        relevant_quotes=["客户退货须在 3 个工作日内完成收货登记与初判"],
    ),
    RetrievalCase(
        id="sc-29",
        category="质量",
        query="退货费用怎么判定责任？",
        relevant_quotes=["判定为供应商责任的退货，费用由供应商承担"],
    ),
    RetrievalCase(
        id="sc-30",
        category="关务",
        query="原产地证什么时候要申请？",
        relevant_quotes=["原产地证（COO）的申请须在货物出运前完成"],
    ),
    RetrievalCase(
        id="sc-31",
        category="计划",
        query="EDI 报文包含哪几类？",
        relevant_quotes=["EDI 报文覆盖预测（DELFOR）、订单（DELJIT）、发运通知（ASN）与发票四类"],
    ),
    RetrievalCase(
        id="sc-32",
        category="计划",
        query="A 级客户能预留多少弹性产能？",
        relevant_quotes=["A 级客户预留 20% 弹性产能"],
    ),
    RetrievalCase(
        id="sc-33",
        category="指标",
        query="指标口径变更要走什么流程？",
        relevant_quotes=["口径变更须经数据治理评审并保留版本记录"],
    ),
    RetrievalCase(
        id="sc-34",
        category="质量",
        query="OEE 的目标值是多少？",
        relevant_quotes=["设备综合效率（OEE）目标不低于 85%"],
    ),
]


def load_corpus() -> list[CorpusDoc]:
    """返回内置语料（副本）。"""
    return list(CORPUS)


def load_cases() -> list[RetrievalCase]:
    """返回内置检索用例（副本）。"""
    return list(CASES)


_WHITESPACE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """去掉全部空白字符。

    代码里的语料/标注可能因换行、缩进而产生空白差异，直接做子串匹配会误判。
    统一去掉空白后比对，可让"标注是否存在于语料"的校验和运行时的覆盖判定
    都保持稳定。
    """
    return _WHITESPACE.sub("", text)


def validate_dataset(
    corpus: Sequence[CorpusDoc] | None = None,
    cases: Sequence[RetrievalCase] | None = None,
) -> list[str]:
    """校验数据集自洽性，返回问题列表（空列表 = 通过）。

    ``corpus`` / ``cases`` 为 None 时校验内置数据集；传入自定义数据集时按传入内容校验
    （评测运行器会把待评测的数据集传进来，避免"校验的是另一份数据"这种假安全）。

    检查三类错误：
    1. 文档 / 用例 id 重复；
    2. 用例没有标注（相关性真值缺失，指标会失真）；
    3. 标注 quote 在语料中找不到（标注写错或语料被改动 → 该用例永远不可能命中）。
    """
    docs = list(corpus) if corpus is not None else list(CORPUS)
    eval_cases = list(cases) if cases is not None else list(CASES)

    problems: list[str] = []

    corpus_text = normalize("".join(doc.text for doc in docs))
    seen_ids: set[str] = set()
    for doc in docs:
        if doc.id in seen_ids:
            problems.append(f"文档 id 重复：{doc.id}")
        seen_ids.add(doc.id)

    case_ids: set[str] = set()
    for case in eval_cases:
        if case.id in case_ids:
            problems.append(f"用例 id 重复：{case.id}")
        case_ids.add(case.id)
        if not case.relevant_quotes:
            problems.append(f"{case.id}：缺少标注 quote")
        for quote in case.relevant_quotes:
            if normalize(quote) not in corpus_text:
                problems.append(f"{case.id}：标注 quote 在语料中找不到 -> {quote!r}")

    return problems
