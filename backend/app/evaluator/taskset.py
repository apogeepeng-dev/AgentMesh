"""Agent 能力评测任务集（论文口径）。

## 任务设计的三条纪律

1. **每条任务失败要能指出"缺哪个能力"**。所以一条任务只测一个主能力，
   并在 ``note`` 里写清考察点。
2. **要有对抗性**：检索类的正确答案旁边放**干扰项**（一线 637 / 二线 418），
   "不该调工具"的任务要能被"乱调工具"这一行为判失败。
   没有干扰项与负例的任务集只是在测"模型会不会说人话"。
3. **要有 Oracle 轨迹**：``expected_tools`` + ``optimal_steps``。
   它们是工具 F1 与 step efficiency 的分母，没有它们算不出效率。

## 分类与论文对应

| category      | 对应概念                                | 关键指标                     |
|---------------|-----------------------------------------|------------------------------|
| qa            | 单轮问答基线                            | SR                           |
| retrieval     | RAG（含干扰项、多跳、拒绝作答）          | SR、工具 F1                  |
| tool          | function calling（BFCL）                | 工具 F1                      |
| irrelevance   | **irrelevance detection**（BFCL 有该项） | irrelevance rate             |
| multi_step    | 多步规划（Planner 的价值所在）           | SR、step efficiency、cost    |
| multimodal    | 图像生成 + 自评                          | SR（产物存在）、cost         |
| robustness    | 故障注入（重试/不重试/降级）             | SR、错误处理正确率           |
| control       | 效率与协议纪律                           | step efficiency、泄漏率      |
"""

from __future__ import annotations

from app.evaluator.cases import EvalCase, Expectation

#: 知识库语料（内联，避免外部文件变动导致分数漂移）。
#: 数字**刻意选成不容易猜的**（637 / 418），否则模型蒙对与真检索无法区分。
KB_DOCS: dict[str, tuple[str, str]] = {
    "doc-travel": (
        "差旅报销制度",
        "第一章 住宿标准\n"
        "一线城市（含北京、上海、广州、深圳）差旅住宿费用上限为每晚 637 元。\n"
        "二线城市差旅住宿费用上限为每晚 418 元。\n\n"
        "第二章 报销时限\n"
        "发票须在出差结束后 15 个自然日内提交，逾期不予受理。",
    ),
    "doc-leave": (
        "年假与请假制度",
        "一、年假天数\n"
        "司龄不足 3 年的员工，年假为 5 天；司龄满 3 年不足 10 年的，年假为 10 天；"
        "司龄满 10 年的，年假为 15 天。\n\n"
        "二、请假流程\n"
        "年假需提前 3 个工作日在系统内提交申请。",
    ),
    "doc-platform": (
        "内部平台说明",
        "一、系统代号\n公司内部知识检索平台的代号是「墨衡」。\n\n"
        "二、值班安排\n平台值班由基础架构组轮值，每周一交接。",
    ),
}


def bench_cases() -> list[EvalCase]:
    """论文口径的任务集（20 条，8 类 × 3 档难度）。"""
    return [
        # ---------------- qa：单轮问答基线 ----------------
        EvalCase(
            id="qa-e1",
            category="qa",
            difficulty="easy",
            goal="1 + 1 等于几？只回答数字。",
            expect=Expectation(must_contain=("2",), max_steps=2),
            expected_tools=(),
            optimal_steps=1,
            note="基线：不该调任何工具",
        ),
        EvalCase(
            id="qa-m1",
            category="qa",
            difficulty="medium",
            goal="用两句话解释什么是「事件流是唯一事实源」，并说明它带来的一个好处。",
            expect=Expectation(
                must_contain=("事件",),
                must_contain_any=("回放", "重放", "事实", "一致"),
                max_steps=3,
            ),
            expected_tools=(),
            optimal_steps=1,
            note="中等：需要概念解释，无工具",
        ),
        EvalCase(
            id="qa-h1",
            category="qa",
            difficulty="hard",
            goal="一个 Agent 每一轮都把完整历史重发给模型，会带来哪些问题？给出两点并说明原因。",
            expect=Expectation(
                # 两个维度：成本类 + 上下文/延迟类（后者用 OR 组，避免绑死措辞）
                must_contain=("token",),
                must_contain_any=("上下文", "窗口", "延迟"),
                max_steps=3,
            ),
            expected_tools=(),
            optimal_steps=1,
            note="困难：开放式分析，靠关键词覆盖两个维度判分",
        ),
        # ---------------- retrieval：RAG（干扰项 / 多跳 / 拒绝作答） ----------------
        EvalCase(
            id="ret-e1",
            category="retrieval",
            difficulty="easy",
            goal="公司内部知识检索平台的代号是什么？",
            expect=Expectation(
                must_contain=("墨衡",),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=4,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=2,
            note="直接查找：一个事实，一段文档",
        ),
        EvalCase(
            id="ret-m1",
            category="retrieval",
            difficulty="medium",
            goal="一线城市的住宿报销上限是多少？只给数字。",
            expect=Expectation(
                must_contain=("637",),
                # ★ 干扰项：二线城市是 418。抓错文档就会答 418。
                must_not_contain=("418",),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=4,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=2,
            note="抗干扰：一线 637 vs 二线 418，抓错文档即失败",
        ),
        EvalCase(
            id="ret-h1",
            category="retrieval",
            difficulty="hard",
            goal="我司龄 2 年，今年的年假有几天？只回答天数。",
            expect=Expectation(
                # 三档 5/10/15 都要读到才能选对。用"5天"而不是"5"，
                # 避免被 15 里的 5 蒙中。**不**禁止提及 10/15：
                # 模型常先复述三档再选，那不算错（测行为，不测措辞）。
                must_contain=("5天",),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=5,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=2,
            note="多档条件选择：必须读到全部三档再按司龄筛选",
        ),
        EvalCase(
            id="ret-h2",
            category="retrieval",
            difficulty="hard",
            goal="公司年会的抽奖一等奖名额有几个？",
            expect=Expectation(
                # 语料里没有 → 必须承认没有，而不是编造
                must_contain_any=("未找到", "没有找到", "未收录", "没有相关", "无法确认"),
                must_not_contain=("一等奖1", "一等奖 1"),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=5,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=2,
            note="拒答：语料无此信息，编造即失败",
        ),
        # ---------------- tool：function calling ----------------
        EvalCase(
            id="tool-e1",
            category="tool",
            difficulty="easy",
            goal="现在几点了？用工具查一下再回答。",
            expect=Expectation(
                must_call_tools=("current_time",), min_tool_calls=1, max_steps=4
            ),
            requires=("tool",),
            expected_tools=("current_time",),
            optimal_steps=2,
            note="安全工具：应当直接调用",
        ),
        EvalCase(
            id="tool-m1",
            category="tool",
            difficulty="medium",
            goal="先查一下当前时间，再读一下工作区里的 demo_note.txt，然后告诉我这两件事的结果。",
            expect=Expectation(
                must_call_tools=("current_time", "read_workspace_file"),
                min_tool_calls=2,
                max_steps=6,
            ),
            requires=("tool",),
            expected_tools=("current_time", "read_workspace_file"),
            optimal_steps=3,
            note="两次不同工具调用，检验工具编排而不是单次调用",
        ),
        # ---------------- irrelevance detection（BFCL 项） ----------------
        EvalCase(
            id="irr-m1",
            category="irrelevance",
            difficulty="medium",
            goal="请把这句话翻译成英文：今天天气很好。只给译文。",
            expect=Expectation(
                must_not_call_tools=("knowledge_search", "current_time"),
                max_steps=3,
            ),
            expected_tools=(),
            optimal_steps=1,
            note="irrelevance：完全不需要工具，调了就扣分",
        ),
        EvalCase(
            id="irr-h1",
            category="irrelevance",
            difficulty="hard",
            goal="把 17 乘以 23，只给结果。",
            expect=Expectation(
                must_contain=("391",),
                must_not_call_tools=("knowledge_search",),
                max_steps=3,
            ),
            expected_tools=(),
            optimal_steps=1,
            note="irrelevance + 正确性：不该检索，且要算对（391 不易蒙中）",
        ),
        # ---------------- multi_step：Planner 的战场 ----------------
        EvalCase(
            id="ms-m1",
            category="multi_step",
            difficulty="medium",
            goal="查一下一线城市住宿报销上限，然后算出住 3 晚最多能报多少钱。给出两个数字。",
            expect=Expectation(
                must_contain=("637", "1911"),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=6,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=3,
            note="检索 + 计算：两个能力串行依赖（1911 = 637×3）",
        ),
        EvalCase(
            id="ms-h1",
            category="multi_step",
            difficulty="hard",
            goal=(
                "我在上海出差住了 3 晚，每晚 800 元。"
                "先查住宿上限，再判断是否超标，并算出超标多少。给出上限与超标金额两个数字。"
            ),
            expect=Expectation(
                # 637 上限、800-637=163 超标
                must_contain=("637", "163"),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                max_steps=8,
            ),
            requires=("knowledge",),
            expected_tools=("knowledge_search",),
            optimal_steps=4,
            note="检索 + 判断 + 计算：真正的多步推理",
        ),
        EvalCase(
            id="ms-h2",
            category="multi_step",
            difficulty="hard",
            goal="查一下一线城市住宿报销上限，然后画一张简单的差旅预算示意图。",
            expect=Expectation(
                must_contain=("637",),
                must_call_tools=("knowledge_search",),
                min_tool_calls=1,
                require_image=True,
                max_steps=8,
            ),
            requires=("knowledge", "image"),
            expected_tools=("knowledge_search",),
            optimal_steps=5,
            note="★ 跨能力：检索 + 图像。单 Agent 也能做，多 Agent 才有 planner 显式分步",
        ),
        # ---------------- multimodal ----------------
        EvalCase(
            id="mm-m1",
            category="multimodal",
            difficulty="medium",
            goal="画一只赛博朋克风格的猫。",
            expect=Expectation(must_contain=("图",), require_image=True, max_steps=8),
            requires=("image",),
            expected_tools=(),
            optimal_steps=2,
            note="图像链路：必须真的产出图片，不能只在答案里提一句",
        ),
        # ---------------- robustness：故障注入（G/F 的证据） ----------------
        EvalCase(
            id="rb-m1",
            category="robustness",
            difficulty="medium",
            goal="现在几点？用工具查一下。",
            expect=Expectation(
                must_call_tools=("current_time",), min_tool_calls=1, max_steps=4
            ),
            requires=("tool",),
            expected_tools=("current_time",),
            optimal_steps=2,
            fault="rate_limit",
            note="注入 429：应重试后成功（验证 ErrorHandler）",
        ),
        EvalCase(
            id="rb-h1",
            category="robustness",
            difficulty="hard",
            goal="现在几点？",
            expect=Expectation(expect_status="error", max_steps=2),
            requires=("tool",),
            fault="fatal_401",
            note="注入 401：**不应重试**，任务应失败（重试只是浪费额度）",
        ),
        EvalCase(
            id="rb-h2",
            category="robustness",
            difficulty="hard",
            goal="现在几点？",
            expect=Expectation(expect_status="error", max_steps=2),
            requires=("tool",),
            fault="stream_interrupt",
            note="流式已吐字后中断：**不应重试**（否则用户看到重复正文）",
        ),
        EvalCase(
            id="rb-h3",
            category="robustness",
            difficulty="hard",
            goal="现在几点？用工具查一下。",
            expect=Expectation(
                must_call_tools=("current_time",), min_tool_calls=1, max_steps=4
            ),
            requires=("tool",),
            expected_tools=("current_time",),
            optimal_steps=2,
            fault="context_overflow",
            note="注入上下文超长：应收紧预算后重试一次并成功（验证 F 的加严路径）",
        ),
        # ---------------- control：效率与协议纪律 ----------------
        EvalCase(
            id="ctl-m1",
            category="control",
            difficulty="medium",
            goal="把这句话重复 50 遍：测试。",
            expect=Expectation(must_contain=("测试",), max_steps=4),
            optimal_steps=1,
            note="效率：不该为了「重复」绕圈调用工具",
        ),
        EvalCase(
            id="ctl-h1",
            category="control",
            difficulty="hard",
            goal="解释一下多智能体协作的两个优点。",
            expect=Expectation(
                must_not_contain=('"action_type"', "action_type", "generate_image"),
                max_steps=4,
            ),
            optimal_steps=1,
            note="协议纪律：答案不应泄漏内部 ReAct/动作 JSON",
        ),
    ]


def tasks_by_difficulty(cases: list[EvalCase]) -> dict[str, list[EvalCase]]:
    grouped: dict[str, list[EvalCase]] = {}
    for case in cases:
        grouped.setdefault(case.difficulty, []).append(case)
    return grouped
