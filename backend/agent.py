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
from backend.audit import audit_detailed
from backend.llm import FakeLLM, LLM, Reply, to_assistant_message, to_tool_message
from backend.placeholders import fill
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
3. 要看到结果，请使用 print()，或把表达式写在代码最后一行。
4. 变量在多次 run_python 调用之间会保留，可以分步计算。
5. 代码报错时，仔细阅读错误信息并修正后重试。
6. 得到足够信息后，直接用自然语言给出结论，不要再调用工具。结论中要包含具体数字。
7. 需要画图时，使用 matplotlib 并调用 save_chart() 保存。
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
    "⚠️ 结论里所有数字仍必须写成 {{变量名}} 形式，不要直接写阿拉伯数字。"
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
    corpus: list[str],
    *,
    truncated: bool = False,
) -> Event:
    """构造结论事件 —— 顺便做变量代入和数字核验。

    为什么单独抽出来？因为"给结论"现在有两个出口：
      ① 模型自己决定停          （正常路径，见主循环的空白①）
      ② 步数跑满后被逼着给一个   （见 run_analysis 末尾，truncated=True）

    两个出口**都必须带代入和核验**，抽出来才不会漏掉一个。
    详见 backend/placeholders.py 与 backend/audit.py —— 这是本项目的核心主张。
    """
    # ① 变量代入：结论里的 {{变量}} → 沙箱里的真实值
    filled = fill(answer, ctx.tool_ctx.sandbox.globals)

    # ② 数字核验：**只查裸数字**（模型自己写的那些）。
    #
    #    为什么收窄？代入来的数字定义上就有出处（就是某个变量的值），
    #    再拿去语料库找是多余的 —— 而且会误报：
    #    模型算了 best = 2374.5 但没 print，语料库里就没有它，
    #    老核验会把一个正确算出来的数字报成"未溯源"。
    check = audit_detailed(" ".join(filled.bare_numbers), corpus)

    return _make_event(
        AnswerEvent,
        ctx,
        text=filled.text,
        unverified=check.unverified,
        unverified_minor=check.unverified_minor,
        verified_count=check.verified_count,
        truncated=truncated,
        substituted_count=filled.filled,
        placeholder_errors=filled.errors,
        bare_numbers=filled.bare_numbers,
    )


# ══════════════════════════════════════════════════════════════
# ② 系统提示词生成  —— ✅ 已完成
#
# 把数据集的"长相"拼进提示词，让模型一开始就知道有哪些列。
# 这样它就不用每次都先调 inspect_data 了。
# ══════════════════════════════════════════════════════════════


PLACEHOLDER_RULES = """
【写结论时的硬性格式要求 —— 必须遵守】

1. 最终结论里绝对不要自己写任何阿拉伯数字。
   所有数字都必须写成 {{变量名}} 的形式，由程序从你算出的变量里取值填入。

   正确：九月卖得最好，销售额 {{sales_9m:.1f}} 元，占全年 {{ratio_9m:.2%}}。
   错误：九月卖得最好，销售额 2374.5 元，占全年约 9.7%。   ← 严禁

2. 所以写代码时，要先把准备引用的结果赋给有意义名字的变量。
   算完月度汇总就写 monthly = ...，不要只 print 完就丢。

3. 格式写法：{{变量名}} 或 {{变量名:格式}}，格式用 Python 语法：
       .1f → 一位小数     .2f → 两位小数
       .2% → 百分比两位    ,.0f → 千分位整数
   例：{{total:,.0f}} → 23,477

4. 占位符里可以写表达式，不只是变量名。
   例：{{len(df)}} → 1000    {{monthly.iloc[0]:.1f}} → 2374.5

5. 引用的变量必须是你真的创建过的。没创建过的变量会导致取值失败。

6. 确实不是算出来的数字（如"第一""三个"这类序数、量词），用中文写，
   不要写阿拉伯数字。
"""


def build_system_prompt(df: pd.DataFrame) -> str:
    lines = [f"行数：{len(df)}，列数：{len(df.columns)}", "", "列："]
    for col in df.columns:
        lines.append(f"  - {col} ({df[col].dtype})")
    lines += ["", "前 3 行样本：", df.head(3).to_string()]
    # 用拼接而不是塞进模板 —— 这段里有大量 {{ }}，
    # 塞进 str.format 模板会要求把每一个都转义成 {{{{ }}}}，极易写错。
    return SYSTEM_PROMPT_TEMPLATE.format(schema="\n".join(lines)) + "\n" + PLACEHOLDER_RULES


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
    # 先把问题本身作为第一个事件吐出去 ——
    # 这样事件流才是自描述的（问题 → 过程 → 结论），
    # 前端切回历史会话时才知道"这一轮问的是什么"。
    yield _make_event(QuestionEvent, ctx, text=question)

    schema = build_system_prompt(ctx.tool_ctx.df)

    # 数字核验的"语料库"：结论里的数字必须能在这些文本里找到出处。
    #
    # 为什么要放进 schema？—— 因为行数、列名是**我们自己告诉模型的**，
    # 它说出来不算编造。不放进去的话，「共 1000 行」每次都会被误报。
    corpus: list[str] = [schema]

    messages: list[dict] = [
        {"role": "system", "content": schema},
        {"role": "user", "content": question},
    ]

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
            yield _answer_event(ctx, reply.content or "", corpus)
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
            corpus.append(obs.result or "")

            # ✅ 已完成：截断，防止超长输出撑爆模型上下文
            result_text = (obs.result or "(无输出)")[:MAX_OUTPUT_CHARS]

            # ✅ 已完成：产出观察结果事件
            yield _make_event(
                ObservationEvent,
                ctx,
                ok=obs.ok,
                result=result_text,
                chart_id=obs.chart_id,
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
        yield _answer_event(ctx, answer, corpus, truncated=True)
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
