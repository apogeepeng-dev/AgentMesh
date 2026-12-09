"""MCP-Atlas 的工具/参数诊断指标与汇总。

## 三层指标

1. **端到端**（官方口径）：`coverage_score`、`pass_rate`——由 claims judge 产出；
2. **工具选择**（诊断）：FirstToolAcc、序列 LCS-F1、越界调用率；
3. **参数质量**（诊断）：按 `/list-tools` 的 inputSchema 校验
   unknown / missing_required / type_mismatch / enum_mismatch。

## 为什么工具选择用 LCS 而不是逐步严格相等

同一条任务可能有多条合法轨迹：先搜仓库再取详情，和先取详情再补搜仓库，
只要最终事实对，都算通过。逐步严格相等会把“换了一条合法路径”误判成错误；
LCS（最长公共子序列）衡量的是“顺序上保留了多少 Oracle 的关键调用”，
对插入/跳过更宽容，但仍能抓到“完全选错工具”。

## 为什么参数值不一致不叫幻觉

`arg_value_divergence` 只作诊断：同一个事实可能有多个合法参数
（例如搜索关键词不同、分页参数不同）。把它叫“幻觉”会冤枉模型；
真正的幻觉是**违反 schema**：不存在的参数名、缺必填、类型/枚举不符。
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import mean
from typing import Any

from app.evaluator.paper_metrics import percentile

PARAM_KINDS = (
    "unknown_param",
    "missing_required",
    "type_mismatch",
    "enum_mismatch",
    "unknown_tool",
)


@dataclass
class ParamViolation:
    kind: str
    param: str
    detail: str = ""


@dataclass
class ToolCallRecord:
    """一次实际工具调用（运行时事件采集）。"""

    name: str
    arguments: dict[str, Any]
    step: int = 0
    result_ok: bool | None = None
    result_excerpt: str = ""
    error: str | None = None
    execution_time_ms: float | None = None
    violations: list[ParamViolation] = field(default_factory=list)


def _json_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _type_matches(value: Any, expected: str) -> bool:
    actual = _json_type(value)
    if expected == "number":
        return actual in {"number", "integer"}
    if expected == "integer":
        return actual == "integer"
    if expected == "object":
        return actual == "object"
    if expected == "array":
        return actual == "array"
    if expected == "boolean":
        return actual == "boolean"
    if expected == "string":
        return actual == "string"
    if expected == "null":
        return actual == "null"
    return True  # 未知 type 不武断判错


def validate_arguments(
    schema: dict[str, Any] | None,
    arguments: dict[str, Any],
    *,
    prefix: str = "",
) -> list[ParamViolation]:
    """按 JSON Schema 校验一次调用参数。

    只做“能确定”的检查；`anyOf` / `oneOf` / `$ref` 这类复杂组合不猜，
    避免把合法参数误报成幻觉。
    """
    if not isinstance(schema, dict):
        return []
    violations: list[ParamViolation] = []
    properties = schema.get("properties")
    properties = properties if isinstance(properties, dict) else {}
    required = schema.get("required")
    required = [str(item) for item in required] if isinstance(required, list) else []

    for key in required:
        if key not in arguments:
            violations.append(
                ParamViolation("missing_required", f"{prefix}{key}", "必填参数缺失")
            )

    additional = schema.get("additionalProperties", True)
    for key, value in arguments.items():
        path = f"{prefix}{key}"
        subschema = properties.get(key)
        if subschema is None:
            # additionalProperties 显式为 false 时才是硬违规；
            # 未声明时仍记录，但 detail 里注明，报告可分开统计。
            if additional is False or not properties:
                violations.append(
                    ParamViolation(
                        "unknown_param",
                        path,
                        "参数名不在 schema 的 properties 里",
                    )
                )
            continue
        if not isinstance(subschema, dict):
            continue

        expected_type = subschema.get("type")
        if isinstance(expected_type, str) and not _type_matches(value, expected_type):
            violations.append(
                ParamViolation(
                    "type_mismatch",
                    path,
                    f"期望 {expected_type}，实际 {_json_type(value)}",
                )
            )

        enum = subschema.get("enum")
        if isinstance(enum, list) and value not in enum:
            violations.append(
                ParamViolation(
                    "enum_mismatch",
                    path,
                    f"值 {value!r} 不在枚举 {enum!r} 里",
                )
            )

        any_of = subschema.get("anyOf") or subschema.get("oneOf")
        if isinstance(any_of, list) and any_of:
            matched = False
            for branch in any_of:
                if not isinstance(branch, dict):
                    continue
                branch_type = branch.get("type")
                if branch_type is None or (
                    isinstance(branch_type, str) and _type_matches(value, branch_type)
                ):
                    matched = True
                    break
            if not matched:
                violations.append(
                    ParamViolation("type_mismatch", path, "不匹配 anyOf/oneOf 的任何分支")
                )

        if isinstance(value, dict):
            violations.extend(
                validate_arguments(subschema, value, prefix=f"{path}.")
            )
        if isinstance(value, list):
            items = subschema.get("items")
            if isinstance(items, dict):
                for index, item in enumerate(value):
                    if isinstance(item, dict):
                        violations.extend(
                            validate_arguments(
                                items, item, prefix=f"{path}[{index}]."
                            )
                        )
    return violations


def tool_scores(
    actual: list[str], expected: list[str]
) -> tuple[float | None, float | None]:
    """按去重集合算 precision/recall（与项目现有 judge 口径一致）。"""
    if not expected and not actual:
        return None, None
    actual_set = set(actual)
    expected_set = set(expected)
    hits = actual_set & expected_set
    precision = len(hits) / len(actual_set) if actual_set else 0.0
    recall = len(hits) / len(expected_set) if expected_set else 1.0
    return precision, recall


def lcs_length(left: list[str], right: list[str]) -> int:
    """最长公共子序列长度（工具名序列）。"""
    if not left or not right:
        return 0
    previous = [0] * (len(right) + 1)
    for item in left:
        current = [0]
        for index, other in enumerate(right, start=1):
            if item == other:
                current.append(previous[index - 1] + 1)
            else:
                current.append(max(previous[index], current[index - 1]))
        previous = current
    return previous[-1]


def sequence_f1(actual: list[str], expected: list[str]) -> float | None:
    """`2*LCS/(len(actual)+len(expected))`；两边都空返回 None。"""
    if not actual and not expected:
        return None
    lcs = lcs_length(actual, expected)
    denominator = len(actual) + len(expected)
    return 2.0 * lcs / denominator if denominator else 0.0


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def arg_value_divergence(
    actual_calls: list[ToolCallRecord],
    oracle_calls: list[dict[str, Any]],
) -> tuple[int, int]:
    """诊断：实际参数值与 Oracle 参数值不一致的调用数 / 可比调用数。

    只比较“工具名在 Oracle 里出现过”的调用；同一工具多次出现时，
    只要实际参数与其中任意一次一致就算一致。这个指标受合法路径影响，
    **不作为 headline**。
    """
    oracle_by_tool: dict[str, list[str]] = defaultdict(list)
    for call in oracle_calls:
        oracle_by_tool[str(call.get("tool"))].append(
            _canonical(call.get("arguments") or {})
        )
    comparable = 0
    divergent = 0
    for call in actual_calls:
        candidates = oracle_by_tool.get(call.name)
        if not candidates:
            continue
        comparable += 1
        if _canonical(call.arguments) not in candidates:
            divergent += 1
    return divergent, comparable


def compute_tool_metrics(
    actual_calls: list[ToolCallRecord],
    oracle_sequence: list[str],
    enabled_tools: list[str],
    schemas: dict[str, dict[str, Any]],
    oracle_calls: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """一条任务的工具/参数指标。"""
    actual_names = [call.name for call in actual_calls]
    expected = list(oracle_sequence)
    enabled = set(enabled_tools)

    first_tool_acc: float | None
    if not expected:
        first_tool_acc = None
    elif not actual_names:
        first_tool_acc = 0.0
    else:
        first_tool_acc = 1.0 if actual_names[0] == expected[0] else 0.0

    precision, recall = tool_scores(actual_names, expected)
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None and recall is not None and (precision + recall) > 0
        else (0.0 if precision is not None and recall is not None else None)
    )
    violations: list[ParamViolation] = []
    for call in actual_calls:
        if call.name not in schemas:
            call.violations = [ParamViolation("unknown_tool", call.name, "工具不在 schema 目录")]
        else:
            call.violations = validate_arguments(schemas[call.name], call.arguments)
        violations.extend(call.violations)

    violation_counts = Counter(item.kind for item in violations)
    calls_with_violation = sum(1 for call in actual_calls if call.violations)
    out_of_scope = [name for name in actual_names if name not in enabled]
    divergent, comparable = (
        arg_value_divergence(actual_calls, oracle_calls or [])
        if oracle_calls is not None
        else (0, 0)
    )

    return {
        "n_calls": len(actual_calls),
        "first_tool_acc": first_tool_acc,
        "sequence_f1": sequence_f1(actual_names, expected),
        "tool_precision": precision,
        "tool_recall": recall,
        "tool_f1": f1,
        "enabled_violation_count": len(out_of_scope),
        "enabled_violation_rate": (
            len(out_of_scope) / len(actual_names) if actual_names else 0.0
        ),
        "out_of_scope_tools": sorted(set(out_of_scope)),
        "param_hallucination_calls": calls_with_violation,
        "param_hallucination_rate": (
            calls_with_violation / len(actual_calls) if actual_calls else 0.0
        ),
        "param_violation_counts": dict(violation_counts),
        "param_violation_details": [
            {"call": call.name, "kind": item.kind, "param": item.param, "detail": item.detail}
            for call in actual_calls
            for item in call.violations
        ],
        "arg_value_divergence_count": divergent,
        "arg_value_comparable_count": comparable,
        "arg_value_divergence_rate": (
            divergent / comparable if comparable else None
        ),
    }


def _metric_mean(values: list[float | None]) -> float | None:
    clean = [value for value in values if value is not None]
    return mean(clean) if clean else None


def _slice(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(results)
    covered = [item for item in results if item.get("claims")]
    covered_n = len(covered)
    coverage_values = [
        float(item["claims"]["coverage_score"]) for item in covered
    ]
    pass_values = [1.0 if item["claims"]["passed"] else 0.0 for item in covered]
    tool_items = [item.get("tool_metrics") or {} for item in results]
    return {
        "n_runs": n,
        "n_scored": covered_n,
        "coverage_score": mean(coverage_values) if coverage_values else None,
        "pass_rate": mean(pass_values) if pass_values else None,
        "first_tool_acc": _metric_mean(
            [item.get("first_tool_acc") for item in tool_items]
        ),
        "sequence_f1": _metric_mean(
            [item.get("sequence_f1") for item in tool_items]
        ),
        "tool_precision": _metric_mean(
            [item.get("tool_precision") for item in tool_items]
        ),
        "tool_recall": _metric_mean(
            [item.get("tool_recall") for item in tool_items]
        ),
        "tool_f1": _metric_mean([item.get("tool_f1") for item in tool_items]),
        "param_hallucination_rate": _metric_mean(
            [item.get("param_hallucination_rate") for item in tool_items]
        ),
        "enabled_violation_rate": _metric_mean(
            [item.get("enabled_violation_rate") for item in tool_items]
        ),
        "avg_tool_calls": _metric_mean(
            [item.get("n_calls") for item in tool_items]
        ),
        "avg_steps": mean(
            [float(item.get("steps") or 0) for item in results]
        )
        if results
        else None,
    }


def _bucket(tool_count: int) -> str:
    if tool_count <= 10:
        return "1-10"
    if tool_count <= 20:
        return "11-20"
    return "21+"


def failure_kinds(result: dict[str, Any]) -> list[str]:
    """从一条运行结果归纳失败原因（可多因）。通过的运行返回空列表。"""
    if result.get("skipped"):
        return ["skipped"]
    kinds: list[str] = []
    if result.get("error"):
        kinds.append("run_error")
    if result.get("timeout"):
        kinds.append("timeout")
    if result.get("status") not in (None, "finished") and not result.get("error"):
        kinds.append(f"status:{result.get('status')}")
    if not (result.get("answer") or "").strip():
        kinds.append("no_answer")
    metrics = result.get("tool_metrics") or {}
    if metrics.get("n_calls", 0) == 0:
        kinds.append("no_tool_call")
    if metrics.get("first_tool_acc") == 0.0:
        kinds.append("wrong_first_tool")
    if metrics.get("enabled_violation_count"):
        kinds.append("tool_out_of_scope")
    if metrics.get("param_hallucination_calls"):
        kinds.append("param_hallucination")
    if result.get("tool_error_count"):
        kinds.append("tool_error")
    if result.get("infra_error"):
        kinds.append("infra_error")
    if result.get("max_tool_calls_hit"):
        kinds.append("max_tool_calls")
    if result.get("max_steps_hit"):
        kinds.append("max_steps_hit")
    if result.get("context_truncated"):
        kinds.append("context_truncated")
    claims = result.get("claims")
    if claims is None and result.get("judge_error"):
        kinds.append("judge_error")
    if claims and not claims.get("passed"):
        kinds.append("claim_not_covered")
    return kinds


def aggregate_results(
    results: list[dict[str, Any]],
    *,
    trials: int = 1,
    pass_threshold: float = 0.75,
) -> dict[str, Any]:
    """把逐条运行结果汇总成报告指标。"""
    scored = [item for item in results if not item.get("skipped")]
    skipped = [item for item in results if item.get("skipped")]
    # 判分失败（judge_error / claims=None）的运行不进入 coverage/pass 分母。
    judged = [item for item in scored if item.get("claims")]
    # infra_error 运行的答案仍可判分，但环境噪声会污染结论；另给一份
    # “clean”口径（排除 infra_error）供对照，不覆盖主口径。
    judged_clean = [item for item in judged if not item.get("infra_error")]
    overall = _slice(scored)
    overall_clean = _slice(judged_clean)

    by_server: dict[str, dict[str, Any]] = {}
    server_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in scored:
        # 归因优先用 Oracle 轨迹实际用到的 server；题目允许但没用到的
        # server 不该为这条任务的成败负责。
        for server in item.get("oracle_servers") or item.get("servers") or ["unknown"]:
            server_groups[server].append(item)
    for server, items in sorted(server_groups.items()):
        by_server[server] = _slice(items)

    bucket_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in scored:
        bucket_groups[_bucket(len(item.get("enabled_tools") or []))].append(item)
    by_bucket = {
        bucket: _slice(items)
        for bucket, items in sorted(bucket_groups.items())
    }

    kind_counter: Counter[str] = Counter()
    for item in results:
        kind_counter.update(failure_kinds(item))

    # pass@1 / pass^k：按 task_id 分组；trial 结果必须来自同一条任务的多次运行。
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in judged:
        by_task[str(item.get("task_id"))].append(item)
    pass_at_1 = None
    pass_hat_k = None
    if trials > 1 and by_task:
        first = []
        all_pass = []
        for items in by_task.values():
            ordered = sorted(items, key=lambda item: int(item.get("trial") or 0))
            first.append(1.0 if (ordered[0].get("claims") or {}).get("passed") else 0.0)
            all_pass.append(
                1.0
                if len(ordered) >= trials
                and all((item.get("claims") or {}).get("passed") for item in ordered)
                else 0.0
            )
        pass_at_1 = mean(first)
        pass_hat_k = mean(all_pass)

    latencies = [float(item["latency_ms"]) for item in scored if item.get("latency_ms")]
    prompt_tokens = [int(item.get("prompt_tokens") or 0) for item in scored]
    completion_tokens = [int(item.get("completion_tokens") or 0) for item in scored]
    judge_prompt = [
        int((item.get("claims") or {}).get("prompt_tokens") or 0) for item in scored
    ]
    judge_completion = [
        int((item.get("claims") or {}).get("completion_tokens") or 0) for item in scored
    ]
    costs = [float(item.get("cost") or 0.0) for item in scored]

    return {
        "n_tasks": len({str(item.get("task_id")) for item in results}),
        "n_runs": len(results),
        # n_completed 是跑完的（非 skipped）；n_scored 是判分成功、进入
        # coverage/pass 分母的。二者不能混用。
        "n_completed": len(scored),
        "n_scored": overall["n_scored"],
        "n_skipped": len(skipped),
        "skipped_tasks": [item.get("task_id") for item in skipped],
        "trials": trials,
        "pass_threshold": pass_threshold,
        **{key: value for key, value in overall.items() if key not in {"n_runs", "n_scored"}},
        "n_judge_error": sum(
            1 for item in scored if item.get("claims") is None and item.get("judge_error")
        ),
        "judge_error_tasks": [
            item.get("task_id")
            for item in scored
            if item.get("claims") is None and item.get("judge_error")
        ],
        "n_infra_error": sum(1 for item in scored if item.get("infra_error")),
        "infra_error_tasks": [
            item.get("task_id") for item in scored if item.get("infra_error")
        ],
        "n_environment_error": sum(
            1 for item in scored if item.get("environment_error_count")
        ),
        "environment_error_tasks": [
            item.get("task_id")
            for item in scored
            if item.get("environment_error_count")
        ],
        "coverage_score_clean": overall_clean["coverage_score"],
        "pass_rate_clean": overall_clean["pass_rate"],
        "n_scored_clean": overall_clean["n_scored"],
        "pass@1": pass_at_1,
        "pass^k": pass_hat_k,
        "avg_prompt_tokens": mean(prompt_tokens) if prompt_tokens else 0.0,
        "avg_completion_tokens": mean(completion_tokens) if completion_tokens else 0.0,
        "avg_judge_prompt_tokens": mean(judge_prompt) if judge_prompt else 0.0,
        "avg_judge_completion_tokens": (
            mean(judge_completion) if judge_completion else 0.0
        ),
        "cost_per_task": mean(costs) if costs else 0.0,
        "latency_p50_ms": percentile(latencies, 50),
        "latency_p95_ms": percentile(latencies, 95),
        "failure_counts": dict(kind_counter),
        "by_server": by_server,
        "by_tool_bucket": by_bucket,
        "param_violation_counts": dict(
            Counter(
                kind
                for item in scored
                for kind in ((item.get("tool_metrics") or {}).get(
                    "param_violation_counts"
                ) or {})
            )
        ),
        "context_truncated_tasks": [
            item.get("task_id")
            for item in scored
            if item.get("context_truncated")
        ],
        "partial_tool_tasks": [
            item.get("task_id")
            for item in scored
            if item.get("missing_enabled_tools")
        ],
        "max_tool_calls_hit_tasks": [
            item.get("task_id") for item in scored if item.get("max_tool_calls_hit")
        ],
        "max_steps_hit_tasks": [
            item.get("task_id") for item in scored if item.get("max_steps_hit")
        ],
    }
