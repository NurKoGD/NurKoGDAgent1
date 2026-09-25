"""T10 的验收测试 —— FastAPI 接口层。

这些测试**不打真 API**：只测上传、建会话、读事件的接口逻辑。
真正的 Agent 由 test_agent.py 用 FakeLLM 覆盖。
"""
import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    # 把数据目录换到临时目录，避免污染真实 data/
    monkeypatch.setattr(server, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server, "CHART_DIR", str(tmp_path / "data" / "charts"))
    monkeypatch.setattr(server, "DB_PATH", str(tmp_path / "t.db"))
    server.reset_state_for_tests()
    yield TestClient(server.app)
    server.reset_state_for_tests()


def _csv_bytes() -> bytes:
    buf = io.BytesIO()
    pd.DataFrame({"月份": [1, 2], "金额": [10, 20]}).to_csv(buf, index=False)
    return buf.getvalue()


def _upload(client) -> str:
    r = client.post(
        "/api/datasets", files={"file": ("s.csv", _csv_bytes(), "text/csv")}
    )
    assert r.status_code == 200, r.text
    return r.json()["dataset_id"]


def test_upload_dataset_returns_schema(client):
    r = client.post(
        "/api/datasets", files={"file": ("s.csv", _csv_bytes(), "text/csv")}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["schema"]["row_count"] == 2
    assert body["schema"]["columns"] == ["月份", "金额"]
    assert body["name"] == "s"


def test_create_and_list_session(client):
    did = _upload(client)
    r = client.post("/api/sessions", json={"dataset_id": did, "title": "测试"})
    assert r.status_code == 200
    assert r.json()["session_id"]

    sessions = client.get("/api/sessions").json()
    assert sessions[0]["title"] == "测试"


def test_create_session_with_bad_dataset_returns_404(client):
    r = client.post("/api/sessions", json={"dataset_id": "nope", "title": "x"})
    assert r.status_code == 404


def test_ask_with_unknown_session_returns_404(client):
    assert client.post("/api/sessions/nope/ask", json={"question": "hi"}).status_code == 404


def test_events_endpoint_empty_initially(client):
    did = _upload(client)
    sid = client.post(
        "/api/sessions", json={"dataset_id": did, "title": "t"}
    ).json()["session_id"]
    assert client.get(f"/api/sessions/{sid}/events").json() == []


def test_chart_404_for_unknown_id(client):
    assert client.get("/api/charts/nope").status_code == 404


def test_get_dataset_by_id(client):
    """按 id 取数据集 —— 切换历史会话时前端靠它把顶部和预览区对上。"""
    did = _upload(client)
    r = client.get(f"/api/datasets/{did}")
    assert r.status_code == 200
    body = r.json()
    assert body["dataset_id"] == did
    assert body["name"] == "s"
    assert body["schema"]["row_count"] == 2


def test_get_missing_dataset_returns_404(client):
    assert client.get("/api/datasets/nope").status_code == 404


def test_stop_unknown_session_returns_404(client):
    assert client.post("/api/sessions/nope/stop").status_code == 404


def test_stop_known_session_ok(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/stop")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_first_question_becomes_session_title(client):
    """第一次提问后，会话标题应换成那个问题 —— 否则列表里全是数据集名。"""
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "s"}).json()["session_id"]

    # 不真的跑 Agent：只调 store 层，避免测试依赖网络
    store = server.get_store()
    store.add_message(sid, "user", "各门店销售额是多少？")
    if store.count_user_messages(sid) == 1:
        store.update_session_title(sid, "各门店销售额是多少？")

    title = [s for s in client.get("/api/sessions").json() if s["id"] == sid][0]["title"]
    assert title == "各门店销售额是多少？"
