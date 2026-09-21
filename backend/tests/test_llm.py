"""T3 的验收测试 —— LLM 封装与 FakeLLM。

你需要让这 3 个测试变绿。实现时请遵守 Interfaces 里声明的签名。
"""
from backend.llm import FakeLLM, Reply, ToolCall


def test_fake_llm_returns_scripted_replies_in_order():
    script = [
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="答案是 42", tool_calls=[]),
    ]
    llm = FakeLLM(script)

    first = llm.chat([{"role": "user", "content": "hi"}])
    assert first.tool_calls[0].name == "inspect_data"
    assert first.content is None

    second = llm.chat([{"role": "user", "content": "hi"}])
    assert second.content == "答案是 42"
    assert second.tool_calls == []


def test_fake_llm_records_each_call_messages():
    llm = FakeLLM([Reply(content="ok", tool_calls=[])])
    msgs = [{"role": "user", "content": "问题"}]
    llm.chat(msgs)
    assert llm.calls[0] == msgs
    assert len(llm.calls) == 1


def test_fake_llm_exhausted_script_raises():
    llm = FakeLLM([])
    try:
        llm.chat([])
    except IndexError:
        return
    raise AssertionError("should have raised IndexError")
