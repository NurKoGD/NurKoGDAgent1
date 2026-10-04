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

try:  # 允许 FakeLLM 和配置页面在未安装客户端依赖时正常启动/测试
    from openai import OpenAI
except ImportError:  # pragma: no cover - 真实调用时由运行依赖提供
    OpenAI = None

from backend.llm_profiles import LLMProfileSnapshot, SecretStore, secret_for_snapshot

# ══════════════════════════════════════════════════════════════
# 为什么自己定义这两个类，而不直接用 SDK 返回的对象？
#   因为 SDK 返回的是一坨复杂对象（resp.choices[0].message.tool_calls[0]...）。
#   如果业务代码到处写这个：① 换 SDK 时全要改；② 想写测试时造不出这种对象。
#   转成自己的简单类型后，两个问题都没了。
# ══════════════════════════════════════════════════════════════


# ← 语法：@dataclass 是装饰器。加了它，下面只要列字段名，
#   Python 会自动帮你生成 __init__（省掉 self.x = x 那一堆）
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


@dataclass(frozen=True)
class ProbeResult:
    status: str
    text_compatible: bool
    tools_compatible: bool
    message: str

    @classmethod
    def text_only(cls) -> "ProbeResult":
        return cls("text_ok", True, False, "连接成功，但该模型不支持工具调用")

    @classmethod
    def tools_ok(cls) -> "ProbeResult":
        return cls("tools_ok", True, True, "连接成功，支持工具调用")

    @classmethod
    def failed(cls, message: str = "连接失败，请检查地址、模型名或 API Key") -> "ProbeResult":
        return cls("failed", False, False, message)


# 测试替身。
#
# 为什么需要它？Agent 主循环要测试，但每跑一次就调一次真 API——又贵又慢、
# 依赖网络，而且模型非确定性，同样输入返回不一样，根本没法断言。
#
# 它之所以能替换掉真的 LLM，是因为**两者接口完全一样**。
# 这就是「面向接口编程」—— Agent 主循环不关心拿到的是真货还是替身。
# ══════════════════════════════════════════════════════════════


class FakeLLM:
    """测试替身。按预设脚本依次返回。"""

    def __init__(self, script: list[Reply]) -> None:
        self.script = list(script)
        self.calls: list[list[dict]] = []
        # 每次调用传的 tools（可能是 None）。
        # 为什么连 tools 也要记？—— 「逼模型收尾时不能给工具」这条约定
        # 只能靠它来断言，光看 messages 是看不出来的。
        self.tools_arg: list[list[dict] | None] = []
        self.tokens_in = 0
        self.tokens_out = 0

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        self.calls.append(list(messages))   # list() 是拷贝，否则记录会跟着变
        self.tools_arg.append(tools)
        return self.script.pop(0)           # 空列表时自己抛 IndexError


# ══════════════════════════════════════════════════════════════
# 真客户端。chat() 的核心工作是**做翻译**：
#   输入：OpenAI 格式的 messages（list[dict]）
#   输出：我们自己的 Reply（里面是 ToolCall 对象）
# ══════════════════════════════════════════════════════════════


class LLM:
    """DeepSeek 客户端（OpenAI 兼容接口）。"""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        client_type = OpenAI
        if client_type is None:
            try:
                from openai import OpenAI as client_type
            except ImportError as exc:  # pragma: no cover - deployment dependency
                raise RuntimeError("未安装 openai 依赖，请先安装 backend/requirements.txt") from exc
        self.model = model or os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
        self.client = client_type(
            api_key=api_key or os.environ["DEEPSEEK_API_KEY"],
            base_url=base_url or os.environ.get(
                "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
            ),
        )
        self.tokens_in = 0
        self.tokens_out = 0

    @classmethod
    def from_snapshot(cls, snapshot: LLMProfileSnapshot, secrets: SecretStore) -> "LLM":
        return cls(
            model=snapshot.model,
            api_key=secret_for_snapshot(snapshot, secrets),
            base_url=snapshot.base_url,
        )

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        #      ← 语法：`tools: list[dict] | None = None` 读作
        #        "tools 要么是字典列表、要么是空；不传就是 None"

        # 为什么先放进 dict，再展开调用，而不是直接写参数？
        #   因为 tools 可能是 None，传进去 API 会报参数错误。
        #   所以要"先收进字典，只有不是 None 时才塞进去"。
        kwargs: dict = {"model": self.model, "messages": messages}

        if tools is not None:
            # ← 语法：往字典里加一项的写法是——字典名["键"] = 值
            # 这就是所谓的「API 契约」：要按对方规定的方式调用它。
            kwargs["tools"] = tools

        # **kwargs 把字典拆成关键字参数
        #    create(**{"model": x, "messages": y}) 等价于 create(model=x, messages=y)
        resp = self.client.chat.completions.create(**kwargs)
        #      ← 语法：一层层取属性，最后调用方法。可以理解成"打开盒子再打开盒子"

        # 记账。项目要控制成本，每次调用都累计 token。
        if resp.usage:
            self.tokens_in += resp.usage.prompt_tokens
            self.tokens_out += resp.usage.completion_tokens

        # ─────────────────────────────────────────────────────
        # 把 SDK 的返回，转成我们自己的 Reply。
        #
        #   SDK 给的形式：  tc.id / tc.function.name / tc.function.arguments
        #   我们要的形式：  ToolCall(id=..., name=..., args=...)
        #
        #   三个坑（下面那几行分别体现了）：
        #     ⚠️ msg.tool_calls 可能是 None（模型这次没调工具）→ 用 `or []` 兜底
        #     ⚠️ tc.function.arguments 是 JSON 字符串不是 dict → 要 json.loads
        #     ⚠️ 要逐个转换 → 列表推导式
        # ─────────────────────────────────────────────────────
        msg = resp.choices[0].message
        #          ↑ [0] 是取列表的第一个元素（模型可能给多个候选，我们要第一个）

        # 逐项转换。三个细节分别在下面三行里：
        calls = [
            ToolCall(
                id=tc.id,                                    # SDK 的 id 直接用
                name=tc.function.name,                       # 名字在 .function 里面
                args=json.loads(tc.function.arguments),      # ← 字符串 → dict
            )
            for tc in (msg.tool_calls or [])                 # ← None 安全兜底
        ]

        return Reply(content=msg.content, tool_calls=calls)


_PROBE_TOOL = {
    "type": "function",
    "function": {
        "name": "probe",
        "description": "兼容性测试函数，不需要真正执行。",
        "parameters": {"type": "object", "properties": {}},
    },
}


def probe_profile(client) -> ProbeResult:
    """探测文本请求和 OpenAI 风格工具调用能力，不执行探针工具。"""
    try:
        text = client.chat([{"role": "user", "content": "请只回复：连接测试成功"}])
        if not text.content and not text.tool_calls:
            return ProbeResult.failed("服务返回了空响应")
        tools = client.chat(
            [{"role": "user", "content": "请调用 probe 工具完成连接测试"}],
            tools=[_PROBE_TOOL],
        )
        if tools.tool_calls:
            return ProbeResult.tools_ok()
        return ProbeResult.text_only()
    except Exception:
        return ProbeResult.failed()


# ══════════════════════════════════════════════════════════════
# 把 Reply 转回 OpenAI 格式的消息。
#
# 为什么需要"转回去"？
#   LLM.chat     做的是：SDK 格式  →  我们的类型（翻译进来）
#   这两个函数做的是：我们的类型  →  SDK 格式（翻译出去）
#   因为下一轮调用 LLM 时，历史消息必须按 OpenAI 的格式传回去。
#
# ⚠️ 这两个函数必须**成对使用**：
#   追加了 assistant（含 tool_calls）之后，必须紧跟一条 tool（含结果）。
#   少一条，API 直接报错 —— 这是新手最容易踩的坑。
# ══════════════════════════════════════════════════════════════


def to_assistant_message(reply: Reply) -> dict:
    """把收到的 Reply，转回 assistant 消息格式。"""
    msg: dict = {"role": "assistant", "content": reply.content or ""}
    if reply.tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {
                    "name": tc.name,
                    # ← 语法：json.dumps 是 json.loads 的反操作（dict → 字符串）。
                    #   ensure_ascii=False 让中文原样保留，不然会变成 \uXXXX
                    "arguments": json.dumps(tc.args, ensure_ascii=False),
                },
            }
            for tc in reply.tool_calls
        ]
    return msg


def to_tool_message(tool_call_id: str, content: str) -> dict:
    """把工具的执行结果，转回 tool 消息格式。

    ⚠️ 用 tool_call_id（不是工具名）来配对 —— 模型一次可能请求调好几个工具，
    靠这个 id 才知道"这条结果对应的是哪一个请求"。
    """
    return {"role": "tool", "tool_call_id": tool_call_id, "content": content}


# ══════════════════════════════════════════════════════════════
# 自测块。直接运行本文件时会执行，被 import 时不会。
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
