"""事件定义 —— Agent 内核与外界之间唯一的"语言"。

**为什么要有这个文件？**

Agent 内核会产生一串"事情"：我在想 → 我要调工具 → 工具返回了 → 我算完了。

有三种消费方式：
    · 命令行：想把它打印出来看
    · 网页　：想把它实时推给浏览器
    · 测试　：想断言"事件顺序对不对"

如果内核直接 print，就只有命令行能用；
如果内核直接往浏览器推送，内核就被绑死在网络上了。

所以内核**只负责产出事件对象**，谁想怎么用是别人的事。
这一层解耦是整个项目的架构核心。

**为什么用 Pydantic 而不是普通 dataclass？**

因为事件要序列化成 JSON 发给前端，Pydantic 自带校验和序列化，
不用手写 to_dict()。而且字段类型写错了它会立刻报错。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Event(BaseModel):
    """所有事件的基类——公共字段相当于"信封上的信息"。

    收件方靠这三个字段才能把一堆事件理清楚。
    """

    seq: int
    # 第几步。前端靠它：① 排序 ② 去重（断线重连会重复收到）
    # ③ 断线后带 last-event-id 请求补发时，服务端靠它知道从哪继续

    session_id: str
    # 属于哪次对话。一个人可能同时开好几个会话，不能混

    ts: datetime = Field(default_factory=datetime.now)
    #      ← 语法：default_factory 后面给"函数名"（不加括号），
    #        Pydantic 每次创建对象时替你调用它，得到当前时间
    # 发生时刻。用 default_factory 而不是直接写 datetime.now()，
    # 原因和可变默认值一样：直接写会在"类定义时"求值一次，所有事件就同一个时间了

    type: str
    # 事件类型（"think" / "tool_call" / ...）。子类会把它收窄成固定值

    def to_sse(self) -> tuple[str, str]:
        #      ← 语法：-> 后面写返回值类型；
        #        tuple[str, str] 表示"由两个字符串组成的元组"
        """转成 SSE（Server-Sent Events）需要的 (事件名, JSON 数据) 格式。

        SSE 是浏览器接收流式数据的方式——服务器可以持续往一个连接里推数据。
        """
        return self.type, self.model_dump_json()
        #      ↑ Pydantic 自带方法：把对象变成 JSON 字符串
        #        语法：`return a, b` 会打包成一个元组 (a, b)


# ══════════════════════════════════════════════════════════════
# 五个子类。
#
# 为什么分这么细，而不是用一个 Event 加个 type 字段？
#   → 因为字段不同。ToolCallEvent 有 tool/args，
#     AnswerEvent 有 text，混在一起会有大量空字段。
#   → 而且分开后，前端可以按类型决定怎么渲染。
# ══════════════════════════════════════════════════════════════


class QuestionEvent(Event):
    """用户这次问的问题。

    **每一轮分析的第一个事件。**

    为什么必须有它？
      没有的话，事件流是"残缺"的 —— 你能看到 Agent 想了什么、调了什么工具，
      但不知道它**在回答什么问题**。

      后果很具体：切回历史会话时，前端只能拿到 trace_event，
      看到的是一堆没有上下文的思考步骤，用户问过什么完全丢失。

    加上它之后，事件流就是**自描述**的：
      以 QuestionEvent 开头，以 AnswerEvent 结尾，中间是过程。
      前端只要按 QuestionEvent 切分，就能还原出完整的对话历史。
    """

    type: Literal["question"] = "question"
    text: str


class ThinkEvent(Event):
    """模型的"思考"——它说的话，但还不是最终结论。

    这和 AnswerEvent 的区别很重要：
      · ThinkEvent 是**过程**，前端显示成灰色的中间行
      · AnswerEvent 是**结果**，前端显示成正式的结论气泡

    很多时候模型在请求工具之前会先说一句"我需要先看看数据结构"，
    那就是 ThinkEvent。
    """

    type: Literal["think"] = "think"
    #      ← 语法：Literal["think"] 意思是"这个字段的值只能是 'think'"
    text: str


class ToolCallEvent(Event):
    """模型请求调用某个工具。

    注意：这只是"请求"。真正执行工具的是我们的代码（见 agent.py），
    模型自己没有执行能力——它只是告诉我们"我想调这个、参数是这些"。
    """

    type: Literal["tool_call"] = "tool_call"
    tool: str
    args: dict        # ← 语法：dict 就是字典 {键: 值}


class ObservationEvent(Event):
    """工具执行的结果。

    ⚠️ `ok` 这个字段是核心设计，不是装饰：

    工具执行失败时（比如模型写的代码报错），我们**不抛异常、不中断循环**，
    而是产出一条 ok=False 的事件。这样：
      · 前端把它标红显示给用户看
      · 模型把它读进上下文，看到错误信息后自己修正重试

    **报错是一种正常的事件，不是异常。** 这正是 Agent 能自我纠错的前提。
    """

    type: Literal["observation"] = "observation"
    ok: bool          # ← 语法：bool 是布尔值，只有 True / False 两种
    result: str
    chart_id: str | None = None
    # 如果这次执行出了图，chart_id 指向后端存的那张图。
    # 注意是**存路径/ID**，不是把图片塞进事件里（那会让事件大得没法传）
    execution_id: str | None = None
    artifact_ids: list[str] = Field(default_factory=list)


class AnswerEvent(Event):
    """模型的最终结论——这次分析的答案。

    产出它就意味着：Agent 认为任务完成了，循环结束。

    结构化证据通过 execution/artifact/claim 字段表达；答案正文不再被数字反查。
    """

    type: Literal["answer"] = "answer"
    text: str

    # 没有出处的数字。**需要用户留意**。
    unverified: list[str] = Field(default_factory=list)

    # 没有出处的小整数（≤100 的整数）。可能只是计数，通常无妨，
    # 单独一组是为了别让它们淹没上面那组真正的信号。
    unverified_minor: list[str] = Field(default_factory=list)

    # 找到出处、确认是算出来的数字有几个。
    # 用途：结论里一个数字都没有时，不该显示"全部已核验"——那没意义。
    verified_count: int = 0

    # 这个结论是不是**被步数上限截断**的（只是部分结论）。
    #
    # 为什么这个标记必须在 AnswerEvent 上，而不是靠后面那个 StoppedEvent：
    #   服务端在**第一个**终态事件就结束 SSE 流（见 server.py 的 gen()）。
    #   AnswerEvent 排在前 → 网页端永远收不到 StoppedEvent，
    #   "这是部分结论"的信号就丢了。
    #   而一个不知道自己是部分的答案，比没有答案更危险。
    #
    # 背景：模型遇到开放式问题（"为什么…"）会一路深挖停不下来，
    #       跑到步数上限。这时我们会追加一条指令逼它用已有信息作答
    #       （见 agent.py 的 FORCE_ANSWER_PROMPT）。
    truncated: bool = False

    # 连续工具错误后提前收尾，避免同一个错误反复消耗全部步数。
    recovery_limited: bool = False

    # ── 历史兼容字段（旧版变量代入/数字核验）──────────────
    #
    # 为什么加字段、不加事件？
    #   因为约束是「一轮运行只产生一个终态事件」。
    #   要同时表达两件事时，加字段，不要加事件。
    #
    # 默认值全是空的 —— 老会话从库里恢复出来时没有这些字段，
    # Pydantic 的默认值让它们安全退化成「完全没做代入」，前端不会崩。

    # 成功由代码变量代入的数字有几个 —— 绿条的依据
    substituted_count: int = 0

    # 代入失败的占位符（变量不存在、格式说明符不合法）。
    # **不能静默吞掉** —— 正文里对应位置已显示「（取值失败）」。
    placeholder_errors: list[str] = Field(default_factory=list)

    # 模型自己直接写出来的阿拉伯数字（违反格式要求）。
    # 第一步只记录（用来量化），第二步用它触发重试。
    bare_numbers: list[str] = Field(default_factory=list)

    # 这份结论被要求重写了几次。第一步恒为 0 —— 字段先占位，
    # 免得第二步再改一次事件契约。
    revisions: int = 0

    # 结构化结论证据。正文不再被解析成数字来源；消费者只使用这些引用。
    claims: list[dict] = Field(default_factory=list)
    evidence_artifact_ids: list[str] = Field(default_factory=list)
    numeric_evidence: list[dict] = Field(default_factory=list)
    fact_evidence: list[dict] = Field(default_factory=list)


class ErrorEvent(Event):
    """系统级错误（不是工具报错，是系统本身出问题了）。

    和 ObservationEvent(ok=False) 的区别：
      · Observation 失败 = 模型写的代码有问题，模型自己能修
      · ErrorEvent      = 我们的系统出问题了（API 挂了、解析崩了），模型修不了
    """

    type: Literal["error"] = "error"
    scope: str
    message: str
    recoverable: bool = True
    # True = 可以重试；False = 重试也没用，得人工介入


class StoppedEvent(Event):
    """循环被强制停止——因为触发了"保险丝"。

    为什么必须有：
      Agent 可能停不下来（一直调工具），或者原地打转。
      没有保险丝的话，它会一直烧你的 API 费用。

    常见 reason：max_steps（步数超限）| user（用户点了停止）| budget（token 超预算）
    """

    type: Literal["stopped"] = "stopped"
    reason: str
