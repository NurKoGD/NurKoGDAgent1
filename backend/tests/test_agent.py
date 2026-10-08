"""T6 的验收测试 —— Agent 主循环。★ 项目心脏

契约：
  - agent.py 导出 RunContext(session_id, tool_ctx, max_steps) / build_system_prompt(df)
    / run_analysis(question, llm, ctx) -> Iterator[Event]
  - run_analysis 是**生成器**，逐条 yield 事件（不是 return 列表）
  - seq 从 1 开始单调递增
  - assistant 的 tool_calls 消息与 tool 结果消息**必须成对追加**
  - 模型不再请求工具即视为完成；达到 max_steps 则 yield StoppedEvent
"""
import pandas as pd
import pytest

from backend.agent import RunContext, build_system_prompt, run_analysis
from backend.chart_intent import detect_chart_intent
from backend.events import (
    AnswerEvent,
    ObservationEvent,
    StoppedEvent,
    ThinkEvent,
    ToolCallEvent,
)
from backend.store import Store
from backend.llm import FakeLLM, Reply, ToolCall
from backend.sandbox import Sandbox
from backend.tools import RunPythonTool, ToolContext


@pytest.fixture
def ctx(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return RunContext(
        session_id="s1",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df=df, chart_dir=tmp_path)),
        max_steps=5,
    )


def types_of(events):
    return [e.type for e in events]


def test_immediate_answer_needs_no_tool(ctx):
    llm = FakeLLM([Reply(content="你好", tool_calls=[])])
    events = list(run_analysis("你好", llm, ctx))
    # 事件流是自描述的：问题 → 结论
    assert types_of(events) == ["question", "answer"]
    assert events[0].text == "你好"
    assert events[1].text == "你好"


def test_tool_call_cycle_then_answer(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="答案是 3 月", tool_calls=[]),
    ])
    events = list(run_analysis("哪个月最高", llm, ctx))
    assert types_of(events) == ["question", "tool_call", "observation", "answer"]
    obs = events[2]
    assert obs.ok is True
    assert "金额" in obs.result


def test_plain_question_blocks_model_requested_chart(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={
                "code": (
                    "import matplotlib.pyplot as plt\n"
                    "plt.plot([1, 2, 3])\n"
                    "publish_chart(chart_type='line', title='金额', "
                    "categories=['甲','乙','丙'], "
                    "series=[{'name':'金额','data':[1,2,3]}])\n"
                    "save_chart()"
                ),
            },
        )]),
        Reply(content="哪个月最好是 6 月。", tool_calls=[]),
    ])

    events = list(run_analysis("哪个月卖得最好？", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is True
    assert observation.chart_id is None
    assert list(ctx.tool_ctx.sandbox.chart_dir.glob("*.png")) == []


def test_ambiguous_chart_request_returns_clarification_without_tool_calls(ctx):
    llm = FakeLLM([])
    events = list(run_analysis("展示销售情况", llm, ctx))

    answers = [event for event in events if isinstance(event, AnswerEvent)]
    assert len(answers) == 1
    assert "是否希望生成图表" in answers[0].text
    assert llm.calls == []


def test_existing_chart_analysis_does_not_create_new_chart(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={"code": (
                "publish_chart(chart_type='bar', title='销售额', "
                "categories=['甲','乙'], "
                "series=[{'name':'销售额','data':[10,20]}])"
            )},
        )]),
        Reply(content="图表中乙最高。", tool_calls=[]),
    ])

    events = list(run_analysis("图表中哪个月份最高", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is True
    assert observation.chart_id is None
    assert "分析已有图表" in observation.result


def test_explicit_chart_question_allows_model_requested_chart(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={
                "code": (
                    "import matplotlib.pyplot as plt\n"
                    "plt.plot([1, 2, 3])\n"
                    "publish_chart(chart_type='line', title='金额', "
                    "categories=['甲','乙','丙'], "
                    "series=[{'name':'金额','data':[1,2,3]}])\n"
                    "save_chart()"
                ),
            },
        )]),
        Reply(content="图表已生成。", tool_calls=[]),
    ])

    events = list(run_analysis("请把金额画成折线图。", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is True
    assert observation.chart_id is not None
    assert list(ctx.tool_ctx.sandbox.chart_dir.glob("*.png"))


def test_donut_follow_up_allows_pie_chart_generation(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={
                "code": (
                    "publish_chart(chart_type='pie', title='门店销售占比', "
                    "categories=['西区','东区','北区'], "
                    "series=[{'name':'销售额','data':[10,20,30]}])"
                ),
            },
        )]),
        Reply(content="已生成环形图。", tool_calls=[]),
    ])

    events = list(run_analysis("那你用环形图给我展示吧", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is True
    assert observation.chart_id is not None
    assert "未明确要求绘图" not in observation.result


def test_explicit_chart_type_is_included_in_turn_prompt(ctx):
    intent = detect_chart_intent("各个月份商品销售的饼状图")
    prompt = build_system_prompt(ctx.tool_ctx.df, intent)

    assert "指定类型为 pie" in prompt
    assert "必须使用 pie" in prompt


def test_agent_rejects_chart_type_different_from_user_request(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={"code": (
                "publish_chart(chart_type='line', title='销售额', "
                "categories=['甲','乙'], "
                "series=[{'name':'销售额','data':[10,20]}])"
            )},
        )]),
        Reply(content="已按要求处理。", tool_calls=[]),
    ])

    events = list(run_analysis("各个月份商品销售的饼状图", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is False
    assert "用户明确要求的是 pie" in observation.result
    assert "当前提交的是 line" in observation.result


def test_assistant_and_tool_messages_are_paired(ctx):
    """消息必须成对追加，否则 API 报错。这是最容易踩的坑。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="完成", tool_calls=[]),
    ])
    list(run_analysis("问题", llm, ctx))
    second_call_messages = llm.calls[1]
    roles = [m["role"] for m in second_call_messages]
    assert roles == ["system", "user", "assistant", "tool"]
    assert second_call_messages[3]["tool_call_id"] == "c1"


def test_self_correction_after_error(ctx):
    """代码报错后 Agent 应能看到 traceback 并重试。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[
            ToolCall(id="c1", name="run_python", args={"code": "data['错列'].sum()"})
        ]),
        Reply(content=None, tool_calls=[
            ToolCall(id="c2", name="run_python", args={"code": "data['金额'].sum()"})
        ]),
        Reply(content="合计 11600", tool_calls=[]),
    ])
    events = list(run_analysis("总额", llm, ctx))
    observations = [e for e in events if isinstance(e, ObservationEvent)]
    assert observations[0].ok is False
    assert "KeyError" in observations[0].result
    assert observations[1].ok is True
    assert events[-1].type == "answer"


def test_repeated_tool_errors_force_answer_before_max_steps(ctx):
    ctx.max_steps = 10
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python", args={"code": "import inspect"}
        )]),
        Reply(content=None, tool_calls=[ToolCall(
            id="c2", name="run_python", args={"code": "import tool_utils"}
        )]),
        Reply(content=None, tool_calls=[ToolCall(
            id="c3", name="run_python", args={"code": "import inspect"}
        )]),
        Reply(content="根据已有信息，暂时无法可靠判断。", tool_calls=[]),
    ])

    events = list(run_analysis("哪个月卖得最好", llm, ctx))

    answers = [event for event in events if isinstance(event, AnswerEvent)]
    assert len(answers) == 1
    assert answers[0].recovery_limited is True
    assert len([event for event in events if isinstance(event, ToolCallEvent)]) == 3


def test_tool_error_recovery_guides_model_away_from_inspect(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python", args={"code": "import inspect"}
        )]),
        Reply(content="已得到结果。", tool_calls=[]),
    ])

    list(run_analysis("哪个月卖得最好", llm, ctx))

    retry_messages = llm.calls[1]
    recovery_text = "\n".join(message.get("content", "") for message in retry_messages)
    assert "不要通过 inspect" in recovery_text
    assert "metric_id" in recovery_text


def test_max_steps_produces_stopped_event(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id=f"c{i}", name="inspect_data", args={})])
        for i in range(10)
    ])
    events = list(run_analysis("问题", llm, ctx))
    assert isinstance(events[-1], StoppedEvent)
    assert events[-1].reason == "max_steps"
    assert sum(1 for e in events if isinstance(e, ToolCallEvent)) == 5


# ══════════════════════════════════════════════════════════════
# 步数跑满之后怎么办 —— 逼模型用已有信息作答
#
# ⚠️ 真实踩过的坑：用户问「哪三个月比较差，为什么」，
#    模型一路深挖（门店 → 支付方式 → 客单价 → 单价 → 件数……），
#    10 步跑满，然后**什么都没给**。
#    实测：13 秒、10 次工具调用、0 个结论 —— 它明明已经掌握了大部分信息。
#
# 根因：「为什么」是开放式问题，没有终止条件。ReAct 循环里"什么时候停"
#       是模型自己决定的，遇到开放式问题它就停不下来。
# ══════════════════════════════════════════════════════════════


def _exhaust_steps(n: int) -> list[Reply]:
    """造 n 步"只顾调工具、不给结论"的脚本。"""
    return [
        Reply(content=None, tool_calls=[ToolCall(id=f"c{i}", name="inspect_data", args={})])
        for i in range(n)
    ]


def test_max_steps_forces_final_answer(ctx):
    """步数跑满后，要用已有信息逼出一个结论，而不是直接停。"""
    llm = FakeLLM([
        *_exhaust_steps(5),                       # ctx.max_steps == 5，全用来调工具
        Reply(content="根据已掌握的信息，金额合计 11600 元。", tool_calls=[]),
    ])
    events = list(run_analysis("问题", llm, ctx))

    answers = [e for e in events if isinstance(e, AnswerEvent)]
    assert len(answers) == 1
    assert "11600" in answers[0].text


def test_forced_final_answer_does_not_offer_tools(ctx):
    """逼答案时**不能**再把工具递给它，否则它可能又调一次，白逼。"""
    llm = FakeLLM([*_exhaust_steps(5), Reply(content="结论", tool_calls=[])])
    list(run_analysis("问题", llm, ctx))

    assert llm.tools_arg[0] is not None    # 前面正常调用是带工具的（对照）
    assert llm.tools_arg[-1] is None       # 最后一次不带


def test_forced_final_answer_is_marked_truncated(ctx):
    """逼出来的结论要**标记为被截断** —— 用户得知道这是部分结论。

    ⚠️ 为什么这个标记必须在 AnswerEvent 上，而不是靠后面那个 StoppedEvent：
       服务端在**第一个**终态事件就结束 SSE 流（见 server.py 的 gen()）。
       AnswerEvent 在前 → 网页端永远收不到 StoppedEvent，
       "这是部分结论"的信号就丢了。
       而一个不知道自己是部分的答案，比没有答案更危险。
    """
    llm = FakeLLM([*_exhaust_steps(5), Reply(content="部分结论", tool_calls=[])])
    events = list(run_analysis("问题", llm, ctx))

    answer = [e for e in events if isinstance(e, AnswerEvent)][0]
    assert answer.truncated is True


def test_normal_answer_is_not_marked_truncated(ctx):
    """正常给的结论**不能**被误标成截断 —— 否则这个标记就没意义了。"""
    llm = FakeLLM([Reply(content="答案是 3 月", tool_calls=[])])
    events = list(run_analysis("问题", llm, ctx))

    answer = [e for e in events if isinstance(e, AnswerEvent)][0]
    assert answer.truncated is False


def test_forced_answer_replaces_stopped_event(ctx):
    """逼到答案后**不再**发 StoppedEvent —— 一轮运行只能有一个终态事件。

    为什么这条不变式重要：
      server.py 和 useAnalysis.ts 都假设"遇到第一个终态事件，这一轮就结束"。
      发两个的话，谁先到谁赢，另一个就被悄悄丢掉 ——
      命令行看得到、网页看不到，同一份事件流在不同消费者那里说法不一致。

    但**逼不到答案时仍然要发 StoppedEvent**（见下一条测试），
    否则前端会一直停在"运行中"转圈。
    """
    llm = FakeLLM([*_exhaust_steps(5), Reply(content="部分结论", tool_calls=[])])
    events = list(run_analysis("问题", llm, ctx))

    terminal = [e for e in events if e.type in {"answer", "stopped", "error"}]
    assert len(terminal) == 1
    assert terminal[0].type == "answer"


def test_forced_answer_prompt_tells_model_to_wrap_up(ctx):
    """要**明确告诉**模型"步数用完了、别再调工具"，否则它可能还想继续。"""
    llm = FakeLLM([*_exhaust_steps(5), Reply(content="结论", tool_calls=[])])
    list(run_analysis("问题", llm, ctx))

    last = llm.calls[-1][-1]
    assert last["role"] == "user"
    assert "结论" in last["content"]


def test_forced_final_answer_is_kept_as_written(ctx):
    """内核出口只记录答案正文，不再从正文反查数字。"""
    llm = FakeLLM([*_exhaust_steps(5), Reply(content="合计约 99999 元。", tool_calls=[])])
    events = list(run_analysis("问题", llm, ctx))

    answer = [e for e in events if isinstance(e, AnswerEvent)][0]
    assert answer.text == "合计约 99999 元。"
    assert answer.unverified == []



def test_seq_is_monotonic_starting_at_one(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="inspect_data", args={})]),
        Reply(content="完成", tool_calls=[]),
    ])
    events = list(run_analysis("问题", llm, ctx))
    assert [e.seq for e in events] == [1, 2, 3, 4]   # question, tool_call, observation, answer


def test_unknown_tool_returns_error_observation_not_crash(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="no_such_tool", args={})]),
        Reply(content="好的", tool_calls=[]),
    ])
    events = list(run_analysis("问题", llm, ctx))
    obs = [e for e in events if isinstance(e, ObservationEvent)][0]
    assert obs.ok is False
    assert "no_such_tool" in obs.result


def test_system_prompt_mentions_columns(ctx):
    prompt = build_system_prompt(ctx.tool_ctx.df)
    assert "月份" in prompt
    assert "金额" in prompt


# ══════════════════════════════════════════════════════════════
# 提示词里的三条回答要求
#
# ⚠️ 说明：这几条测的是"要求还在不在"，**不是"要求有没有效"**。
#    提示词的效果是概率性的，单元测试测不出来 ——
#    那部分靠真 API 实测（见各测试的 docstring）。
#    写它们的目的是：防止以后重构时被无声删掉。
# ══════════════════════════════════════════════════════════════


def test_system_prompt_requires_answer_first(ctx):
    """结论要开门见山，不能埋在长篇分析的最后。"""
    prompt = build_system_prompt(ctx.tool_ctx.df)
    assert "先给答案" in prompt


def test_system_prompt_asks_to_declare_ambiguous_reading(ctx):
    """问题有歧义时，要先声明按哪种理解回答。

    ⚠️ 实测踩过的坑：问「哪三个月比较差，为什么」，模型把它理解成
       「为什么 7-9 月比 4-6 月低」，一路深挖到步数上限，
       而且**从没说过**它选的是这个理解。
       而"最差"按字面应该指"销售额最低"—— 正确答案是 1-3 月。
       用户看到答案时，无从知道它答的是另一个问题。
    """
    prompt = build_system_prompt(ctx.tool_ctx.df)
    assert "歧义" in prompt


def test_system_prompt_warns_against_endless_drilling(ctx):
    """不要反复往同一个方向深挖 —— 开放式问题没有天然终点。

    ⚠️ 实测踩过的坑：同一个问题里，模型依次深挖了
       门店 → 支付方式 → 客单价 → 商品单价 → 每单件数，5 层。
    """
    prompt = build_system_prompt(ctx.tool_ctx.df)
    assert "深挖" in prompt


def test_seq_continues_across_runs_in_same_session(tmp_path):
    """同一会话里的第二次分析，seq 必须接着上次，不能从 1 重来。

    ⚠️ 这是真实踩过的 bug：
        序号撞车后，前端按 seq 增量读事件时会以为"没有新事件"，
        于是第二次提问显示的还是上一次的答案。
    """
    df = pd.DataFrame({"金额": [10, 20]})
    store = Store(str(tmp_path / "t.db"))
    did = store.create_dataset("d", "f.csv", {}, "p")
    sid = store.create_session(did, "t")

    def run_once(question: str) -> list[int]:
        ctx = RunContext(
            session_id=sid,
            tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, tmp_path)),
            seq=store.max_seq(sid),          # ← 和 server.py 里的做法一致
        )
        llm = FakeLLM([Reply(content="答案", tool_calls=[])])
        seqs: list[int] = []
        for ev in run_analysis(question, llm, ctx):
            store.record_event(ev)
            seqs.append(ev.seq)
        return seqs

    # 每轮 = question + answer 两个事件
    assert run_once("第一个问题") == [1, 2]
    assert run_once("第二个问题") == [3, 4]   # ← 接着上次，而不是又从 1 开始
    assert run_once("第三个问题") == [5, 6]
    store.close()


def test_max_seq_is_per_session(tmp_path):
    """max_seq 是「按会话」统计的，不同会话互不干扰。"""
    store = Store(str(tmp_path / "t.db"))
    d1 = store.create_dataset("d1", "a.csv", {}, "p")
    d2 = store.create_dataset("d2", "b.csv", {}, "p")
    s1 = store.create_session(d1, "s1")
    s2 = store.create_session(d2, "s2")

    store.record_event(ThinkEvent(seq=7, session_id=s1, text="x"))

    assert store.max_seq(s1) == 7
    assert store.max_seq(s2) == 0        # 另一个会话不受影响
    store.close()


def test_stop_request_exits_loop_early(ctx):
    """用户点「停止」后，循环在下一步就退出，产出 StoppedEvent(reason='user')。

    模拟真实场景：用户看到第一步跑出来了，点停止。
    """
    ctx.max_steps = 10
    stop = {"v": False}
    ctx.should_stop = lambda: stop["v"]

    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id=f"c{i}", name="inspect_data", args={})])
        for i in range(10)
    ])

    events = []
    for ev in run_analysis("问题", llm, ctx):
        events.append(ev)
        if ev.type == "observation":
            stop["v"] = True  # 第一次工具执行完，用户点停止

    assert isinstance(events[-1], StoppedEvent)
    assert events[-1].reason == "user"
    # 应该很早就停了，而不是跑满 10 步
    assert sum(1 for e in events if isinstance(e, ToolCallEvent)) <= 2


def test_no_should_stop_means_never_stops(ctx):
    """没设 should_stop 时不应该崩，也不该提前退出。"""
    ctx.max_steps = 3
    assert ctx.should_stop is None
    assert ctx.stop_requested() is False

    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id=f"c{i}", name="inspect_data", args={})])
        for i in range(10)
    ])
    events = list(run_analysis("问题", llm, ctx))
    # 跑满 max_steps 才停，原因是步数超限而不是用户请求
    assert isinstance(events[-1], StoppedEvent)
    assert events[-1].reason == "max_steps"


def test_answer_keeps_structured_evidence_boundary(ctx):
    """答案事件不再通过数字成员测试伪造证据链。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[
            ToolCall(id="c1", name="run_python", args={"code": "data['金额'].sum()"})
        ]),
        # 代码算出来的是 11600，结论里却冒出一个 18000
        Reply(content="总额是 11600 元，其中第二季度约 18000 元。", tool_calls=[]),
    ])
    events = list(run_analysis("总额", llm, ctx))
    answer = [e for e in events if isinstance(e, AnswerEvent)][-1]

    assert answer.text == "总额是 11600 元，其中第二季度约 18000 元。"
    assert answer.unverified == []


def test_answer_has_no_legacy_audit_results(ctx):
    """数字都有出处时，未核验列表应该为空。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[
            ToolCall(id="c1", name="run_python", args={"code": "data['金额'].sum()"})
        ]),
        Reply(content="总额是 11600 元。", tool_calls=[]),
    ])
    events = list(run_analysis("总额", llm, ctx))
    answer = [e for e in events if isinstance(e, AnswerEvent)][-1]
    assert answer.unverified == []


def test_system_prompt_explains_structured_evidence():
    """提示词要求模型实际计算，但不把答案格式绑定到旧占位符。"""
    df = pd.DataFrame({"月份": [1], "金额": [3200]})
    prompt = build_system_prompt(df)
    assert "实际计算" in prompt
    assert "具体数字" in prompt
    assert "publish_metric" in prompt
    assert "publish_fact" in prompt
    assert "metric_id=\"...\"" in prompt
    assert "不要使用中文关键字参数名" in prompt
    assert "metric_claims" not in prompt
    assert "metric_claims" not in RunPythonTool.description
    assert "{{变量名}}" not in prompt


def test_run_python_description_documents_chart_contract():
    """工具说明要把 publish_chart 的结构契约写清楚，减少无效重试。"""
    description = next(
        schema["function"]["description"]
        for schema in __import__("backend.tools", fromlist=["TOOL_SCHEMAS"]).TOOL_SCHEMAS
        if schema["function"]["name"] == "run_python"
    )

    assert "series=[{'name': '销售额', 'data': [10, 20]}]" in description
    assert "x_axis={'name': '月份'}" in description
    assert "y_axis={'name': '销售额', 'unit': '元'}" in description


def test_system_prompt_prioritizes_core_facts_before_optional_chart(ctx):
    """图表失败不能挤掉核心事实发布，提示要引导模型分步完成。"""
    prompt = build_system_prompt(ctx.tool_ctx.df)

    assert "先完成核心事实" in prompt
    assert "图表放在最后" in prompt


def test_force_answer_prompt_does_not_require_placeholders():
    """步数跑满提示不应再携带旧溯源层格式规则。"""
    from backend.agent import FORCE_ANSWER_PROMPT
    assert "{{" not in FORCE_ANSWER_PROMPT


def test_answer_does_not_substitute_placeholders_in_kernel_exit(ctx):
    """占位符代入不再发生在内核出口。"""
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python",
            args={"code": "sales = 2374.5\nratio = 0.101058"})]),
        Reply(content="九月最好，销售额 {{sales:.1f}} 元，占全年 {{ratio:.2%}}。",
              tool_calls=[]),
    ])
    events = list(run_analysis("哪个月最好", llm, ctx))
    ans = events[-1]
    assert ans.type == "answer"
    assert ans.text == "九月最好，销售额 {{sales:.1f}} 元，占全年 {{ratio:.2%}}。"
    assert ans.substituted_count == 0
    assert ans.evidence_artifact_ids == []


def test_substituted_numbers_are_not_audited(ctx):
    """★ 老核验只查裸数字 —— 代入来的数字即使没 print 过，也不该被误报。

    这里 ratio 只赋值、没有 print，语料库里没有 10.11。
    假如老核验还扫全文，它就会被误报成「未溯源」。
    """
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python",
            args={"code": "ratio = 0.101058"})]),
        Reply(content="占全年 {{ratio:.2%}}。", tool_calls=[]),
    ])
    ans = list(run_analysis("占比", llm, ctx))[-1]
    assert ans.unverified == []
    assert ans.verified_count == 0        # 代入的不计入老核验的"已验证"


def test_bare_number_is_not_audit_input_anymore(ctx):
    llm = FakeLLM([Reply(content="总额约 99999 元。", tool_calls=[])])
    ans = list(run_analysis("总额", llm, ctx))[-1]
    assert ans.bare_numbers == []
    assert ans.unverified == []


def test_forced_answer_also_keeps_plain_text(ctx):
    """步数跑满的答案同样只保留正文。"""
    ctx.max_steps = 1
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1", name="run_python", args={"code": "x = 1"})]),
        # 被 FORCE_ANSWER_PROMPT 逼出来的结论
        Reply(content="结果是 {{x}}。", tool_calls=[]),
    ])
    events = list(run_analysis("随便问问", llm, ctx))
    ans = events[-1]
    assert ans.type == "answer"
    assert ans.truncated is True
    assert ans.text == "结果是 {{x}}。"
    assert ans.substituted_count == 0
