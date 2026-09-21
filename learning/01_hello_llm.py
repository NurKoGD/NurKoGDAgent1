"""01 · 最小 LLM 调用 —— 先让模型说句话

跑法：
    .venv/Scripts/python.exe learning/01_hello_llm.py

这一课只有一个目标：**看清「一次对话」的完整全貌**。
我发出去的是什么形状，它回给我的是什么形状。

看懂这个形状，后面所有代码都只是在这个形状上做加减。
"""
import os
from pathlib import Path

from openai import OpenAI


def load_env(path: str = ".env") -> None:
    """把 .env 里的键值读进环境变量。只有几行，不需要装额外库。"""
    p = Path(path)
    if not p.exists():
        raise SystemExit(
            "❌ 找不到 .env 文件。\n"
            "   请先执行：Copy-Item .env.example .env\n"
            "   然后用记事本打开 .env，把 sk-your-key-here 换成你的真实 API Key。"
        )
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


load_env()

# ── ① 创建客户端 ──────────────────────────────────────────────
# DeepSeek 兼容 OpenAI 的接口，所以直接用 OpenAI 这个库，
# 只是把 base_url 指向 DeepSeek 的服务器。
client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
)

# ── ② 我要发出去的东西：一个「消息列表」 ──────────────────────
# 每条消息有两个字段：role（谁说的）和 content（说了什么）
#   system    = 给模型的设定/规矩
#   user      = 用户说的话
#   assistant = 模型自己的回复（多轮对话时才有）
messages = [
    {"role": "system", "content": "你是一个简洁的助手，回答不超过 20 个字。"},
    {"role": "user", "content": "用一句话解释什么是数据分析。"},
]

print("=" * 62)
print("📤 我发出去的消息：")
for m in messages:
    print(f"   [{m['role']:9s}] {m['content']}")
print("=" * 62)

# ── ③ 调用模型 ────────────────────────────────────────────────
resp = client.chat.completions.create(
    model=os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
    messages=messages,
)

# ── ④ 它回给我的东西 ──────────────────────────────────────────
msg = resp.choices[0].message

print("\n📥 它回给我的消息：")
print(f"   role       = {msg.role!r}")
print(f"   content    = {msg.content!r}")
print(f"   tool_calls = {msg.tool_calls!r}")

# ── ⑤ 花了多少钱 ──────────────────────────────────────────────
print("\n💰 本次消耗：")
print(f"   输入 tokens = {resp.usage.prompt_tokens}")
print(f"   输出 tokens = {resp.usage.completion_tokens}")

print("=" * 62)
print("""
👀 看完之后想三件事：

   1. 消息为什么是「列表」而不是一个字符串？
      → 因为多轮对话就是往这个列表里不断追加

   2. tool_calls 现在是 None。它什么时候会有值？
      → 第 03 课。**这就是 Agent 的起点。**

   3. system 那句话说"不超过 20 个字"——你改成"详细解释"，再跑一次看看
      → 这是你第一次「调参」，成本几厘钱
""")
