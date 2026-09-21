"""04 · 手写 Agent 循环 ★ 整个阶梯的核心

跑法：
    .venv/Scripts/python.exe learning/04_agent_loop.py

第 03 课你走完了一次「工具调用」。
但那次只有一轮：模型要一次工具，你给结果，它回答。

**真正的 Agent 会循环**：
    想 → 调工具 → 看结果 → 判断够不够 → 再想 → 再调 …… 直到它认为可以回答了

这一课就是那个循环。**项目里 backend/agent.py 的心脏，就是这 30 行。**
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

df = pd.read_csv("data/sample_sales.csv")


# ── 两个工具 ──────────────────────────────────────────────────
def list_months() -> str:
    """列出数据里有哪些月份。"""
    months = sorted(df["日期"].str[:7].unique())
    return ", ".join(months)


def get_month_total(month: int) -> float:
    """查询指定月份的销售总额。"""
    sub = df[df["日期"].str.startswith(f"2026-{month:02d}")]
    return round(float(sub["金额"].sum()), 2)


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_months",
            "description": "列出数据集里包含哪些月份。不确定数据范围时先调用它。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_month_total",
            "description": "查询指定月份的销售总额（单位：元）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "month": {"type": "integer", "description": "月份，1 到 12"}
                },
                "required": ["month"],
            },
        },
    },
]

REGISTRY = {"list_months": list_months, "get_month_total": get_month_total}

SYSTEM = """你是一个数据分析助手。通过调用工具来回答用户的问题。

要求：
- 不确定数据范围时，先调用 list_months。
- 必须真的调用工具拿到数据后再下结论，不要凭印象猜测。
- 得到足够信息后，直接用自然语言给出结论，不要再调用工具。
"""

QUESTION = "上半年（1 到 6 月）哪个月卖得最好？"
MAX_STEPS = 15          # ★ 保险丝：防止模型停不下来

# ══════════════════════════════════════════════════════════════
#                      主循环 —— 就是这里
# ══════════════════════════════════════════════════════════════

messages = [
    {"role": "system", "content": SYSTEM},
    {"role": "user", "content": QUESTION},
]

print("=" * 66)
print(f"用户：{QUESTION}")
print("=" * 66)

for step in range(1, MAX_STEPS + 1):
    resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
    msg = resp.choices[0].message

    # ── 终止条件：模型不再请求工具，说明它准备回答了 ──────────
    if not msg.tool_calls:
        print(f"\n{'=' * 66}")
        print(f"✅ 第 {step} 步：模型决定停止调用工具，给出结论：")
        print(f"\n{msg.content}")
        break

    # 模型有话说就打印出来（这是它的"思考"）
    if msg.content:
        print(f"\n💭 第 {step} 步 模型说：{msg.content.strip()}")

    # ⚠️ 必须成对追加：assistant(tool_calls) → tool(结果)
    messages.append({
        "role": "assistant",
        "content": msg.content or "",
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.function.name, "arguments": tc.function.arguments},
            }
            for tc in msg.tool_calls
        ],
    })

    # 模型这一步可能一次要调多个工具，都要处理
    for tc in msg.tool_calls:
        name = tc.function.name
        args = json.loads(tc.function.arguments)
        print(f"🔧 第 {step} 步 调用 {name}({args})")

        fn = REGISTRY.get(name)
        if fn is None:
            result = f"错误：不存在名为 {name} 的工具"
        else:
            result = str(fn(**args))

        print(f"📄          → {result}")

        messages.append({
            "role": "tool",
            "tool_call_id": tc.id,
            "content": result,
        })
else:
    print(f"\n🛑 达到步数上限 {MAX_STEPS}，强制停止。")

print()
print("=" * 66)
print(f"""
👀 这一课你要真正看懂的东西：

   1. **谁来终止循环？**
      不是你的 if-else —— 是**模型自己**。它不再请求工具，循环就结束。
      这是 Agent "自主性"最直接的体现。

   2. **每一步的决策依赖上一步的结果。**
      模型先调 list_months 知道有哪些月份，再决定查哪几个月。
      你写不出这种逻辑，因为你不知道用户会问什么。

   3. **如果模型永远不停怎么办？**
      → 所以有 MAX_STEPS。把上面那个 15 改成 2 再跑一次，看看会发生什么。
        **这就是"保险丝"。真实产品必须有。**

   4. **消息为什么必须成对追加？**
      把 "role": "tool" 那条 append 注释掉，再跑一次。
      → 你会看到 API 报错。**这是新手最容易踩的坑**，
        也是第 06 课之后 T6 测试专门盯着的东西。

   5. 这就是项目 backend/agent.py 的核心。
      项目里多出来的东西只有：事件流（让界面能显示过程）、
      沙箱（让代码能跑）、Pydantic 校验（防模型乱输出）。

      **你现在已经懂 Agent 了。** 剩下的都是工程包装。
""")
