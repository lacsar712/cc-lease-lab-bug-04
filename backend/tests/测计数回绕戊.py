"""接口级互证：回收计数、列表与互证三处都不得出现假零。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(隔离库, 堆匣):
    from app.factory import create_app

    堆匣(256)
    c = TestClient(create_app())
    r = c.post("/api/登录", json={"账号": "admin", "密码": "123456"})
    assert r.status_code == 200
    return c


def test_计数接口不得回绕假零(client):
    r = client.get("/api/回收/计数")
    assert r.status_code == 200
    body = r.json()
    assert body["待回收计数"] == 256
    assert body["真值"] == 256
    assert body["回绕"] is False
    assert body["灯"] == "计数已亮"


def test_列表与详情的计数一致(client):
    rows = client.get("/api/回收").json()
    待回收 = [r for r in rows if r["状态"] == "待回收"]
    assert len(待回收) == 256
    assert {r["待回收计数"] for r in 待回收} == {256}
    assert all(r["计数回绕"] is False for r in 待回收)
    assert all(r["待回收计数"] != 0 for r in 待回收)


def test_互证读到真计数(client):
    rep = client.post("/api/互证/跑").json()
    assert rep["待回收数"] == 256
    assert rep["是否全部对齐"] is True
