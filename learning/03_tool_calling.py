"""03 · 工具调用 ★ 这是 Agent 诞生的瞬间

跑法：
    .venv/Scripts/python.exe learning/03_tool_calling.py

第 01 课你看到 `tool_calls = None` —— 那时模型只是个"会说话的"。
第 02 课你学会让它按格式说话。

这一课，**`tool_calls` 会变成有值**。

那一刻发生的事情是：
    模型不再试图"回答"你的问题，而是说："我需要调用这个工具，参数是这些。"

这是「聊天机器人」和「Agent」的分界线。
"""
import json
import os
from pathlib import Path

import pandas as pd
from openai import OpenAI


def load_env(path: str = ".env") -> None:
    p = Path(path)
    if not p.exists():
        raise SystemExit("❌ 找不到 .env，请先复制 .env.example 为 .env 并填入 API Key")
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())


load_env()

client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# ── 准备数据 ──────────────────────────────────────────────────
df = pd.read_csv("data/sample_sales.csv")
print(f"数据集：{len(df)} 行\n")


# ── ① 写一个真实函数（这就是一个"工具"） ──────────────────────
def get_month_total(month: int) -> float:
    """查询指定月份的销售总额。"""
    sub = df[df["日期"].str.startswith(f"2026-{month:02d}")]
    return float(sub["金额"].sum())


# ── ② 用 JSON Schema 把这个工具"介绍"给模型 ────────────────────
# 注意：这不是给程序员看的文档，是**给模型看的**。
# 模型只能通过这段描述来理解这个工具是干什么的、参数怎么填。
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_month_total",
            "description": "查询指定月份的销售总额（单位：元）。当用户询问某个月的销售额时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "month": {
                        "type": "integer",
                        "description": "月份，取值 1 到 12",
                    }
                },
                "required": ["month"],
            },
        },
    }
]

QUESTION = "3 月份的销售额是多少？"
print("=" * 62)
print(f"用户提问：{QUESTION}")
print("=" * 62)

messages = [{"role": "user", "content": QUESTION}]

# ── ③ 第一次调用：这次带上了 tools ─────────────────────────────
resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
msg = resp.choices[0].message

print("\n🔴 第一次调用返回：")
print(f"   content    = {msg.content!r}")
print(f"   tool_calls = {msg.tool_calls!r}")
print()
print("   ↑↑↑ 看到了吗？content 是空的，tool_calls 不是 None 了。")
print("       模型没有回答你 —— 它在说「我需要调用 get_month_total」。")

if not msg.tool_calls:
    raise SystemExit("\n（模型这次没调工具，直接回答了。再跑一次或换个问法。）")

# ── ④ 把模型的要求解析出来，真的去执行 ─────────────────────────
call = msg.tool_calls[0]
fn_name = call.function.name
fn_args = json.loads(call.function.arguments)

print("\n🟡 模型要求调用：")
print(f"   函数名 = {fn_name}")
print(f"   参数   = {fn_args}   ← 注意：是模型自己填的")

result = get_month_total(**fn_args)
print(f"\n🟢 我们执行了它，得到：{result}")

# ── ⑤ 把结果塞回去，再问一次 ───────────────────────────────────
# ⚠️ 关键：assistant 的 tool_calls 消息 和 tool 的结果消息 **必须成对出现**
messages.append({
    "role": "assistant",
    "content": msg.content or "",
    "tool_calls": [
        {
            "id": call.id,
            "type": "function",
            "function": {"name": fn_name, "arguments": call.function.arguments},
        }
    ],
})
messages.append({
    "role": "tool",
    "tool_call_id": call.id,      # ← 用 id 配对，不是用名字
    "content": str(result),
})

resp2 = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
final = resp2.choices[0].message

print("\n🔵 第二次调用返回：")
print(f"   content    = {final.content!r}")
print(f"   tool_calls = {final.tool_calls!r}")

print()
print("=" * 62)
print(f"""
✅ 完整闭环走完了。你刚才做的事，就是一次「工具调用」。

   用户提问
      ↓
   模型说：我要调 get_month_total(month=3)     ← 它自己决定的
      ↓
   你的代码执行函数
      ↓
   结果塞回消息列表
      ↓
   模型看着结果，给出人话结论

👀 想三件事：

   1. 谁决定了要调用工具？—— **模型**。你只提供了工具清单，没写任何 if-else。
      这就是 Agent 和普通程序的分界线。

   2. 试着把 QUESTION 改成 "1 月到 12 月哪个月最高？"
      → 模型可能只调一次工具，然后猜；也可能调很多次。
        **它一次性只能要几个工具，要不要继续，是第 04 课的内容。**

   3. 把 get_month_total 的 description 改得含糊一点
      （比如改成"查数据"），再跑一次看看。
      → 工具描述质量直接影响模型能不能用对。
        这是真实生产环境里的头号问题之一。
""")
