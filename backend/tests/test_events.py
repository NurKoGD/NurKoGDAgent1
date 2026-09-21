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
