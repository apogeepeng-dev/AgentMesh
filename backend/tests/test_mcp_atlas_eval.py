"""MCP-Atlas 评测框架单测（不联网、不调真实模型）。"""

from __future__ import annotations

import json

from app.evaluator.mcp_atlas.claims import ClaimCoverage
from app.evaluator.mcp_atlas.metrics import (
    ToolCallRecord,
    aggregate_results,
    compute_tool_metrics,
    lcs_length,
    sequence_f1,
    validate_arguments,
)
from app.evaluator.mcp_atlas.runner import (
    PreparedTask,
    RunConfig,
    _tool_error_flags,
    run_trial,
)
from app.evaluator.mcp_atlas.sandbox import (
    MCPAtlasSandboxClient,
    build_tools_for_task,
    resolve_tool_name,
)
from app.evaluator.offline import ScriptedClient, _content, _tool_call
from scripts.prepare_mcp_atlas import extract_oracle, parse_claims, parse_tools


class FakeSandbox(MCPAtlasSandboxClient):
    def __init__(self) -> None:
        # 不调 super().__init__：测试不需要 httpx 客户端。
        self.calls: list[tuple[str, dict]] = []

    async def call_tool(self, tool_name: str, tool_args: dict) -> str:
        self.calls.append((tool_name, dict(tool_args)))
        return "4"


class FakeJudge:
    async def judge_answer(self, claims, answer, *, pass_threshold: float = 0.75):
        return ClaimCoverage(
            verdicts=[],
            coverage_score=1.0,
            passed=True,
            threshold=pass_threshold,
        )


def make_task() -> dict:
    return {
        "id": "t1",
        "prompt": "What is 2 + 2? Use the calculator.",
        "enabled_tools": ["calculator"],
        "servers": ["calculator"],
        "claims": ["The answer is 4."],
        "oracle": {
            "tool_calls": [{"step": 1, "tool": "calculator", "arguments": {}}],
            "tool_sequence": ["calculator"],
            "anomalies": [],
            "final_answer": "4",
        },
    }


def make_catalog() -> dict:
    return {
        "calculator": {
            "name": "calculator",
            "description": "calculator",
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        }
    }


def test_parse_tools_supports_both_shapes() -> None:
    names, hints = parse_tools('["a_b", "c_d"]')
    assert names == ["a_b", "c_d"]
    assert hints == {}

    names, hints = parse_tools(
        json.dumps(
            [
                {
                    "name": "cli_run",
                    "requiredParams": ["command"],
                    "optionalParams": [],
                }
            ]
        )
    )
    assert names == ["cli_run"]
    assert hints["cli_run"]["required"] == ["command"]


def test_parse_claims_repairs_bare_newline() -> None:
    broken = "['line one\nline two']"
    claims, repaired = parse_claims(broken)
    assert repaired is True
    assert claims == ["line one\nline two"]


def test_extract_oracle_strips_out_of_scope_calls() -> None:
    messages = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {"name": "good_tool", "arguments": "{}"},
                }
            ],
        },
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {"name": "bad_tool", "arguments": "{}"},
                }
            ],
        },
        {"role": "assistant", "content": "final"},
    ]
    calls, sequence, anomalies, answer = extract_oracle(messages, ["good_tool"])
    assert [call["tool"] for call in calls] == ["good_tool", "bad_tool"]
    assert sequence == ["good_tool"]
    assert anomalies[0]["tool"] == "bad_tool"
    assert answer == "final"


def test_validate_arguments_catches_hallucinations() -> None:
    schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "limit": {"type": "integer", "enum": [1, 2]},
        },
        "required": ["query"],
        "additionalProperties": False,
    }
    violations = validate_arguments(
        schema, {"query": 3, "limit": 5, "bogus": True}
    )
    kinds = {item.kind for item in violations}
    assert kinds == {"type_mismatch", "enum_mismatch", "unknown_param"}
    missing = validate_arguments(schema, {"limit": 1})
    assert [item.kind for item in missing] == ["missing_required"]


def test_sequence_metrics() -> None:
    assert lcs_length(["a", "b", "c"], ["a", "c"]) == 2
    assert sequence_f1(["a", "b"], ["a", "b"]) == 1.0
    assert sequence_f1(["x"], ["a"]) == 0.0


def test_compute_tool_metrics() -> None:
    calls = [
        ToolCallRecord(name="a", arguments={"q": "x"}, step=1),
        ToolCallRecord(name="b", arguments={"q": "y"}, step=2),
    ]
    metrics = compute_tool_metrics(
        calls,
        ["a", "b"],
        ["a", "b"],
        {
            "a": {"type": "object", "properties": {"q": {"type": "string"}}},
            "b": {"type": "object", "properties": {"q": {"type": "string"}}},
        },
    )
    assert metrics["first_tool_acc"] == 1.0
    assert metrics["sequence_f1"] == 1.0
    assert metrics["param_hallucination_rate"] == 0.0


def test_resolve_tool_name_exact_and_suffix() -> None:
    catalog = {"MongoDB_find": {}, "github_search_repositories": {}}
    assert resolve_tool_name("MongoDB_find", catalog) == "MongoDB_find"
    assert resolve_tool_name("github_search_repositories", catalog) == (
        "github_search_repositories"
    )
    assert resolve_tool_name("mongodb_find", catalog) == "MongoDB_find"


async def test_run_trial_end_to_end_with_scripted_client() -> None:
    task = make_task()
    sandbox = FakeSandbox()
    tools, missing = build_tools_for_task(task, make_catalog(), sandbox)
    assert not missing
    prepared = PreparedTask(
        task=task,
        tools=tools,
        schemas={name: tool.parameters for name, tool in tools.items()},
    )
    config = RunConfig(model="deepseek-chat", judge_model="deepseek-chat")
    client = ScriptedClient(
        [
            _tool_call("calculator", 0),
            _content("4"),
            _content("", "stop"),
        ]
    )

    result = await run_trial(
        prepared,
        trial=1,
        config=config,
        judge=FakeJudge(),
        trial_client_factory=lambda _model: client,
    )

    assert result["tool_metrics"]["n_calls"] == 1
    assert result["tool_metrics"]["first_tool_acc"] == 1.0
    assert result["claims"]["coverage_score"] == 1.0
    assert sandbox.calls == [("calculator", {})]
    assert "4" in result["answer"]


def test_tool_error_flags_separate_environment_from_business() -> None:
    calls = [
        ToolCallRecord(
            name="ddg",
            arguments={},
            result_ok=True,
            result_excerpt="No results ... DuckDuckGo's bot detection",
        ),
        ToolCallRecord(
            name="wiki",
            arguments={},
            result_ok=True,
            result_excerpt="MCP server 'wikipedia' is unavailable for this sample",
        ),
        ToolCallRecord(
            name="met",
            arguments={},
            result_ok=True,
            result_excerpt="Error calling tool met (HTTP 500): bad arguments",
        ),
    ]
    tool_errors, server_unavailable, environment_errors = _tool_error_flags(calls)
    assert tool_errors == 1
    assert server_unavailable == 1
    assert environment_errors == 1


def test_aggregate_excludes_skipped_and_judge_errors() -> None:
    results = [
        {
            "task_id": "a",
            "trial": 1,
            "skipped": False,
            "claims": {"coverage_score": 1.0, "passed": True},
            "tool_metrics": {"n_calls": 1, "first_tool_acc": 1.0},
            "servers": ["s"],
            "oracle_servers": ["s"],
        },
        {
            "task_id": "b",
            "trial": 1,
            "skipped": False,
            "claims": None,
            "judge_error": "boom",
            "tool_metrics": {"n_calls": 1, "first_tool_acc": 0.0},
            "servers": ["s"],
            "oracle_servers": ["s"],
        },
        {
            "task_id": "c",
            "skipped": True,
            "claims": None,
            "tool_metrics": None,
        },
    ]
    metrics = aggregate_results(results)
    assert metrics["n_runs"] == 3
    assert metrics["n_completed"] == 2
    assert metrics["n_scored"] == 1
    assert metrics["n_skipped"] == 1
    assert metrics["n_judge_error"] == 1
    assert metrics["coverage_score"] == 1.0
    assert metrics["pass_rate"] == 1.0
