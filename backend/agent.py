"""Agent 主循环 —— 项目的心脏。

**它是干什么的？**

把前面几个模块串成一个闭环：

    LLM（会思考） → 工具（会干活） → 沙箱（能跑代码）
         ↑                                    │
         └──────── 看结果，再决定下一步 ────────┘

**它和 learning/04_agent_loop.py 的唯一区别：**

    04 课：print(f"🔧 调用 {name}")        ← 直接打印
    T6  ：yield ToolCallEvent(tool=name)   ← 产出事件对象

为什么要改成"产出事件"？因为这样命令行、网页、测试都能读同一份数据流。
详见 docs/源码解读.md §1.3。

⚠️ 本文件的核心约束（来自设计文档）：
    不 print、不碰数据库、不知道 HTTP 存在。
    它只产出事件，谁爱看谁看。
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

import pandas as pd

from backend.events import (
    AnswerEvent,
    Event,
    ObservationEvent,
    QuestionEvent,
    StoppedEvent,
    ThinkEvent,
    ToolCallEvent,
)
from backend.llm import FakeLLM, LLM, Reply, to_assistant_message, to_tool_message
from backend.provenance import (
    ProvenanceRecorder,
    annotate_answer_numbers,
    annotate_answer_facts,
    parse_metric_claims,
    validate_metric_claims,
    _claim_semantic_status,
    _merge_semantic_status,
)
from backend.chart_intent import ChartIntent, detect_chart_intent
from backend.sandbox import MAX_OUTPUT_CHARS, Observation
from backend.tools import TOOLS, TOOL_SCHEMAS, ToolContext

# ══════════════════════════════════════════════════════════════
# 系统提示词 —— 项目的"产品灵魂"
#
# 模型凭空不知道：数据长什么样、要遵守什么规矩、什么时候该停。
# 全靠这段文字告诉它。写得含糊，Agent 就表现得像个傻瓜。
# ══════════════════════════════════════════════════════════════

SYSTEM_PROMPT_TEMPLATE = """你是一个数据分析助手。用户提供了一份数据，你需要通过编写 Python 代码来回答用户的问题。

【语言要求 —— 最重要，请严格遵守】
**你的全部输出都必须使用中文**，包括：
  · 最终结论
  · 调用工具之前说的那句话（用户会直接看到它，英文会显得很突兀）
不要输出任何英文句子。

【回答要求 —— 同样重要】
1. **先给答案，再解释。** 开头一两句话直接回答用户的问题，然后再展开分析。
   不要把结论埋在长篇分析的最后 —— 用户可能只读第一段。
2. **问题有歧义时，先声明你按哪种理解回答。**
   例如"哪三个月比较差"可以指"销售额最低的三个月"，
   也可以指"下滑最多的三个月"，两种理解答案完全不同。
   不要默不作声地选一种 —— 那样用户不知道你答的是哪个问题。
3. **不要反复往同一个方向深挖。** 如果连续两步分析都没有改变你的结论，
   说明信息已经够了，直接给答案。
   开放式问题（"为什么……"）没有天然终点，需要你自己判断"够不够回答用户的问题"。

⚠️ 上面这三条和【语言要求】一样，放在最前面是因为**最容易忘**。
   它们写在这里，不是写在最后。

数据集信息：
{schema}

工作要求：
1. 不确定数据结构时，先调用 inspect_data 查看。
2. 通过 run_python 执行 pandas/numpy 代码来实际计算。
   **必须实际计算后才能下结论，禁止凭印象猜测数字。**
   data、df、pd、np 已预置；不要 import tools、tool_utils、inspect 或 backend 内部模块。
   允许导入只有 pandas、numpy、matplotlib、datetime、json、math、re；不要 import decimal，
   需要精确数值时直接使用 float 或 np。
   如果遇到禁止导入的错误，删除 import 并直接使用这些预置名称，不要再尝试检查模块或导入工具。
3. 要看到结果，请使用 print()，或把表达式写在代码最后一行。
4. 变量在多次 run_python 调用之间会保留，可以分步计算。
5. 代码报错时，仔细阅读错误信息并修正代码后重试；不要用 inspect 或导入内部模块来查询接口。
6. 得到足够信息后，直接用自然语言给出结论，不要再调用工具。结论中要包含具体数字。
7. **只有用户明确要求画图、图表、可视化或某种图形时才允许绘图。**
   如果用户只是询问数字、分类、排名、原因或趋势，不要调用 publish_chart()、save_chart()
   或 matplotlib；直接计算并用文字回答。用户没有明确要求时，系统会拒绝图表产出。
   用户明确要求绘图时，使用 matplotlib，并把同一段代码计算出的分类和系列数据同步传给
   publish_chart()，这样最终结论区可以显示交互式图表；需要 PNG 兼容图时，再调用 save_chart() 保存。
   publish_chart() 的 chart_type 只支持 bar、line、scatter、pie，使用英文参数名。
   series 必须是对象列表，例如 series=[{{"name":"销售额","data":[10,20]}}]；
   x_axis/y_axis 必须是对象，例如 x_axis={{"name":"月份"}}、y_axis={{"name":"销售额","unit":"元"}}。
   如果同时需要事实和图表，先完成核心事实的计算并发布所有核心 publish_fact()/publish_metric()，
   确认事实发布成功后再调用 publish_chart()/save_chart()；图表是可选展示，图表放在最后。
   图表失败时不要重复发布或改写核心事实，只修正图表参数或直接省略图表。
8. 先按当前 CSV 实际列名和内容识别分析对象，不要假设数据一定是销售场景。对最终结论中的关键事实（分类、日期、布尔值、排名和数值），用 publish_fact() 分别发布；旧场景也可用 publish_metric()。固定使用英文参数名（不要使用中文关键字参数名），旧接口示例的 metric_id="..." 仍然有效，业务值可中文：
   publish_fact(fact_id="best_month", fact_type="category", subject="月份", predicate="销售额最高", value="九月", label="销售额最高月份", required_dimensions={{"指标":"销售额"}}, context_dimensions={{"排名":1}}, formula="按月份汇总后取最大值", source_columns=["月份","金额"])
   数值支持结果也要单独发布为 numeric fact，并填写 unit。required_dimensions 是区分事实语义的必要条件；context_dimensions 只作背景，不要求答案逐字复述。
"""

# 步数跑满时追加的最后一条指令。
#
# 为什么要说得这么直白？
#   模型**不知道自己还剩几步**。不明确告诉它"步数用完了"，
#   它会以为还能继续调工具，然后又调一次。
#
# 最后一句"说明你已经确认了什么、还有什么没查"是留给开放式问题的出口：
#   这类问题本来就没有唯一答案，让它交出一份**诚实的部分结论**，
#   比逼它硬凑一个完整答案要好。
FORCE_ANSWER_PROMPT = (
    "步数已用完。请立即用你已经掌握的信息给出结论，"
    "不要再调用工具，也不要再补充新的分析。"
    "如果信息不足以完整回答，就说明你已经确认了什么、还有什么没查。"
)

RECOVERY_LIMIT_PROMPT = (
    "工具连续执行失败，不能继续重复尝试。请立即基于已经成功获得的信息给出结论；"
    "如果信息不足，请明确说明无法可靠判断，不要再调用工具。"
)

TOOL_ERROR_RECOVERY_PROMPT = (
    "上一次 run_python 调用失败。请根据错误信息只修正代码本身后重试；"
    "data、df、pd、np 已预置，允许导入只有 pandas、numpy、matplotlib、datetime、json、math、re；"
    "禁止导入 decimal、inspect、tools、tool_utils 或 backend。需要精确数值时使用 float 或 np。"
    "publish_metric 只使用英文参数名 metric_id、label、value、unit、dimensions、formula、source_columns；"
    "publish_chart 的 series 必须是 [{name, data}] 对象列表，坐标轴必须是 {name: ...} 对象；"
    "如果图表失败，不要重做核心事实发布；优先保留已确认的事实，单独修正或省略图表。"
    "不要通过 inspect 或其他导入来查询接口。"
)


# ══════════════════════════════════════════════════════════════
# ① 运行上下文  —— ✅ 已完成
#
# 一次分析过程中共享的状态。
# 最主要的作用是**发号**：每产出一个事件就领一个 seq（第几步）。
# ══════════════════════════════════════════════════════════════


@dataclass
class RunContext:
    session_id: str
    tool_ctx: ToolContext
    max_steps: int = 10
    run_id: str = "run"
    provenance: ProvenanceRecorder | None = None

    # 当前发到几号了。默认 0，所以第一次 next_seq() 给出 1。
    #
    # ⚠️ 同一个会话里第 2 次、第 3 次提问时，**必须传上次的最大 seq 进来**，
    #    否则序号会从 1 重来，和上一轮撞车 ——
    #    前端按 seq 增量读事件时会以为"没有新事件"，直接把上一轮的答案又显示一遍。
    #    调用方（server.py）用 store.max_seq(session_id) 取这个值。
    seq: int = 0

    # 用户点「停止」时，这个函数会返回 True，循环下一轮就退出。
    #
    # ⚠️ 为什么是"函数"而不是"布尔值"：
    #    布尔值在构造时就被复制了，之后外面改了里面也看不到。
    #    传函数进去，循环每次调用它，才能读到最新的状态。
    #
    # ⚠️ 检查时机是"每一步之间"，所以如果某一步（比如一次很慢的代码执行）
    #    正在跑，停止不会立刻生效，要等这一步结束。这是可接受的折中 ——
    #    真正的中断需要 kill 线程，代价大得多。
    should_stop: Callable[[], bool] | None = None

    def next_seq(self) -> int:
        """领下一个序号。每次加 1。"""
        self.seq += 1
        return self.seq

    def stop_requested(self) -> bool:
        return bool(self.should_stop and self.should_stop())


def _make_event(cls, ctx: RunContext, **kwargs) -> Event:
    """统一的事件工厂 —— 自动填好 seq 和 session_id。

    为什么不每次都手写 seq=ctx.next_seq(), session_id=ctx.session_id？
      因为容易漏，而且漏了很难查。收拢到一处就不会错。
    """
    return cls(seq=ctx.next_seq(), session_id=ctx.session_id, **kwargs)


def _answer_event(
    ctx: RunContext,
    answer: str,
    *,
    truncated: bool = False,
    recovery_limited: bool = False,
) -> Event:
    """构造结论事件。

    为什么单独抽出来？因为"给结论"有两个出口：
      ① 模型自己决定停          （正常路径，见主循环的空白①）
      ② 步数跑满后被逼着给一个   （见 run_analysis 末尾，truncated=True）

    这里刻意不做溯源、数字反查或 Markdown 改写。执行证据由工具层
    记录为不可变 artifact，答案只携带结构化引用，避免内核出口反向猜来源。
    """
    visible_answer, explicit_claims, claim_parse_errors = parse_metric_claims(answer)
    explicit_validation = validate_metric_claims(
        explicit_claims,
        ctx.provenance.artifacts if ctx.provenance else [],
        answer=visible_answer,
    )
    fact_evidence = annotate_answer_facts(
        visible_answer,
        ctx.provenance.artifacts if ctx.provenance else [],
        explicit_validation,
    )
    numeric_evidence = annotate_answer_numbers(
        visible_answer,
        ctx.provenance.artifacts if ctx.provenance else [],
        explicit_validation,
    )
    event = _make_event(
        AnswerEvent,
        ctx,
        text=visible_answer,
        truncated=truncated,
        recovery_limited=recovery_limited,
        evidence_artifact_ids=[a.id for a in (ctx.provenance.artifacts if ctx.provenance else [])],
        numeric_evidence=numeric_evidence,
        fact_evidence=fact_evidence,
    )
    if ctx.provenance is not None:
        metric_ids = list(dict.fromkeys(
            metric_id
            for item in event.numeric_evidence
            for metric_id in (
                [item["metric_id"]] if item.get("metric_id")
                else item.get("metric_ids", [])
            )
        ))
        metric_ids.extend(
            item["fact_id"] for item in explicit_validation
            if item.get("fact_id") and item["fact_id"] not in metric_ids
        )
        semantic_status = _merge_semantic_status(
            {item.get("status") for item in event.numeric_evidence}
            | {item.get("status") for item in event.fact_evidence}
            | {item.get("status") for item in explicit_validation}
            | ({"model_stated"} if claim_parse_errors else set())
        )
        claim = ctx.provenance.add_claim(
            answer_event_id=f"{ctx.session_id}:{event.seq}",
            text=visible_answer,
            kind="explanation",
            status="derived" if event.evidence_artifact_ids else "unverified",
            numeric_evidence=event.numeric_evidence,
            metric_ids=metric_ids,
            semantic_status=semantic_status,
            metric_claims=explicit_validation,
            fact_evidence=event.fact_evidence,
        )
        for artifact_id in event.evidence_artifact_ids:
            ctx.provenance.add_claim_evidence(claim.id, artifact_id, "computed_from")
        event.claims = [{
            "id": claim.id,
            "text": claim.text,
            "kind": claim.kind,
            "status": claim.status,
            "metric_ids": list(claim.metric_ids),
            "semantic_status": claim.semantic_status,
            "metric_claims": list(claim.metric_claims),
            "fact_evidence": list(claim.fact_evidence),
            "evidence": list(event.evidence_artifact_ids),
        }]
    return event


# ══════════════════════════════════════════════════════════════
# ② 系统提示词生成  —— ✅ 已完成
#
# 把数据集的"长相"拼进提示词，让模型一开始就知道有哪些列。
# 这样它就不用每次都先调 inspect_data 了。
# ══════════════════════════════════════════════════════════════


def _chart_intent_instruction(chart_intent: ChartIntent | None) -> str:
    if chart_intent is None:
        return ""
    if chart_intent.mode == "generate":
        if chart_intent.chart_type:
            return (
                "【本轮图表意图】用户明确要求生成图表，指定类型为 "
                f"{chart_intent.chart_type}。只有在完成核心计算后才生成图表，"
                f"publish_chart(chart_type=...) 必须使用 {chart_intent.chart_type}。"
            )
        return (
            "【本轮图表意图】用户明确要求生成图表，但未指定类型。"
            "完成核心计算后，请根据数据选择合适的 bar、line、scatter 或 pie。"
        )
    if chart_intent.mode == "analyze_existing":
        return (
            "【本轮图表意图】用户是在分析已有图表。请回答其分析问题，"
            "不要调用 publish_chart()、save_chart()，也不要生成新图表。"
        )
    if chart_intent.mode == "clarify":
        return (
            "【本轮图表意图】用户是否需要图表尚不明确。先请用户确认，"
            "不要调用任何图表工具。"
        )
    return (
        "【本轮图表意图】用户没有明确要求生成图表。不要调用 publish_chart()、"
        "save_chart() 或 matplotlib。"
    )


def build_system_prompt(
    df: pd.DataFrame,
    chart_intent: ChartIntent | None = None,
) -> str:
    lines = [f"行数：{len(df)}，列数：{len(df.columns)}", "", "列："]
    for col in df.columns:
        lines.append(f"  - {col} ({df[col].dtype})")
    lines += ["", "前 3 行样本：", df.head(3).to_string()]
    # 用拼接而不是塞进模板 —— 这段里有大量 {{ }}，
    # 塞进 str.format 模板会要求把每一个都转义成 {{{{ }}}}，极易写错。
    prompt = SYSTEM_PROMPT_TEMPLATE.format(schema="\n".join(lines))
    intent_instruction = _chart_intent_instruction(chart_intent)
    return f"{prompt}\n\n{intent_instruction}" if intent_instruction else prompt


# ══════════════════════════════════════════════════════════════
# ③ 主循环  —— ★ 你要写的就是中间那 4 处
#
# 整体结构已经写好了，你只需要填 4 个空白。
# 每个空白都对应 backend/tests/test_agent.py 里的一个测试。
# ══════════════════════════════════════════════════════════════


def run_analysis(
    question: str,
    llm: LLM | FakeLLM,
    ctx: RunContext,
) -> Iterator[Event]:
    """跑一次分析。**产出事件流**，不返回值。

    注意函数签名里的 `-> Iterator[Event]`：
    它说明这个函数是"生成器"——用 yield 一次次吐事件，而不是 return 一个结果。
    """
    # 绘图权限由结构化用户意图决定，不由模型自行扩展。
    chart_intent = detect_chart_intent(question)
    block_message = (
        "当前请求用于分析已有图表，不重新生成图表。"
        if chart_intent.mode == "analyze_existing"
        else None
    )
    ctx.tool_ctx.sandbox.set_charting_enabled(
        chart_intent.allows_generation,
        expected_type=chart_intent.chart_type,
        block_message=block_message,
    )

    # 先把问题本身作为第一个事件吐出去 ——
    # 这样事件流才是自描述的（问题 → 过程 → 结论），
    # 前端切回历史会话时才知道"这一轮问的是什么"。
    yield _make_event(QuestionEvent, ctx, text=question)

    if chart_intent.mode == "clarify":
        yield _answer_event(
            ctx,
            "“展示销售情况”可能是文字分析，也可能是生成图表。"
            "请确认是否希望生成图表（例如饼图、柱状图或折线图）。",
        )
        return

    schema = build_system_prompt(ctx.tool_ctx.df, chart_intent)

    messages: list[dict] = [
        {"role": "system", "content": schema},
        {"role": "user", "content": question},
    ]
    consecutive_tool_errors = 0

    for _ in range(ctx.max_steps):
        # 用户点了「停止」→ 立刻收手，别再烧 token
        if ctx.stop_requested():
            yield _make_event(StoppedEvent, ctx, reason="user")
            return

        reply: Reply = llm.chat(messages, tools=TOOL_SCHEMAS)

        # ─────────────────────────────────────────────────────
        # 空白 ①：模型算完了吗？
        #
        # 如果 reply.tool_calls 是空的，说明模型不再需要工具了 ——
        # 它准备给结论，循环该结束了。
        #
        # 要做两件事：
        #   a) 产出 AnswerEvent，text 用 reply.content
        #      （⚠️ content 可能是 None，想想怎么兜底成空字符串）
        #   b) return 结束整个函数
        #
        # 对照测试：test_immediate_answer_needs_no_tool
        #           test_tool_call_cycle_then_answer
        # ─────────────────────────────────────────────────────
        if not reply.tool_calls:
            yield _answer_event(ctx, reply.content or "")
            return
        # ─────────────────────────────────────────────────────
        # 空白 ②：模型有话要说，先说给用户听
        #
        # 模型在请求工具之前，常常会先说一句"我需要先看看数据结构"。
        # 这不是最终结论，是"思考过程"，要产出 ThinkEvent。
        #
        # 注意：**只在 reply.content 非空时才产出**。
        # 为什么？—— 如果 content 是空字符串，产出一个空的 ThinkEvent
        # 会让前端显示一行空白，很难看。
        #
        # 对照测试：test_tool_call_cycle_then_answer 里第 1 条 content 是 None，
        #           所以那个测试的期望事件序列里**没有** think
        # ─────────────────────────────────────────────────────
        # ↓ 对应 04 课你写的那句： `if msg.content: print(f"💭 {msg.content}")`
        #   判断条件一模一样，只是把 print 换成了 yield 事件
        if reply.content:
            yield _make_event(ThinkEvent, ctx, text=reply.content)

        # ─────────────────────────────────────────────────────
        # ✅ 已完成：把 assistant 消息追加进 messages
        #
        # 这一条是"成对追加"的第一个。它记录的是"模型刚才说了什么、
        # 想调哪些工具"。少了它，下面那条 tool 消息就无所依附。
        # ─────────────────────────────────────────────────────
        messages.append(to_assistant_message(reply))

        # 模型这一步可能一次请求调好几个工具，所以要遍历
        for call in reply.tool_calls:
            # 每个工具执行前也检查一次 —— 模型一次可能要调好几个工具，
            # 每个之间都给一次"踩刹车"的机会
            if ctx.stop_requested():
                yield _make_event(StoppedEvent, ctx, reason="user")
                return

            yield _make_event(ToolCallEvent, ctx, tool=call.name, args=call.args)

            # ─────────────────────────────────────────────────
            # 空白 ③：执行这个工具，拿到一个 Observation
            #
            # 必须处理两种情况，否则循环会断：
            #
            #   a) call.name 不在 TOOLS 里（模型可能编出一个不存在的工具名）
            #      → 返回 Observation(ok=False, result="错误：不存在名为 'xxx' 的工具")
            #
            #   b) 工具执行时抛了异常（工具本不该抛，但万一）
            #      → 用 try/except 兜住，同样返回 Observation(ok=False, ...)
            #
            # 两种情况的共同点：**都不能让异常冒出去**。
            # 一冒出去，整个循环就崩了，模型再没机会改正。
            #
            # 提示：
            #   tool = TOOLS.get(call.name)   # 取不到会返回 None，不会报错
            #   正常执行：tool.run(call.args, ctx.tool_ctx)
            #   构造失败结果：Observation(ok=False, result="...")
            #
            # 对照测试：test_unknown_tool_returns_error_observation_not_crash
            #           test_self_correction_after_error（第 1 次执行就报错）
            # ─────────────────────────────────────────────────
            # ↓ 对应 04 课你写的这一段：
            #     fn = REGISTRY.get(name)
            #     if fn is None:
            #         result = f"错误：不存在名为 {name} 的工具"
            #     else:
            #         result = str(fn(**args))
            #
            #   结构完全一样。两处不同：
            #     ① 返回的是 Observation 对象，不是字符串
            #     ② 多一个 try/except —— 04 课没写，因为那是学习脚本，崩了就崩了；
            #        这里是生产代码，工具万一抛异常必须兜住，不能让循环断掉
            tool = TOOLS.get(call.name)

            if tool is None:
                # 模型可能编出一个不存在的工具名
                obs = Observation(
                    ok=False,
                    result=f"错误：不存在名为 '{call.name}' 的工具",
                )
            else:
                try:
                    obs = tool.run(call.args, ctx.tool_ctx)
                except Exception as exc:
                    # 工具层承诺"永不抛异常"，但万一漏了，这里兜底
                    obs = Observation(
                        ok=False,
                        result=f"工具执行时发生未预期的异常：{exc!r}",
                    )

            # 进语料库的是**完整结果**，不是下面那份截断版。
            # 否则"数字真算过、只是被截断没显示"会被误判成编造。
            # ✅ 已完成：截断，防止超长输出撑爆模型上下文
            result_text = (obs.result or "(无输出)")[:MAX_OUTPUT_CHARS]

            # ✅ 已完成：产出观察结果事件
            yield _make_event(
                ObservationEvent,
                ctx,
                ok=obs.ok,
                result=result_text,
                chart_id=obs.chart_id,
                execution_id=obs.execution_id,
                artifact_ids=obs.artifact_ids,
            )

            # ─────────────────────────────────────────────────
            # 空白 ④：把工具结果追加进 messages
            #
            # 这是"成对追加"的第二个 —— 和上面那条 assistant 消息配对。
            #
            # ⚠️ 关键：用 call.id 配对，**不是 call.name**。
            #   模型一次可能请求调 3 个工具，靠 id 才知道这条结果属于哪个请求。
            #
            # 提示：有一个现成的函数叫 to_tool_message，看看它的参数
            #
            # 对照测试：test_assistant_and_tool_messages_are_paired
            # ─────────────────────────────────────────────────
            # ↓ 对应 04 课你写的这一段（几乎一字不差）：
            #     messages.append({
            #         "role": "tool",
            #         "tool_call_id": tc.id,
            #         "content": result,
            #     })
            #
            #   这里只是用了现成的 to_tool_message() 函数，它返回的就是上面那个 dict。
            #
            # ⚠️ 传的是 call.id 不是 call.name ——
            #   模型一次可能请求调 3 个工具，靠 id 才知道这条结果属于哪个请求。
            messages.append(to_tool_message(call.id, result_text))

            if obs.ok:
                consecutive_tool_errors = 0
            else:
                consecutive_tool_errors += 1
                messages.append({"role": "user", "content": TOOL_ERROR_RECOVERY_PROMPT})
                if consecutive_tool_errors >= 3:
                    messages.append({"role": "user", "content": RECOVERY_LIMIT_PROMPT})
                    try:
                        recovery_answer = llm.chat(messages).content or ""
                    except Exception:
                        recovery_answer = ""
                    if recovery_answer:
                        yield _answer_event(
                            ctx,
                            recovery_answer,
                            recovery_limited=True,
                        )
                    else:
                        yield _make_event(StoppedEvent, ctx, reason="repeated_tool_errors")
                    return

    # ─────────────────────────────────────────────────────────
    # 步数跑满。**不能就这么停** ——
    #
    # ⚠️ 实测踩过的坑：用户问「哪三个月比较差，为什么」，
    #    模型一路深挖（门店 → 支付方式 → 客单价 → 单价 → 件数……），
    #    10 步跑满，然后**什么都没给**。
    #    13 秒、10 次工具调用、0 个结论 —— 它明明已经掌握了大部分信息。
    #
    #    根因：「为什么」是开放式问题，没有终止条件。ReAct 循环里
    #    "什么时候停"是模型自己决定的，遇到开放式问题它就停不下来。
    #
    # 所以这里补一步：**明确告诉它步数用完了，让它用现有信息作答**。
    # 用户拿到的是打了折的答案，而不是没有答案。
    #
    # ⚠️ 这次调用**不给 tools** —— 给了它可能又调一次工具，等于白逼。
    # ─────────────────────────────────────────────────────────
    messages.append({"role": "user", "content": FORCE_ANSWER_PROMPT})

    try:
        answer = llm.chat(messages).content or ""
    except Exception:
        answer = ""

    if answer:
        # 逼出来的结论**更要**核验 —— 它没有新的执行输出可引用，
        # 是最容易编数字的一种情况。
        #
        # ⚠️ 这里**直接 return，不再发 StoppedEvent**：
        #    一轮运行只能有**一个**终态事件。server.py 和 useAnalysis.ts
        #    都假设"遇到第一个终态事件，这一轮就结束"。发两个的话，
        #    谁先到谁赢，另一个被悄悄丢掉 —— 命令行看得到、网页看不到，
        #    同一份事件流在不同消费者那里说法不一致。
        #    "被截断"这个信息已经由 AnswerEvent.truncated 承载了。
        yield _answer_event(ctx, answer, truncated=True)
        return

    # 逼不到答案（模型返回空，或这次调用本身失败了）。
    # 这时**必须**发 StoppedEvent —— 否则前端永远收不到终态事件，
    # 会一直停在"运行中"转圈。
    yield _make_event(StoppedEvent, ctx, reason="max_steps")


# ══════════════════════════════════════════════════════════════
# 自测块 —— 打真 API 跑一次完整的分析
#
# 跑法：python -m backend.agent
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import os
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    from backend.sandbox import Sandbox

    env = Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"❌ 找不到 {env}")
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

    df = pd.read_csv("data/sample_sales.csv")
    ctx = RunContext(
        session_id="selftest",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, "data/charts")),
        max_steps=8,
    )

    ICONS = {
        "think": "💭", "tool_call": "🔧", "observation": "📄",
        "answer": "✅", "error": "⚠️", "stopped": "🛑",
    }

    print("=" * 66)
    print("问题：哪个月卖得最好？")
    print("=" * 66)

    for event in run_analysis("哪个月卖得最好？", LLM(), ctx):
        icon = ICONS.get(event.type, "•")
        if isinstance(event, ThinkEvent):
            print(f"{icon} {event.text}")
        elif isinstance(event, ToolCallEvent):
            print(f"{icon} {event.tool}({event.args})")
        elif isinstance(event, ObservationEvent):
            mark = "ok" if event.ok else "FAIL"
            print(f"{icon} [{mark}] {event.result[:400]}")
        elif isinstance(event, AnswerEvent):
            print(f"\n{icon} {event.text}")
        elif isinstance(event, StoppedEvent):
            print(f"\n{icon} 已停止：{event.reason}")

    print("\n" + "=" * 66)
    print("✅ 如果上面出现了 🔧 和 📄，说明工具调用通了")
    print("   如果最后有 ✅ 结论，主循环就成功了")
    print("=" * 66)
