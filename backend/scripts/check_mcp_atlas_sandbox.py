"""MCP-Atlas sandbox 预检：工具名对齐 + 可运行任务数。

在跑 Agent 之前必须先回答两个问题：

1. 数据集里的工具名，沙箱 `/list-tools` 里是否都存在？
   如果不存在，评测会“静默少工具”，工具选对率的分母就错了。
2. 当前沙箱启用了哪些 server？哪些任务因为缺 server 必须跳过？
   跳过不是失败，但必须单独记账。

用法：

    python -m scripts.check_mcp_atlas_sandbox \
      --taskset backend/data/mcp_atlas/taskset.jsonl \
      --sandbox-url http://localhost:1984 \
      --out docs/evals/mcp-atlas-sandbox-preflight.md

只读：不会调用任何工具，只发 GET /enabled-servers 与 POST /list-tools。
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

from app.evaluator.mcp_atlas.sandbox import resolve_tool_name, tool_name_to_server


def load_taskset(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def enabled_servers(client: httpx.Client, base_url: str) -> list[str]:
    response = client.get(f"{base_url}/enabled-servers", timeout=180.0)
    response.raise_for_status()
    data = response.json()
    if isinstance(data, dict) and isinstance(data.get("servers"), list):
        return [str(item[0]) for item in data["servers"] if len(item) >= 2 and item[1] == "OK"]
    if isinstance(data, dict) and isinstance(data.get("enabled_servers"), list):
        return [str(item) for item in data["enabled_servers"]]
    raise ValueError(f"无法解析 /enabled-servers 响应: {data!r}")


def list_tools(client: httpx.Client, base_url: str) -> list[dict[str, Any]]:
    response = client.post(f"{base_url}/list-tools", timeout=180.0)
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, list):
        raise ValueError(f"/list-tools 应返回列表，实际 {type(data).__name__}")
    return [item for item in data if isinstance(item, dict) and item.get("name")]


def server_of(tool_name: str) -> str:
    """数据集工具名 ``<server>_<tool>`` 的 server 前缀（含别名）。"""
    return tool_name_to_server(tool_name)


def build_mapping(
    dataset_tools: set[str], sandbox_tools: dict[str, dict[str, Any]]
) -> tuple[dict[str, str], list[str]]:
    """数据集工具名 → 沙箱工具名。

    复用评测运行时的 ``resolve_tool_name``，保证预检和实际暴露的工具一致：
    只接受精确、同 server 忽略大小写、以及同 server 内唯一后缀匹配。
    """
    mapping: dict[str, str] = {}
    missing: list[str] = []
    for tool in sorted(dataset_tools):
        resolved = resolve_tool_name(tool, sandbox_tools)
        if resolved is None:
            missing.append(tool)
        else:
            mapping[tool] = resolved
    return mapping, missing


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--taskset", default="backend/data/mcp_atlas/taskset.jsonl"
    )
    parser.add_argument("--sandbox-url", default="http://localhost:1984")
    parser.add_argument("--out", default="docs/evals/mcp-atlas-sandbox-preflight.md")
    args = parser.parse_args()

    taskset_path = Path(args.taskset)
    if not taskset_path.exists():
        raise SystemExit(f"taskset 不存在: {taskset_path}（先跑 prepare_mcp_atlas.py）")

    rows = load_taskset(taskset_path)
    with httpx.Client() as client:
        servers = enabled_servers(client, args.sandbox_url)
        tools = list_tools(client, args.sandbox_url)

    sandbox_tools = {str(item["name"]): item for item in tools}
    dataset_tools = {tool for row in rows for tool in row.get("enabled_tools", [])}
    mapping, missing = build_mapping(dataset_tools, sandbox_tools)

    server_counter = Counter(server_of(tool) for tool in dataset_tools)
    runnable_rows: list[str] = []
    strict_rows: list[str] = []
    skipped: list[tuple[str, list[str], list[str]]] = []
    partial: list[tuple[str, list[str]]] = []

    for row in rows:
        enabled_tools = list(row.get("enabled_tools", []))
        task_enabled_servers = sorted({server_of(tool) for tool in enabled_tools})
        oracle_calls = (row.get("oracle") or {}).get("tool_calls") or []
        oracle_tools = [str(call.get("tool")) for call in oracle_calls]
        oracle_servers = sorted({server_of(tool) for tool in oracle_tools})

        # 官方口径：只看 Oracle 轨迹需要的 server 是否在线。
        missing_oracle_servers = [name for name in oracle_servers if name not in servers]
        missing_oracle_tools = [tool for tool in oracle_tools if tool not in mapping]
        # 严格口径：题目允许的工具必须全部存在（比官方更严，只作对照）。
        missing_enabled_tools = [tool for tool in enabled_tools if tool not in mapping]
        missing_enabled_servers = [
            name for name in task_enabled_servers if name not in servers
        ]

        if missing_oracle_servers or missing_oracle_tools:
            skipped.append(
                (
                    str(row.get("id")),
                    missing_oracle_servers,
                    missing_oracle_tools,
                )
            )
        else:
            runnable_rows.append(str(row.get("id")))
            if missing_enabled_tools or missing_enabled_servers:
                partial.append(
                    (
                        str(row.get("id")),
                        [f"{name} (server offline)" for name in missing_enabled_servers]
                        + missing_enabled_tools,
                    )
                )
            else:
                strict_rows.append(str(row.get("id")))

    lines = [
        "# MCP-Atlas sandbox 预检报告",
        "",
        f"- taskset: `{taskset_path.as_posix()}`",
        f"- sandbox: `{args.sandbox_url}`",
        f"- 在线 server: **{len(servers)}**",
        f"- `/list-tools` 工具数: **{len(sandbox_tools)}**",
        f"- 数据集工具数: **{len(dataset_tools)}**",
        f"- 工具名精确/唯一映射: **{len(mapping)}**",
        f"- 无法映射的工具: **{len(missing)}**",
        f"- 可运行任务（官方口径：Oracle server 在线）: **{len(runnable_rows)} / {len(rows)}**",
        f"- 严格可运行（题目允许的工具全部存在）: **{len(strict_rows)} / {len(rows)}**",
        f"- 可运行但缺部分非 Oracle 工具: **{len(partial)}** 条（会记录，不跳过）",
        "",
        "## 在线 server",
        "",
        "`" + "`, `".join(sorted(servers)) + "`",
        "",
        "## 数据集 server 分布",
        "",
        "| server | 出现工具数 |",
        "|---|---|",
    ]
    lines += [f"| {name} | {count} |" for name, count in server_counter.most_common()]

    lines += ["", "## 无法映射的工具", ""]
    if missing:
        lines += ["| 工具名 | 建议 |", "|---|---|"]
        for tool in missing[:100]:
            lines.append(f"| `{tool}` | 检查 sandbox 是否返回同名工具 / 补 alias |")
        if len(missing) > 100:
            lines.append(f"| ... | 其余 {len(missing) - 100} 个省略 |")
    else:
        lines.append("无——数据集的工具名都能在 sandbox 找到。")

    lines += ["", "## 可运行但缺非 Oracle 工具", ""]
    if partial:
        lines += ["| task | 缺失的 enabled 工具/ server（不阻塞） |", "|---|---|"]
        for task_id, missing_items in partial[:100]:
            lines.append(
                f"| `{task_id}` | {', '.join(missing_items[:8]) or '-'} |"
            )
        if len(partial) > 100:
            lines.append(f"| ... | 其余 {len(partial) - 100} 条省略 |")
        lines += [
            "",
            "处理方式：官方口径只看 Oracle 轨迹需要的 server。",
            "这些任务仍可运行，但 Agent 看到的工具会比数据集 `ENABLED_TOOLS` 少；"
            "评测结果里会记录 `missing_enabled_tools`，不静默丢弃。",
        ]
    else:
        lines.append("无——所有可运行任务的 enabled 工具都齐全。")

    lines += ["", "## 被跳过的任务", ""]
    if skipped:
        lines += ["| task | 缺 Oracle server | 缺 Oracle 工具 |", "|---|---|---|"]
        for task_id, missing_servers, missing_tools in skipped[:100]:
            lines.append(
                f"| `{task_id}` | {', '.join(missing_servers) or '-'} |"
                f" {', '.join(missing_tools[:5]) or '-'} |"
            )
        if len(skipped) > 100:
            lines.append(f"| ... | 其余 {len(skipped) - 100} 条省略 |")
    else:
        lines.append("无——所有任务都可运行。")

    lines += [
        "",
        "## 口径",
        "",
        "- 可运行 = **Oracle 轨迹需要的 server 在线** 且 **Oracle 工具名可映射**（官方口径）。",
        "- 严格可运行 = 题目 `ENABLED_TOOLS` 全部存在；这个口径更保守，只作对照。",
        "- `skipped` 不是失败：缺 key/server 的任务不计入成功率分母。",
        "- 缺非 Oracle 工具不阻塞任务，但会在结果里记录 `missing_enabled_tools`；",
        "  `--strict` 下才要求全部工具存在。",
        "",
    ]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")

    print(f"[预检] server={len(servers)} tools={len(sandbox_tools)}")
    print(f"[预检] 数据集工具 {len(dataset_tools)}，可映射 {len(mapping)}，缺 {len(missing)}")
    print(
        f"[预检] 可运行任务（官方口径）{len(runnable_rows)} / {len(rows)}"
        f" · 严格 {len(strict_rows)} · 部分缺工具 {len(partial)}"
    )
    print(f"[报告] {out}")
    if missing:
        print("[缺失工具]", ", ".join(missing[:20]), "..." if len(missing) > 20 else "")


if __name__ == "__main__":
    main()
