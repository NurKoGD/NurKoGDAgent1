"""02 · 让模型按格式说话（结构化输出）

跑法：
    .venv/Scripts/python.exe learning/02_structured_output.py

第 01 课你看到模型会自由发挥地回一段文字。
但程序没法可靠地处理"一段文字"——你得用正则去抠，还经常抠错。

这一课解决的问题：**让模型直接吐出程序能用的数据（JSON）。**

这是 Agent 的地基之一：
Agent 需要模型用**可解析的格式**汇报"我想干什么"。
"""
import json
import os
from pathlib import Path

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

# QUESTION = "帮我把各门店的销售额画成柱状图"
QUESTION = "看看有没有不对劲的地方"

# ── 做法 A：直接问，让它自由发挥 ────────────────────────────────
print("=" * 62)
print("做法 A：自由发挥")
print("=" * 62)

resp = client.chat.completions.create(
    model=MODEL,
    messages=[{"role": "user", "content": f"判断这句话属于什么分析类型：{QUESTION}"}],
)
text = resp.choices[0].message.content
print(f"模型回复：\n{text}\n")
print("问题：这是一段自然语言。你程序里怎么判断它属于哪一类？")
print("      → 只能写正则去猜，模型换个说法你就崩了。")

# ── 做法 B：规定它必须返回 JSON ────────────────────────────────
print()
print("=" * 62)
print("做法 B：规定格式（结构化输出）")
print("=" * 62)

SCHEMA_PROMPT = """你是一个意图分类器。请判断用户的这句话属于哪类分析需求。

必须返回 JSON，格式如下，不要输出任何其他内容：
{
  "analysis_type": "trend | comparison | distribution | anomaly 四选一",
  "needs_chart": true 或 false,
  "confidence": 0 到 1 之间的小数
}

判断标准：
- trend        = 随时间变化（月度趋势、增长）
- comparison   = 不同类别之间比较（各门店、各商品）
- distribution = 占比、构成（百分比、分布）
- anomaly      = 找异常、找问题
"""

resp = client.chat.completions.create(
    model=MODEL,
    messages=[
        {"role": "system", "content": SCHEMA_PROMPT},
        {"role": "user", "content": QUESTION},
    ],
    response_format={"type": "json_object"},   # ← 关键：强制 JSON
)
raw = resp.choices[0].message.content
print(f"模型原始输出：\n{raw}\n")

data = json.loads(raw)          # ← 直接就能解析，不需要正则
print("解析后的结果：")
print(f"  分析类型 = {data['analysis_type']}")
print(f"  需要画图 = {data['needs_chart']}")
print(f"  置信度   = {data['confidence']}")

print()
print("=" * 62)
print("""
👀 想四件事：

   1. 做法 B 里，程序可以直接用 data['analysis_type'] 做判断了。
      这意味着什么？——**模型的输出可以驱动程序的流程了。**

   2. 如果模型返回的 JSON 缺了字段、或者类型不对（比如 confidence 给了字符串），
      你的程序会怎样？
      → 会崩。所以真实项目里要用 Pydantic 校验它。
        （项目里的 backend/events.py 就是这个东西）

   3. 现在把 QUESTION 换一句刁钻的，比如"看看有没有不对劲的地方"，
      看它分类分对没。**你自己试试，成本几分钱。**

   4. 这个能力在第 03 课会派上大用场：
      模型要用 JSON 格式告诉我们"我要调用哪个工具、参数是什么"。
""")
