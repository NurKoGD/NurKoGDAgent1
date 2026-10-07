"""T9 的验收测试 —— 存储层。"""
import pytest

from backend.events import AnswerEvent, ThinkEvent
from backend.store import Store


@pytest.fixture
def store(tmp_path):
    s = Store(str(tmp_path / "t.db"))
    yield s
    s.close()


@pytest.fixture
def sid(store):
    """建好一个数据集 + 一个会话，返回会话 id。"""
    did = store.create_dataset("d", "s.csv", {"row_count": 3}, "/tmp/s.csv")
    return store.create_session(did, "会话一")


def test_create_and_get_dataset(store):
    did = store.create_dataset("销售", "s.csv", {"row_count": 3}, "/tmp/s.csv")
    ds = store.get_dataset(did)
    assert ds["name"] == "销售"
    assert ds["schema"]["row_count"] == 3


def test_get_missing_dataset_returns_none(store):
    assert store.get_dataset("nope") is None


def test_create_and_list_sessions(store):
    did = store.create_dataset("d", "s.csv", {}, "/tmp/s.csv")
    session_id = store.create_session(did, "会话一")
    sessions = store.list_sessions()
    assert len(sessions) == 1
    assert sessions[0]["id"] == session_id
    assert sessions[0]["title"] == "会话一"


def test_messages_roundtrip(store, sid):
    store.add_message(sid, "user", "你好")
    store.add_message(sid, "assistant", "在的")
    msgs = store.list_messages(sid)
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_record_and_list_events(store, sid):
    store.record_event(ThinkEvent(seq=1, session_id=sid, text="想"))
    store.record_event(AnswerEvent(seq=2, session_id=sid, text="答"))
    events = store.list_events(sid)
    assert len(events) == 2
    assert events[0]["type"] == "think"
    assert events[1]["payload"]["text"] == "答"


def test_list_events_after_seq(store, sid):
    """断线重连的补发能力：只取 seq 大于给定值的。"""
    for i in range(1, 5):
        store.record_event(ThinkEvent(seq=i, session_id=sid, text=f"t{i}"))
    assert len(store.list_events(sid, after_seq=2)) == 2
    assert store.list_events(sid, after_seq=2)[0]["seq"] == 3


def test_chart_roundtrip(store, sid):
    store.add_chart(sid, "abc123", "/tmp/abc123.png")
    assert store.get_chart("abc123")["file_path"] == "/tmp/abc123.png"


def test_chart_roundtrip_with_interactive_spec(store, sid):
    spec = {
        "schema_version": 1,
        "chart_type": "bar",
        "title": "金额",
        "categories": ["甲", "乙"],
        "series": [{"name": "金额", "data": [10.0, 20.0]}],
        "unit": "元",
    }
    store.add_chart(
        sid,
        "interactive-1",
        "/tmp/interactive-1.png",
        spec=spec,
        render_mode="interactive",
    )

    chart = store.get_chart("interactive-1")
    assert chart["render_mode"] == "interactive"
    assert chart["spec"] == spec


def test_old_image_chart_roundtrip_has_no_spec(store, sid):
    store.add_chart(sid, "legacy-1", "/tmp/legacy-1.png")
    chart = store.get_chart("legacy-1")
    assert chart["render_mode"] == "image"
    assert chart["spec"] is None


def test_get_missing_chart_returns_none(store):
    assert store.get_chart("nope") is None


def _profile_args(name="测试模型", model="m"):
    return {
        "name": name,
        "provider": "custom",
        "base_url": "https://example.test/v1",
        "model": model,
    }


def test_profile_crud_does_not_store_api_key(store):
    profile_id = store.create_llm_profile(**_profile_args())

    profile = store.get_llm_profile(profile_id)
    columns = {
        row["name"]
        for row in store.conn.execute("PRAGMA table_info(llm_profile)").fetchall()
    }

    assert profile["name"] == "测试模型"
    assert "api_key" not in profile
    assert "api_key" not in columns


def test_activate_llm_profile_leaves_only_one_active(store):
    first = store.create_llm_profile(**_profile_args("第一个", "m1"))
    second = store.create_llm_profile(**_profile_args("第二个", "m2"))

    store.activate_llm_profile(second)

    assert store.get_active_llm_profile()["id"] == second
    assert store.get_llm_profile(first)["is_active"] == 0


def test_deactivate_llm_profiles_restores_environment_fallback(store):
    first = store.create_llm_profile(**_profile_args("第一个", "m1"))
    store.activate_llm_profile(first)

    store.deactivate_llm_profiles()

    assert store.get_active_llm_profile() is None
    assert store.get_llm_profile(first)["is_active"] == 0


def test_delete_active_profile_returns_fallback_candidate(store):
    first = store.create_llm_profile(**_profile_args("第一个", "m1"))
    second = store.create_llm_profile(**_profile_args("第二个", "m2"))
    store.activate_llm_profile(first)

    store.delete_llm_profile(first)

    assert store.get_active_llm_profile()["id"] == second
