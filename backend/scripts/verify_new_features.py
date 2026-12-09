"""验证 Phase 15 新增能力（MCP / Skill / 记忆 / 压缩 / 动态编排）。

用法（先启动后端）：

    cd backend
    python -m scripts.verify_new_features --api
    python -m scripts.verify_new_features \
        --task "调用 mcp__echo__echo 工具把 hello 回显给我" --session verify-mcp

说明：
- ``--api`` 只做 API 冒烟（不花模型 token）：MCP 状态、Skill 目录、记忆 CRUD；
- ``--task`` 会创建并运行一个真实任务（花模型 token），打印工具调用、system、
  plan_update、final_answer 等事件，便于人工判断。
"""

from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

DEFAULT_BASE = "http://127.0.0.1:8000"
DEFAULT_WATCH = "tool_call,tool_result,system,plan_update,final_answer"


def _ok(condition: bool, message: str) -> bool:
    print(f"{'PASS' if condition else 'FAIL'}  {message}")
    return condition


def _print_event(event: dict) -> None:
    data = event.get("data") or {}
    kind = event.get("type")
    if kind == "tool_call":
        arguments = json.dumps(data.get("arguments"), ensure_ascii=False)
        print(f"  [{kind}] {data.get('name')} {arguments}")
    elif kind == "tool_result":
        value = data.get("error") or data.get("result")
        print(f"  [{kind}] {data.get('name')}: {str(value)[:300]}")
    elif kind == "system":
        name = data.get("event")
        detail = data.get("reason") or data.get("error") or ""
        extra = ""
        if name == "context_compacted":
            extra = (
                f" summarized_groups={data.get('summarized_groups')}"
                f" tokens={data.get('tokens_before')}→{data.get('tokens_after')}"
            )
        print(f"  [{kind}] {name}{(': ' + str(detail)) if detail else ''}{extra}")
    elif kind == "plan_update":
        print(
            f"  [{kind}] action={data.get('action')} plan={data.get('plan')} "
            f"reason={data.get('reason')}"
        )
    elif kind == "final_answer":
        print(f"  [{kind}] {str(data.get('content'))[:500]}")
    else:
        print(f"  [{kind}] {json.dumps(data, ensure_ascii=False)[:300]}")


def api_checks(client: httpx.Client) -> bool:
    print("\n== API 冒烟 ==")
    passed = True

    health = client.get("/api/health")
    passed &= _ok(health.status_code == 200, f"/api/health -> {health.json()}")

    servers = client.get("/api/mcp/servers").json()
    print(f"  MCP servers: {servers}")
    if not servers:
        print("  （MCP 未启用或没有配置 server；跳过工具检查）")
    else:
        passed &= _ok(any(s.get("connected") for s in servers), "至少一个 MCP server 已连接")
        connected = next((s for s in servers if s.get("connected")), None)
        if connected is not None:
            tools = client.get(f"/api/mcp/servers/{connected['name']}/tools").json()
            print(f"  MCP tools: {tools}")
            passed &= _ok(bool(tools.get("tools")), f"MCP server {connected['name']} 有工具")

    skills = client.get("/api/skills").json()
    print(f"  Skills: {[s['name'] for s in skills]}")
    if skills:
        detail = client.get(f"/api/skills/{skills[0]['name']}").json()
        passed &= _ok(bool(detail.get("instructions")), "Skill 能读到完整 instructions")

    stamp = str(int(time.time()))
    created = client.post(
        "/api/memories",
        json={
            "content": f"验证记忆 {stamp}",
            "scope": "global",
            "tags": ["verify"],
        },
    )
    passed &= _ok(created.status_code == 201, "POST /api/memories")
    memory_id = created.json().get("id") if created.status_code == 201 else None

    if memory_id:
        listed = client.get("/api/memories", params={"scope": "global", "query": stamp}).json()
        passed &= _ok(any(item["id"] == memory_id for item in listed), "GET /api/memories 能召回")
        deleted = client.delete(f"/api/memories/{memory_id}")
        passed &= _ok(deleted.status_code == 200, "DELETE /api/memories/{id}")
    return passed


def run_task(
    client: httpx.Client,
    *,
    goal: str,
    session_id: str | None,
    watch: set[str],
    timeout: float,
) -> bool:
    print(f"\n== 运行任务 ==\n  goal: {goal}\n  session: {session_id or '（无，global）'}")
    payload: dict = {"goal": goal}
    if session_id:
        payload["session_id"] = session_id
    task = client.post("/api/tasks", json=payload).json()
    task_id = task["id"]
    print(f"  task_id: {task_id}")

    run = client.post(f"/api/tasks/{task_id}/run")
    if run.status_code != 202:
        print(f"FAIL  启动任务: {run.status_code} {run.text}")
        return False

    deadline = time.time() + timeout
    events: list[dict] = []
    while time.time() < deadline:
        events = client.get(f"/api/tasks/{task_id}/events").json()
        if any(event.get("type") == "agent_run_end" for event in events):
            break
        time.sleep(0.5)

    if not events:
        print("FAIL  没有收到事件（检查模型 API key / 后端日志）")
        return False

    print(f"  事件数: {len(events)}")
    for event in events:
        if event.get("type") in watch:
            _print_event(event)

    final = next((e for e in events if e.get("type") == "final_answer"), None)
    return final is not None


def main() -> int:
    parser = argparse.ArgumentParser(description="验证 AgentMesh 新增能力")
    parser.add_argument("--base", default=DEFAULT_BASE, help="后端地址")
    parser.add_argument("--api", action="store_true", help="执行 API 冒烟检查（默认）")
    parser.add_argument("--task", help="创建并运行一个真实任务（花模型 token）")
    parser.add_argument("--session", default="verify-session", help="任务 session_id")
    parser.add_argument("--watch", default=DEFAULT_WATCH, help="要打印的事件类型，逗号分隔")
    parser.add_argument("--timeout", type=float, default=180.0, help="任务等待秒数")
    parser.add_argument(
        "--skip-api", action="store_true", help="只跑 --task，不做 API 冒烟"
    )
    args = parser.parse_args()

    watch = {item.strip() for item in args.watch.split(",") if item.strip()}
    passed = True
    try:
        with httpx.Client(base_url=args.base, timeout=30.0) as client:
            if not args.skip_api:
                passed &= api_checks(client)
            if args.task:
                passed &= run_task(
                    client,
                    goal=args.task,
                    session_id=args.session or None,
                    watch=watch,
                    timeout=args.timeout,
                )
    except httpx.ConnectError:
        print(f"无法连接 {args.base}，请先启动后端：python -m uvicorn app.main:app --reload")
        return 2

    print("\n结果:", "全部通过" if passed else "有失败项，请查看上面的 FAIL")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
