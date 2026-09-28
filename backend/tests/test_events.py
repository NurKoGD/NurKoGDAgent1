import json

from backend.events import AnswerEvent, ObservationEvent, ToolCallEvent


def test_answer_event_has_type_and_seq():
    e = AnswerEvent(seq=1, session_id="s1", text="done")
    assert e.type == "answer"
    assert e.seq == 1
    assert e.session_id == "s1"


def test_tool_call_event_carries_args():
    e = ToolCallEvent(seq=2, session_id="s1", tool="run_python", args={"code": "1+1"})
    assert e.tool == "run_python"
    assert e.args == {"code": "1+1"}


def test_observation_event_defaults_chart_id_to_none():
    e = ObservationEvent(seq=3, session_id="s1", ok=True, result="2")
    assert e.chart_id is None


def test_to_sse_returns_event_name_and_json_payload():
    e = AnswerEvent(seq=4, session_id="s1", text="hi")
    name, data = e.to_sse()
    assert name == "answer"
    payload = json.loads(data)
    assert payload["text"] == "hi"
    assert payload["seq"] == 4


def test_answer_event_substitution_defaults():
    """老数据（数据库里存的）没有这些字段，默认值必须让它安全退化。"""
    e = AnswerEvent(seq=1, session_id="s", text="你好")
    assert e.substituted_count == 0
    assert e.placeholder_errors == []
    assert e.bare_numbers == []
    assert e.revisions == 0


def test_answer_event_substitution_roundtrip():
    e = AnswerEvent(
        seq=1,
        session_id="s",
        text="占比 10.11%",
        substituted_count=3,
        placeholder_errors=["{{june}} → NameError"],
        bare_numbers=["9.7"],
        revisions=0,
    )
    back = AnswerEvent.model_validate_json(e.model_dump_json())
    assert back.substituted_count == 3
    assert back.placeholder_errors == ["{{june}} → NameError"]
    assert back.bare_numbers == ["9.7"]
