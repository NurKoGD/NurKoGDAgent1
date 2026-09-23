"""LLM 封装 —— 把 DeepSeek 的返回，转成我们自己的类型。

⚠️ 这个文件是「模块」，不是「脚本」：
   - 没有 main()，不能直接跑（跑它什么都不会发生）
   - 没有 print，不自己调 API
   - 它只定义东西，等别人 import 它

为什么要有它？看第 02 步的注释。

对应学习课：learning/03_tool_calling.py（你写过的那些代码，只是换个包装）
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

# ══════════════════════════════════════════════════════════════
# 第 ① 步：两个数据类
#
# 这两个你已经很熟了 —— 04 课里 FakeLLM 的脚本就是由它们组成的。
# 照着写就行，不用思考。
# ══════════════════════════════════════════════════════════════


@dataclass
class ToolCall:
    """模型请求调用一次工具。"""

    id: str
    name: str
    args: dict


@dataclass
class Reply:
    """模型的一次回复。要么在说话（content），要么在请求工具（tool_calls）。"""

    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    # ↑ 为什么不能直接写 `= []`？
    #   Python 的经典坑：可变默认值会被所有实例共享。
    #   必须用 field(default_factory=list)。


# ══════════════════════════════════════════════════════════════
# 第 ② 步：FakeLLM —— 先写这个！
#
# 它是纯 Python，不碰 API、不碰网络。写完立刻能绿 2 个测试。
#
# 为什么需要它？（这个问题想清楚，比写代码重要）
#   因为 Agent 主循环要测试，但每跑一次测试就调一次真 API 太贵太慢。
#   有了 FakeLLM，我们可以"演"一遍完整的循环，断言事件序列对不对。
#
#   而它之所以能替换掉真的 LLM，是因为**两者接口完全一样**。
# ══════════════════════════════════════════════════════════════


class FakeLLM:
    """测试替身。按预设脚本依次返回。"""

    def __init__(self, script: list[Reply]) -> None:
        self.script = list(script)
        self.calls: list[list[dict]] = []
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        # TODO(你) —— 只有两步，很简单：

        # 1. 把这次收到的 messages 记进 self.calls
        #    ⚠️ 必须是拷贝：self.calls.append(list(messages))
        #       如果写 append(messages)，后面往 messages 里加新消息时，
        #       你记录下来的也会跟着变 —— 测试就查不到"当时"的消息了。

        # 2. 返回脚本里的下一条
        #    💡 用 self.script.pop(0)。列表空的时候它会自己抛 IndexError，
        #       这正是第 3 个测试要的，不用特意处理。

        self.calls.append(list(messages))
        return self.script.pop(0)

# ══════════════════════════════════════════════════════════════
# 第 ③ 步：LLM —— 真调用。写完 FakeLLM 再回来。
#
# 这就是 learning/03_tool_calling.py 里那段代码的"包装版"。
# 你在 03 课里写过：
#     resp = client.chat.completions.create(...)
#     msg = resp.choices[0].message
#     call = msg.tool_calls[0]
#     fn_name = call.function.name
#     fn_args = json.loads(call.function.arguments)
#
# 现在只是把它包进一个类里，让别的文件能反复用。
# ══════════════════════════════════════════════════════════════


class LLM:
    """DeepSeek 客户端（OpenAI 兼容接口）。"""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        from openai import OpenAI

        # TODO(你) —— 创建客户端：
        #   self.client = OpenAI(api_key=..., base_url=...)
        #     · api_key 参数没传就取 os.environ["DEEPSEEK_API_KEY"]
        #     · base_url 默认 "https://api.deepseek.com"
        #   再记下：self.model / self.tokens_in = 0 / self.tokens_out = 0
        #
        # 💡 model 默认值可以取 os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

        raise NotImplementedError("LLM.__init__ 还没写")

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        # TODO(你) —— 三步：

        # 1. 调用
        #    resp = self.client.chat.completions.create(model=..., messages=..., ...)
        #    ⚠️ tools 为 None 时**不要**传这个参数，否则 API 会报错。
        #       先把参数收进一个 dict，需要时再塞进去。

        # 2. 累加 token（项目要做成本控制，测试不查但别漏）
        #    resp.usage.prompt_tokens / resp.usage.completion_tokens

        # 3. 把结果转成 Reply 返回
        #    msg = resp.choices[0].message
        #    · content 直接取
        #    · tool_calls：每一项转成 ToolCall(id=..., name=..., args=...)
        #        💡 arguments 是 JSON **字符串**，要 json.loads
        #        💡 msg.tool_calls 可能是 None，直接 for 会崩

        raise NotImplementedError("LLM.chat 还没写")


# ══════════════════════════════════════════════════════════════
# 第 ④ 步（可选，测试不查，但 T6 会用到）
#
# 把 Reply 转回 OpenAI 格式的消息。第 03 课里你手写过这两个 dict：
#     messages.append({"role": "assistant", "content": ..., "tool_calls": [...]})
#     messages.append({"role": "tool", "tool_call_id": ..., "content": ...})
#
# 现在把它们抽成函数，T6 就不用重复写了。
# 不想现在写也行 —— 先让测试绿，这两步等 T6 再说。
# ══════════════════════════════════════════════════════════════
