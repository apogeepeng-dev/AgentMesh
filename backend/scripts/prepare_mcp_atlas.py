"""把 ScaleAI/MCP-Atlas 的 parquet 清洗成评测任务集（JSONL）。

## 为什么需要这一步

MCP-Atlas 的 parquet 是“考试卷”，不是“工具清单”：

- ``PROMPT``：题目；
- ``ENABLED_TOOLS``：这道题允许 Agent 看到的工具子集（决定工具选对率的分母）；
- ``GTFA_CLAIMS``：判分用的原子事实声明；
- ``TRAJECTORY``：Oracle 轨迹（工具名、参数、返回），只用于判分和诊断，
  **绝不能喂给被测 Agent**，否则就是答案泄漏。

这一步只做“把原始数据变成稳定的中间格式”，不做任何模型调用：

1. 统一 ``ENABLED_TOOLS`` 的两种形状（纯名字 / 带 requiredParams 的对象）；
2. 修复 ``GTFA_CLAIMS`` 的 Python repr 解析问题（有 1 条字符串里有裸换行）；
3. 从 ``TRAJECTORY`` 抽出 Oracle 工具调用序列与参数；
4. 标记 Oracle 越界调用（数据集里有 4 次调用了 ENABLED_TOOLS 之外的工具），
   从判分序列里剔除，但保留在 anomalies 里可追溯；
5. 输出 ``taskset.jsonl`` + 清洗报告。

## 用法

    # 不需要安装 pandas：只用 pyarrow 读 parquet
    uv run --no-project --with pyarrow python -I -X utf8 \
        backend/scripts/prepare_mcp_atlas.py \
        --dataset MCP-Atlas.parquet \
        --out-dir backend/data/mcp_atlas \
        --report docs/evals/mcp-atlas-cleaning.md

## 口径纪律

- **可修复的就不删**：1 条 GTFA 可确定性修复，删掉反而丢一条题；
- **不可运行 ≠ 不符合格式**：缺 API key 的 server 在运行时记 skipped，
  不在这里删；否则“没配 key”会被误读成“模型很差”；
- **越界 Oracle 调用不改工具清单**：工具清单是出题人给的约束，
  Oracle 越界说明轨迹有噪声，剔除调用即可，不要把工具加进允许列表。
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: 工具名形如 ``<server>_<tool>``；server 名里用连字符，不用下划线，
#: 所以按第一个下划线切分是安全的（如 ``mcp-code-executor_execute_code``）。
_TOOL_SPLIT = re.compile(r"^([^_]+)_(.+)$")


@dataclass
class RowAnomaly:
    row: int
    task_id: str
    kind: str
    detail: str


@dataclass
class CleanStats:
    input_rows: int = 0
    output_rows: int = 0
    dropped: list[RowAnomaly] = field(default_factory=list)
    repaired_claims: list[RowAnomaly] = field(default_factory=list)
    normalized_tools: list[RowAnomaly] = field(default_factory=list)
    oracle_anomalies: list[RowAnomaly] = field(default_factory=list)
    duplicate_ids: list[str] = field(default_factory=list)


def parse_tools(raw: str) -> tuple[list[str], dict[str, dict[str, list[str]]]]:
    """解析 ENABLED_TOOLS，返回 (工具名列表, 参数提示)。

    495 条是 ``["github_search_repositories", ...]``；
    5 条是 ``[{"name": ..., "requiredParams": [...], "optionalParams": [...]}]``。
    两种都归一成名字列表，后者额外保留参数提示（可用于参数校验的兜底）。
    """
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ValueError(f"ENABLED_TOOLS 不是列表: {type(value).__name__}")

    names: list[str] = []
    hints: dict[str, dict[str, list[str]]] = {}
    for item in value:
        if isinstance(item, str):
            name = item.strip()
        elif isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            if name:
                hints[name] = {
                    "required": [str(x) for x in (item.get("requiredParams") or [])],
                    "optional": [str(x) for x in (item.get("optionalParams") or [])],
                }
        else:
            raise ValueError(f"ENABLED_TOOLS 元素类型不支持: {type(item).__name__}")
        if not name:
            raise ValueError("ENABLED_TOOLS 里有空工具名")
        names.append(name)

    if len(names) != len(set(names)):
        raise ValueError("ENABLED_TOOLS 里有重复工具名")
    return names, hints


def parse_claims(raw: str) -> tuple[list[str], bool]:
    """解析 GTFA_CLAIMS，返回 (claims, 是否修复过)。

    标准形状是 Python list repr。只有 1 条数据在单引号字符串里出现了裸换行，
    ``ast.literal_eval`` 会报 "unterminated string literal"。修复方式：
    把引号内的裸换行转义成 ``\\n``，再交给 literal_eval。
    """
    try:
        value = ast.literal_eval(raw)
    except (SyntaxError, ValueError):
        value = _repair_claim_literal(raw)
        return _clean_claims(value), True
    return _clean_claims(value), False


def _repair_claim_literal(raw: str) -> list[Any]:
    """把字符串字面量里的裸换行转义后再解析。只处理 list/tuple 顶层。"""
    text = raw.strip()
    if not (text.startswith("[") and text.endswith("]")):
        raise ValueError("GTFA_CLAIMS 不是列表字面量，无法修复")

    repaired_chars: list[str] = []
    quote: str | None = None
    escaped = False
    for char in text:
        if quote is not None:
            if escaped:
                repaired_chars.append(char)
                escaped = False
            elif char == "\\":
                repaired_chars.append(char)
                escaped = True
            elif char == quote:
                repaired_chars.append(char)
                quote = None
            elif char in {"\n", "\r"}:
                repaired_chars.append("\\n")
            else:
                repaired_chars.append(char)
        else:
            repaired_chars.append(char)
            if char in {"'", '"'}:
                quote = char

    if quote is not None:
        raise ValueError("GTFA_CLAIMS 字符串引号未闭合，无法修复")
    return ast.literal_eval("".join(repaired_chars))


def _clean_claims(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"GTFA_CLAIMS 不是列表: {type(value).__name__}")
    claims = [str(item).strip() for item in value if str(item).strip()]
    if not claims:
        raise ValueError("GTFA_CLAIMS 为空")
    return claims


def parse_trajectory(raw: str) -> list[dict[str, Any]]:
    """解析 TRAJECTORY（OpenAI 风格消息列表）。"""
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ValueError("TRAJECTORY 不是消息列表")
    return value


def extract_oracle(
    messages: list[dict[str, Any]],
    enabled_tools: list[str],
) -> tuple[list[dict[str, Any]], list[str], list[dict[str, Any]], str]:
    """从 Oracle 轨迹抽出工具调用、调用序列、越界调用与最终回答。

    返回：
    - calls: ``[{"step": 1, "tool": name, "arguments": {...}}, ...]``
    - sequence: 去掉越界调用后的工具名序列（工具选对率的分母/参照）
    - anomalies: 越界调用记录
    - final_answer: 最后一条不带 tool_calls 的 assistant 文本
    """
    calls: list[dict[str, Any]] = []
    sequence: list[str] = []
    anomalies: list[dict[str, Any]] = []
    final_answer = ""
    step = 0

    for message in messages:
        role = message.get("role")
        content = message.get("content")
        if role == "assistant" and not (message.get("tool_calls") or []):
            text = _content_text(content)
            if text.strip():
                final_answer = text

        for tool_call in message.get("tool_calls") or []:
            step += 1
            function = tool_call.get("function") or {}
            name = str(function.get("name") or "")
            arguments_raw = function.get("arguments") or "{}"
            try:
                arguments = json.loads(arguments_raw)
            except (TypeError, json.JSONDecodeError):
                arguments = {"__raw__": str(arguments_raw)}
            call = {"step": step, "tool": name, "arguments": arguments}
            calls.append(call)
            if name in enabled_tools:
                sequence.append(name)
            else:
                anomalies.append(
                    {
                        "step": step,
                        "tool": name,
                        "reason": "not_in_enabled_tools",
                    }
                )
    return calls, sequence, anomalies, final_answer


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return ""


def servers_of(tools: list[str]) -> list[str]:
    servers: list[str] = []
    for tool in tools:
        match = _TOOL_SPLIT.match(tool)
        if match is None:
            raise ValueError(f"工具名不符合 <server>_<tool> 约定: {tool}")
        server = match.group(1)
        if server not in servers:
            servers.append(server)
    return servers


def clean_row(row: dict[str, Any], index: int) -> tuple[dict[str, Any], list[str]]:
    """清洗一行，返回 (记录, 修复说明)。格式错误直接抛 ValueError。"""
    task_id = str(row.get("TASK") or "").strip()
    prompt = str(row.get("PROMPT") or "").strip()
    if not task_id:
        raise ValueError("TASK 为空")
    if not prompt:
        raise ValueError("PROMPT 为空")

    tools, hints = parse_tools(str(row.get("ENABLED_TOOLS") or ""))
    claims, repaired = parse_claims(str(row.get("GTFA_CLAIMS") or ""))
    messages = parse_trajectory(str(row.get("TRAJECTORY") or ""))
    calls, sequence, oracle_anomalies, final_answer = extract_oracle(messages, tools)
    if not calls:
        raise ValueError("Oracle 轨迹里没有工具调用")
    if not sequence:
        raise ValueError("Oracle 轨迹全部越界，没有可用的工具序列")

    record: dict[str, Any] = {
        "id": task_id,
        "prompt": prompt,
        "enabled_tools": tools,
        "servers": servers_of(tools),
        "claims": claims,
        "oracle": {
            "tool_calls": calls,
            "tool_sequence": sequence,
            "anomalies": oracle_anomalies,
            "final_answer": final_answer,
        },
        "stats": {
            "enabled_tools": len(tools),
            "claims": len(claims),
            "oracle_calls": len(calls),
            "oracle_calls_clean": len(sequence),
        },
        "source": {"parquet_row": index, "task": task_id},
    }
    if hints:
        record["tool_param_hints"] = hints

    notes: list[str] = []
    if repaired:
        notes.append("claims_repaired")
    if hints:
        notes.append("tools_normalized_with_param_hints")
    return record, notes


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_report(path: Path, stats: CleanStats, out_path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# MCP-Atlas 数据清洗报告",
        "",
        f"- 输入: **{stats.input_rows}** 行",
        f"- 输出: **{stats.output_rows}** 行 → `{out_path.as_posix()}`",
        f"- 丢弃: **{len(stats.dropped)}** 行",
        f"- 修复 claims: **{len(stats.repaired_claims)}** 行",
        f"- 归一化工具清单: **{len(stats.normalized_tools)}** 行",
        f"- Oracle 越界调用: **{len(stats.oracle_anomalies)}** 次",
        f"- 重复 TASK id: **{len(stats.duplicate_ids)}**",
        "",
        "## 丢弃明细",
        "",
    ]
    if stats.dropped:
        lines += ["| 行 | TASK | 原因 |", "|---|---|---|"]
        lines += [f"| {x.row} | `{x.task_id}` | {x.kind}: {x.detail} |" for x in stats.dropped]
    else:
        lines.append("无——所有行都能清洗成可评测记录。")

    lines += ["", "## 修复明细", ""]
    if stats.repaired_claims:
        lines += ["| 行 | TASK | 说明 |", "|---|---|---|"]
        lines += [
            f"| {x.row} | `{x.task_id}` | {x.detail} |" for x in stats.repaired_claims
        ]
    else:
        lines.append("无。")

    lines += ["", "## 工具清单归一化", ""]
    if stats.normalized_tools:
        lines += ["| 行 | TASK | 说明 |", "|---|---|---|"]
        lines += [
            f"| {x.row} | `{x.task_id}` | {x.detail} |" for x in stats.normalized_tools
        ]
    else:
        lines.append("无。")

    lines += ["", "## Oracle 越界调用", ""]
    if stats.oracle_anomalies:
        lines += ["| 行 | TASK | 越界工具 |", "|---|---|---|"]
        lines += [
            f"| {x.row} | `{x.task_id}` | `{x.detail}` |" for x in stats.oracle_anomalies
        ]
        lines += [
            "",
            "处理方式：保留题目与工具清单，仅把越界调用从 Oracle 工具序列中剔除；",
            "越界记录保留在任务的 `oracle.anomalies` 里，便于追溯。",
        ]
    else:
        lines.append("无。")

    lines += [
        "",
        "## 口径说明",
        "",
        "- `ENABLED_TOOLS` 是这道题允许 Agent 看到的工具子集；评测时**只暴露这些工具**。",
        "- `TRAJECTORY` 只用于判分与诊断，**不会进入 Agent 的上下文**。",
        "- 缺 API key 的 server 不在清洗阶段删除，运行时记 `skipped`，不计入失败。",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    # 延迟导入：解析函数（parse_tools / parse_claims / extract_oracle）
    # 要能被单测导入，而单测环境不一定装 pyarrow。
    import pyarrow.parquet as pq

    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", required=True, help="MCP-Atlas.parquet 路径")
    parser.add_argument(
        "--out-dir",
        default="backend/data/mcp_atlas",
        help="输出目录（taskset.jsonl）",
    )
    parser.add_argument(
        "--report",
        default="docs/evals/mcp-atlas-cleaning.md",
        help="清洗报告 Markdown 路径",
    )
    args = parser.parse_args()

    dataset = Path(args.dataset)
    if not dataset.exists():
        raise SystemExit(f"数据集不存在: {dataset}")

    table = pq.read_table(dataset)
    rows = table.to_pylist()
    stats = CleanStats(input_rows=len(rows))
    seen: set[str] = set()
    records: list[dict[str, Any]] = []

    for index, row in enumerate(rows):
        task_id = str(row.get("TASK") or "").strip()
        try:
            record, notes = clean_row(row, index)
        except (ValueError, SyntaxError, json.JSONDecodeError) as exc:
            stats.dropped.append(
                RowAnomaly(index, task_id or "?", type(exc).__name__, str(exc))
            )
            continue

        if record["id"] in seen:
            stats.duplicate_ids.append(record["id"])
            continue
        seen.add(record["id"])

        if "claims_repaired" in notes:
            stats.repaired_claims.append(
                RowAnomaly(
                    index,
                    record["id"],
                    "claims_repaired",
                    "字符串字面量里的裸换行已转义",
                )
            )
        if "tools_normalized_with_param_hints" in notes:
            stats.normalized_tools.append(
                RowAnomaly(
                    index,
                    record["id"],
                    "tools_normalized",
                    f"{len(record.get('tool_param_hints', {}))} 个工具带参数提示",
                )
            )
        for anomaly in record["oracle"]["anomalies"]:
            stats.oracle_anomalies.append(
                RowAnomaly(
                    index,
                    record["id"],
                    "oracle_out_of_scope",
                    anomaly["tool"],
                )
            )
        records.append(record)

    stats.output_rows = len(records)
    out_path = Path(args.out_dir) / "taskset.jsonl"
    write_jsonl(out_path, records)
    write_report(Path(args.report), stats, out_path)

    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{stamp}] 输入 {stats.input_rows} 行 → 输出 {stats.output_rows} 行")
    print(f"[输出] {out_path}")
    print(f"[报告] {args.report}")
    print(
        f"[统计] 丢弃 {len(stats.dropped)} · 修复 claims {len(stats.repaired_claims)}"
        f" · 归一化 {len(stats.normalized_tools)}"
        f" · Oracle 越界 {len(stats.oracle_anomalies)}"
    )
    if stats.dropped:
        for item in stats.dropped:
            print(f"  [丢弃] row={item.row} task={item.task_id} {item.kind}: {item.detail}")


if __name__ == "__main__":
    main()
