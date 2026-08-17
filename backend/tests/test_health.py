"""Phase 1 冒烟测试：应用可导入、健康检查可访问。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/health")

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["app"] == "AgentMesh"
    assert data["version"] == "0.1.0"
