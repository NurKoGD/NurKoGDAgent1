"""LLM 封装 —— 把 DeepSeek 的返回，转成我们自己的类型。

⚠️ 这个文件是「模块」，不是「脚本」：
   - 没有 main()，不能直接跑（跑它什么都不会发生）
   - 没有 print，不自己调 API
   - 它只定义东西，等别人 import 它

   （文件最底部有个 if __name__ == "__main__" 块，那是给自己临时自测用的，
     被 import 时不会执行。）

对应学习课：learning/03_tool_calling.py
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

# ══════════════════════════════════════════════════════════════
# 第 ① 步：两个数据类  —— ✅ 已完成，不用动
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
# 第 ② 步：FakeLLM  —— ✅ 已完成，3 个测试已绿
#
# 它之所以能替换掉真的 LLM，是因为**两者接口完全一样**。
# 这就是「面向接口编程」—— Agent 主循环不关心拿到的是真货还是替身。
# ══════════════════════════════════════════════════════════════


class FakeLLM:
    """测试替身。按预设脚本依次返回。"""

    def __init__(self, script: list[Reply]) -> None:
        self.script = list(script)
        self.calls: list[list[dict]] = []
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        self.calls.append(list(messages))   # list() 是拷贝，否则记录会跟着变
        return self.script.pop(0)           # 空列表时自己抛 IndexError


# ══════════════════════════════════════════════════════════════
# 第 ③ 步：LLM —— 真调用
#
# 只有 **两处 ▼** 需要你填（第 1 步和第 3 步），其余都已写好。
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

        # ✅ 已完成
        self.model = model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        self.client = OpenAI(
            api_key=api_key or os.environ["DEEPSEEK_API_KEY"],
            base_url=base_url or os.environ.get(
                "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
            ),
        )
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        # ─────────────────────────────────────────────────────
        # 第 1 步 ▼：组装请求参数
        #
        # 为什么不直接写 create(model=..., messages=..., tools=tools)？
        #   因为 tools 可能是 None，传进去 API 会报错。
        #   所以要**先收进 dict，只有它不是 None 时才塞进去**。
        # ─────────────────────────────────────────────────────
        kwargs: dict = {"model": self.model, "messages": messages}

        # 只有 tools 不是 None 时才传它。
        # 为什么？—— 传一个 None 进去，DeepSeek 会报参数错误。
        # 这就是所谓的「API 契约」：你要按对方规定的方式调用它。
        if tools is not None:
            kwargs["tools"] = tools

        # ✅ 已完成：**kwargs 把字典拆成关键字参数
        #    create(**{"model": x, "messages": y}) 等价于 create(model=x, messages=y)
        resp = self.client.chat.completions.create(**kwargs)

        # ─────────────────────────────────────────────────────
        # 第 2 步：累加 token  —— ✅ 已完成，不用动
        #   项目要做成本控制，每次调用都记账。
        # ─────────────────────────────────────────────────────
        if resp.usage:
            self.tokens_in += resp.usage.prompt_tokens
            self.tokens_out += resp.usage.completion_tokens

        # ─────────────────────────────────────────────────────
        # 第 3 步 ▼：把 SDK 的返回，转成我们自己的 Reply
        #
        #   这是这个文件存在的全部理由：让 Agent 内核不依赖 OpenAI SDK 的对象结构。
        #
        #   SDK 给的形式：  tc.id / tc.function.name / tc.function.arguments
        #   我们要的形式：  ToolCall(id=..., name=..., args=...)
        #
        #   三个坑：
        #     ⚠️ msg.tool_calls 可能是 None（模型这次没调工具）
        #        → 想想怎么让它安全地变成空列表（提示：`or []`）
        #     ⚠️ tc.function.arguments 是 JSON **字符串**，要 json.loads 才变 dict
        #     ⚠️ 用列表推导式，一行就能写完
        # ─────────────────────────────────────────────────────
        msg = resp.choices[0].message

        # 逐项转换。三个细节分别在下面三行里：
        calls = [
            ToolCall(
                id=tc.id,                                    # SDK 的 id 直接用
                name=tc.function.name,                       # 名字在 .function 里面
                args=json.loads(tc.function.arguments),      # ← 字符串 → dict
            )
            for tc in (msg.tool_calls or [])                 # ← None 安全兜底
        ]

        # ✅ 已完成
        return Reply(content=msg.content, tool_calls=calls)


# ══════════════════════════════════════════════════════════════
# 第 ④ 步：可选。测试不查，T6 会用到。
#
# 把 Reply 转回 OpenAI 格式的消息。第 03 课里你手写过这两个 dict：
#     {"role": "assistant", "content": ..., "tool_calls": [...]}
#     {"role": "tool", "tool_call_id": ..., "content": ...}
#
# 现在抽成函数，T6 就不用重复写。
# 不写也行 —— 先让 LLM 类跑通再说。
# ══════════════════════════════════════════════════════════════


# ══════════════════════════════════════════════════════════════
# 自测块  —— ✅ 已完成，不用动
#
# 这个写法值得记住：
#   python backend/llm.py     → 会执行（走下面的自测）
#   import backend.llm        → 不会执行
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    env = Path(__file__).resolve().parents[1] / ".env"
    if not env.exists():
        raise SystemExit(f"❌ 找不到 {env}，请先复制 .env.example 为 .env 并填入 Key")
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

    print("=" * 58)
    print("自测 1 · 普通对话（模型不该调用工具）")
    print("=" * 58)
    llm = LLM()
    reply = llm.chat([{"role": "user", "content": "用一句话说你好"}])
    print(f"  content    = {reply.content!r}")
    print(f"  tool_calls = {reply.tool_calls!r}")
    print(f"  tokens     = in={llm.tokens_in} out={llm.tokens_out}")

    print()
    print("=" * 58)
    print("自测 2 · 带工具提问（模型应该请求调用工具）")
    print("=" * 58)
    demo_tools = [
        {
            "type": "function",
            "function": {
                "name": "get_sales_total",
                "description": "查询销售总额（单位：元）",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "month": {"type": "integer", "description": "月份，1 到 12"}
                    },
                    "required": ["month"],
                },
            },
        }
    ]
    reply2 = llm.chat(
        [{"role": "user", "content": "3 月份的销售额是多少？"}],
        tools=demo_tools,
    )
    print(f"  content    = {reply2.content!r}")
    print(f"  tool_calls = {reply2.tool_calls!r}")
    if reply2.tool_calls:
        tc = reply2.tool_calls[0]
        print(f"    → name = {tc.name}")
        print(f"    → args = {tc.args}    ← 注意这是 dict，不是字符串")
    else:
        print("    ⚠️ 模型没请求工具，说明第 1 步的 tools 没传进去")
    print(f"  tokens     = in={llm.tokens_in} out={llm.tokens_out}")

    print()
    print("=" * 58)
    print("✅ 判定标准：")
    print("   自测 1 的 tool_calls 应该是 []")
    print("   自测 2 的 tool_calls 应该有值，且 args 是 dict")
    print("=" * 58)
