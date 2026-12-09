#!/bin/bash
# MCP-Atlas sandbox 启动脚本（容器内执行）。
#
# 背景：镜像里的 uvx server 在运行时解析依赖，2026-11 起 mcp 升到 2.x，
# `mcp.server.fastmcp.FastMCP` 被改名，导致 calculator / fetch / git / arxiv 等
# uvx server 直接起不来。这里给 uvx 包一层 `--constraint mcp<2`，钉回 v1 API。
#
# 用法（见 docs/superpowers/specs/2026-11-16-mcp-atlas-eval-design.md）：
#   docker run -d --rm --name mcp-atlas-env -p 1984:1984 \
#     -v E:/code/AgentMesh/backend/scripts/mcp_atlas_sandbox.sh:/tmp/sandbox.sh:ro \
#     --entrypoint /bin/bash agent-environment:latest /tmp/sandbox.sh
set -euo pipefail

printf 'mcp<2\n' > /tmp/mcp-constraints.txt

# 保留原二进制，uvx 调用统一加约束。
if [ ! -e /usr/local/bin/uvx.real ]; then
  mv /usr/local/bin/uvx /usr/local/bin/uvx.real
fi
cat > /usr/local/bin/uvx <<'EOF'
#!/bin/sh
exec /usr/local/bin/uvx.real --constraint /tmp/mcp-constraints.txt "$@"
EOF
chmod +x /usr/local/bin/uvx

# 生成 mcp_server_config.json，然后启动 agent-environment。
exec /agent-environment/entrypoint.sh uv run python -m uvicorn \
  agent_environment.main:app --host 0.0.0.0 --port 1984
