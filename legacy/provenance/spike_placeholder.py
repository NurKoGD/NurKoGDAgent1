"""SPIKE —— 一次性可行性验证，**不是产品代码**。

要回答的问题只有一个：

    如果要求模型「结论里所有数字都写成 {{变量名}}」，
    它到底听不听话？听话的话，代入能不能跑通？

做法：猴补丁临时改掉系统提示词（**产品文件一个字不动**），
跑真实 API，然后把结论里的占位符求值代入。

跑法：
    PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m evals.spike_placeholder

结果出来后就该删掉这个文件 —— 它的产出是「一个答案」，不是能留的代码。
"""
from __future__ import annotations

import re
import sys

import pandas as pd

import backend.agent as agent
from backend.agent import RunContext, run_analysis
from backend.config import CHART_DIR, MAX_STEPS, load_dotenv
from backend.events import AnswerEvent, ToolCallEvent
from backend.llm import LLM
from backend.sandbox import Sandbox
from backend.tools import ToolContext

# ══════════════════════════════════════════════════════════════
# ① 要加进系统提示词的那段规矩
# ══════════════════════════════════════════════════════════════

PLACEHOLDER_RULES = """
【写结论时的硬性格式要求 —— 必须遵守】

1. 最终结论里**绝对不要自己写任何阿拉伯数字**。
   所有数字都必须写成 {{变量名}} 的形式，由程序从你算出的变量里取值填入。

   正确：9 月卖得最好，销售额 {{sales_9m:.1f}} 元，占全年 {{ratio_9m:.2%}}。
   错误：9 月卖得最好，销售额 2374.5 元，占全年约 9.7%。   ← 严禁

2. 所以你在写代码时，要先把准备引用的结果**赋给有意义名字的变量**，
   不要算完就丢掉。比如算完月度汇总，就写 `monthly = ...`，不要只 print。

3. 格式写法：{{变量名}} 或 {{变量名:格式}}。
   格式用 Python 的格式语法，常用：
       .1f    一位小数          .2f    两位小数
       .2%    百分比两位小数     ,.0f   千分位整数
       例：{{total:,.0f}} → 23,477

4. 如果某个数字确实不是算出来的（比如"第一"这类序数），用中文写，不要写阿拉伯数字。
"""

# ══════════════════════════════════════════════════════════════
# ② 猴补丁：只改本次运行的系统提示词
# ══════════════════════════════════════════════════════════════

_orig_build = agent.build_system_prompt


def _patched_build(df):
    return _orig_build(df) + "\n" + PLACEHOLDER_RULES


agent.build_system_prompt = _patched_build

# ══════════════════════════════════════════════════════════════
# ③ 代入逻辑（十几行，这是整个方案的实现核心）
# ══════════════════════════════════════════════════════════════

PLACEHOLDER = re.compile(r"\{\{([^}:]+)(?::([^}]+))?\}\}")
# 找"模型自己写的数字" —— 用来检查它有没有偷偷漏掉几个
BARE_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def fill(answer: str, ns: dict) -> tuple[str, list[str]]:
    """把 {{变量:格式}} 求值代入。返回 (代入后的文本, 出错清单)。"""
    errors: list[str] = []

    def sub(m: re.Match) -> str:
        name, spec = m.group(1).strip(), m.group(2)
        try:
            # 用沙箱自己的 globals 求值 —— 它里面已带过滤过的 __builtins__
            val = eval(name, ns)  # noqa: S307 —— spike，值由模型自己算出来
            return format(val, spec) if spec else str(val)
        except Exception as exc:  # 变量不存在 / 格式不合法
            errors.append(f"{m.group(0)} → {type(exc).__name__}: {exc}")
            return m.group(0)

    return PLACEHOLDER.sub(sub, answer), errors


# ══════════════════════════════════════════════════════════════

def run_once(df: pd.DataFrame, question: str) -> dict:
    ctx = RunContext(
        session_id="spike",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, CHART_DIR)),
        max_steps=MAX_STEPS,
    )
    llm = LLM()

    answer = ""
    for ev in run_analysis(question, llm, ctx):
        if isinstance(ev, ToolCallEvent):
            print(f"    🔧 {ev.tool}")
        elif isinstance(ev, AnswerEvent):
            answer = ev.text

    # 检查：先看原始结论里有多少占位符、多少裸数字
    slots = PLACEHOLDER.findall(answer)
    # 把占位符抠掉之后，剩下的裸数字就是模型自己写的
    stripped = PLACEHOLDER.sub("", answer)
    bare = BARE_NUMBER.findall(stripped)

    filled, errors = fill(answer, ctx.tool_ctx.sandbox.globals)

    return {
        "answer": answer,
        "filled": filled,
        "n_slots": len(slots),
        "bare": bare,
        "errors": errors,
        "tokens": (llm.tokens_in, llm.tokens_out),
    }


def main() -> int:
    load_dotenv()
    path = "data/sample_sales.csv"
    question = "哪个月卖得最好？它占全年多少？"

    df = pd.read_csv(path)
    print(f"数据集：{path}（{len(df)} 行）")
    print(f"问题：{question}")
    print("=" * 68)

    results = []
    for i in (1, 2, 3):
        print(f"\n── 第 {i} 次运行 " + "─" * 50)
        r = run_once(df, question)
        results.append(r)

        print(f"\n  【模型原始结论】")
        print("  " + r["answer"].replace("\n", "\n  "))

        print(f"\n  【统计】占位符 {r['n_slots']} 个 | "
              f"漏网的裸数字 {len(r['bare'])} 个 {r['bare'][:10]}")
        if r["errors"]:
            print(f"  【代入出错】{r['errors']}")
        else:
            print(f"  【代入】全部成功")

        print(f"\n  【代入后给用户看的】")
        print("  " + r["filled"].replace("\n", "\n  "))
        print(f"\n  [token] 输入 {r['tokens'][0]} / 输出 {r['tokens'][1]}")

    # ── 汇总 ──
    print("\n" + "=" * 68)
    ok = sum(1 for r in results if r["n_slots"] > 0 and not r["errors"])
    clean = sum(1 for r in results if not r["bare"])
    print(f"3 次运行：")
    print(f"  · 用了占位符且代入全成功：{ok} / 3")
    print(f"  · 一个裸数字都没漏（完全听话）：{clean} / 3")
    for i, r in enumerate(results, 1):
        print(f"  · 第 {i} 次：占位符 {r['n_slots']}，裸数字 {len(r['bare'])} {r['bare'][:8]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
