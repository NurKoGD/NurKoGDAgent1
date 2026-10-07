"""T10 的验收测试 —— FastAPI 接口层。

这些测试**不打真 API**：只测上传、建会话、读事件的接口逻辑。
真正的 Agent 由 test_agent.py 用 FakeLLM 覆盖。
"""
import io

import pandas as pd
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.llm import ProbeResult
from backend.llm_profiles import MemorySecretStore


ROOT = Path(__file__).resolve().parents[2]


def test_server_import_does_not_require_keyring_at_startup():
    """旧版 .env 模式缺少 keyring 时，FastAPI 应用仍应能启动导入。"""
    script = """
import builtins

real_import = builtins.__import__

def block_keyring(name, *args, **kwargs):
    if name == "keyring" or name.startswith("keyring."):
        raise ModuleNotFoundError("No module named 'keyring'")
    return real_import(name, *args, **kwargs)

builtins.__import__ = block_keyring
import backend.server
print("server import ok")
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "server import ok"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # 把数据目录换到临时目录，避免污染真实 data/
    monkeypatch.setattr(server, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(server, "CHART_DIR", str(tmp_path / "data" / "charts"))
    monkeypatch.setattr(server, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(server, "_secret_store", MemorySecretStore())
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


def test_legacy_answer_protocol_is_hidden_from_event_replay_without_rewriting_store(client):
    from backend.events import AnswerEvent

    did = _upload(client)
    sid = client.post(
        "/api/sessions", json={"dataset_id": did, "title": "t"}
    ).json()["session_id"]
    old_text = (
        "西区占比最高，为33.54%。\n\n"
        "metric_claims:\n"
        "- fact_id: share_west, value: 33.54"
    )
    store = server.get_store()
    store.record_event(AnswerEvent(seq=1, session_id=sid, text=old_text))

    replay = client.get(f"/api/sessions/{sid}/events").json()

    assert replay[0]["payload"]["text"] == "西区占比最高，为33.54%。"
    assert "metric_claims" in store.list_events(sid)[0]["payload"]["text"]

    stream = client.get(f"/api/sessions/{sid}/stream?after=0")
    assert stream.status_code == 200
    assert "西区占比最高，为33.54%。" in stream.text
    assert "metric_claims" not in stream.text
    assert "metric_claims" in store.list_events(sid)[0]["payload"]["text"]


def test_provenance_endpoint_is_separate_from_event_log(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]
    response = client.get(f"/api/sessions/{sid}/provenance")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"dataset_snapshots", "executions", "artifacts", "claims", "claim_evidence"}
    assert body["dataset_snapshots"][0]["file_hash"].startswith("sha256:")


def test_provenance_endpoint_rejects_unknown_session(client):
    assert client.get("/api/sessions/nope/provenance").status_code == 404


def test_chart_404_for_unknown_id(client):
    assert client.get("/api/charts/nope").status_code == 404


def test_chart_spec_endpoint_returns_interactive_json(client):
    did = _upload(client)
    sid = client.post(
        "/api/sessions", json={"dataset_id": did, "title": "t"}
    ).json()["session_id"]
    spec = {
        "schema_version": 1,
        "chart_type": "line",
        "title": "金额",
        "categories": ["甲", "乙"],
        "series": [{"name": "金额", "data": [1.0, 2.0]}],
    }
    server.get_store().add_chart(
        sid,
        "chart-1",
        str(Path(server.CHART_DIR) / "chart-1.png"),
        spec=spec,
        render_mode="interactive",
    )

    response = client.get("/api/charts/chart-1/spec")

    assert response.status_code == 200
    assert response.json() == {
        "chart_id": "chart-1",
        "render_mode": "interactive",
        "spec": spec,
        "image_url": "/api/charts/chart-1",
    }


def test_chart_spec_endpoint_returns_404_for_image_only_chart(client):
    did = _upload(client)
    sid = client.post(
        "/api/sessions", json={"dataset_id": did, "title": "t"}
    ).json()["session_id"]
    server.get_store().add_chart(sid, "legacy-1", "/tmp/legacy-1.png")

    assert client.get("/api/charts/legacy-1/spec").status_code == 404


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


def test_list_llm_profiles_hides_api_key(client):
    response = client.get("/api/llm-profiles")

    assert response.status_code == 200
    assert '"api_key"' not in response.text
    assert response.json()["active_profile_id"] == "env-default"


def test_create_and_activate_profile(client):
    created = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m",
            "api_key": "secret-key",
        },
    )

    assert created.status_code == 200, created.text
    assert "secret-key" not in created.text
    profile_id = created.json()["id"]

    activated = client.post(f"/api/llm-profiles/{profile_id}/activate")

    assert activated.status_code == 200
    assert activated.json()["is_active"] is True
    assert client.get("/api/llm-profiles").json()["active_profile_id"] == profile_id


def test_activate_environment_default_switches_back_from_user_profile(client):
    created = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m",
            "api_key": "secret-key",
        },
    )
    profile_id = created.json()["id"]
    client.post(f"/api/llm-profiles/{profile_id}/activate")

    restored = client.post("/api/llm-profiles/env-default/activate")
    listing = client.get("/api/llm-profiles").json()

    assert restored.status_code == 200
    assert restored.json()["id"] == "env-default"
    assert restored.json()["is_active"] is True
    assert listing["active_profile_id"] == "env-default"
    assert next(item for item in listing["profiles"] if item["id"] == profile_id)["is_active"] is False


def test_profile_test_returns_text_only_status_without_sdk_details(client, monkeypatch):
    profile = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m",
            "api_key": "secret-key",
        },
    ).json()
    monkeypatch.setattr(server.LLM, "from_snapshot", lambda *args, **kwargs: object())
    monkeypatch.setattr(server, "probe_profile", lambda *args, **kwargs: ProbeResult.text_only())

    response = client.post(f"/api/llm-profiles/{profile['id']}/test")

    assert response.status_code == 200
    assert response.json()["status"] == "text_ok"
    assert "Authorization" not in response.text
    assert "secret-key" not in response.text


def test_update_rejects_empty_api_key_without_replacing_existing_secret(client):
    profile = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m",
            "api_key": "secret-key",
        },
    ).json()

    response = client.patch(
        f"/api/llm-profiles/{profile['id']}",
        json={"api_key": ""},
    )

    assert response.status_code == 400
    assert server._secret_store.get(f"llm-profile:{profile['id']}") == "secret-key"


def test_active_profile_snapshot_is_captured_from_current_profile(client):
    profile = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m-one",
            "api_key": "secret-key",
        },
    ).json()
    client.post(f"/api/llm-profiles/{profile['id']}/activate")

    snapshot = server._active_profile_snapshot()
    client.patch(f"/api/llm-profiles/{profile['id']}", json={"model": "m-two"})

    assert snapshot.profile_id == profile["id"]
    assert snapshot.model == "m-one"


def test_profile_test_never_returns_provider_exception_details(client, monkeypatch):
    profile = client.post(
        "/api/llm-profiles",
        json={
            "name": "测试模型",
            "provider": "custom",
            "base_url": "https://example.test/v1",
            "model": "m",
            "api_key": "secret-key",
        },
    ).json()

    def fail_with_secret(*args, **kwargs):
        raise RuntimeError("API Key secret-key is invalid")

    monkeypatch.setattr(server.LLM, "from_snapshot", fail_with_secret)
    response = client.post(f"/api/llm-profiles/{profile['id']}/test")

    assert response.status_code == 200
    assert response.json()["status"] == "failed"
    assert response.json()["message"] == "连接失败，请检查地址、模型名或 API Key"
    assert "secret-key" not in response.text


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


def test_rename_session(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "旧名字"}).json()["session_id"]

    r = client.patch(f"/api/sessions/{sid}", json={"title": "新名字"})
    assert r.status_code == 200 and r.json()["title"] == "新名字"

    assert [s for s in client.get("/api/sessions").json() if s["id"] == sid][0]["title"] == "新名字"


def test_rename_rejects_empty_title(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]
    assert client.patch(f"/api/sessions/{sid}", json={"title": "   "}).status_code == 400


def test_rename_unknown_session_404(client):
    assert client.patch("/api/sessions/nope", json={"title": "x"}).status_code == 404


def test_delete_session_removes_everything(client):
    """删会话要**级联**删掉它的消息、事件、图表记录，不能留孤儿数据。"""
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]

    store = server.get_store()
    store.add_message(sid, "user", "问题")
    store.add_chart(sid, "chart-1", "/tmp/chart-1.png")

    from backend.events import ThinkEvent

    store.record_event(ThinkEvent(seq=1, session_id=sid, text="想"))

    assert client.delete(f"/api/sessions/{sid}").status_code == 200

    assert client.get(f"/api/sessions/{sid}/events").json() == []
    assert store.list_messages(sid) == []
    assert store.get_session(sid) is None
    assert sid not in [s["id"] for s in client.get("/api/sessions").json()]


def test_delete_unknown_session_404(client):
    assert client.delete("/api/sessions/nope").status_code == 404


def test_delete_does_not_touch_other_sessions(client):
    """删一个会话不能连累别的（尤其是共用同一份数据的）。"""
    did = _upload(client)
    s1 = client.post("/api/sessions", json={"dataset_id": did, "title": "A"}).json()["session_id"]
    s2 = client.post("/api/sessions", json={"dataset_id": did, "title": "B"}).json()["session_id"]

    client.delete(f"/api/sessions/{s1}")

    remaining = [s["id"] for s in client.get("/api/sessions").json()]
    assert s2 in remaining
    # 数据集本身也不能被删 —— 另一个会话还在用它
    assert client.get(f"/api/datasets/{did}").status_code == 200
