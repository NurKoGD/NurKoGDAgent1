"""命令行入口 —— 同一个 Agent 内核的第二种消费者。

跑法：
    python -m backend.cli data/sample_sales.csv "哪个月卖得最好？"

**这个文件存在的意义，是证明"事件流解耦"是真的：**

    内核产出事件  →  CLI 遍历事件，打印出来
                  →  网页遍历事件，转成 SSE 推给浏览器
                  →  测试遍历事件，断言顺序

三种消费方式，内核代码一行不改。这个文件本身只有几十行，
因为它唯一要做的事就是"把事件打印出来"。
"""
from __future__ import annotations

import sys

import pandas as pd

from backend.agent import RunContext, run_analysis
from backend.config import CHART_DIR, MAX_STEPS, load_dotenv
from backend.events import (
    AnswerEvent,
    ObservationEvent,
    StoppedEvent,
    ThinkEvent,
    ToolCallEvent,
)
from backend.llm import LLM
from backend.sandbox import Sandbox
from backend.tools import ToolContext

ICONS = {
    "think": "💭",
    "tool_call": "🔧",
    "observation": "📄",
    "answer": "✅",
    "error": "⚠️",
    "stopped": "🛑",
}


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print('用法：python -m backend.cli <数据文件.csv> "<你的问题>"')
        return 2

    load_dotenv()
    path, question = argv[1], argv[2]
    df = pd.read_csv(path)
    print(f"数据集：{path}（{len(df)} 行）")
    print(f"问题：{question}")
    print("=" * 66)

    ctx = RunContext(
        session_id="cli",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, CHART_DIR)),
        max_steps=MAX_STEPS,
    )
    llm = LLM()

    # ↓↓↓ 唯一要做的事：遍历事件，打印 ↓↓↓
    for event in run_analysis(question, llm, ctx):
        icon = ICONS.get(event.type, "•")

        if isinstance(event, ThinkEvent):
            print(f"{icon} {event.text}")

        elif isinstance(event, ToolCallEvent):
            print(f"{icon} {event.tool}({event.args})")

        elif isinstance(event, ObservationEvent):
            mark = "ok" if event.ok else "FAIL"
            print(f"{icon} [{mark}] {event.result.strip()[:600]}")
            if event.chart_id:
                print(f"   🖼  图表已生成：data/charts/{event.chart_id}.png")

        elif isinstance(event, AnswerEvent):
            print(f"\n{icon} {event.text}")

            # 被步数上限截断的提示 —— 放在最前，
            # 因为"这份结论本身就不完整"比别的都更要紧。
            if event.truncated:
                print(
                    "\n   ⚠️  已达步数上限，以上是 Agent 用已掌握的信息"
                    "给出的结论，可能不完整。"
                )

            # ── 变量代入 ★ 本项目的核心主张 ──
            # 三种状态，和网页端 ChatPanel 的文案保持一致
            if event.placeholder_errors or event.bare_numbers:
                # 降级态：没完全走代入
                print("\n   ⚠️  这条结论未完全由代码代入")
                if event.bare_numbers:
                    print(
                        f"       · {len(event.bare_numbers)} 处数字由模型直接写出："
                        f"{'、'.join(event.bare_numbers)}"
                    )
                if event.placeholder_errors:
                    print(f"       · {len(event.placeholder_errors)} 个变量取值失败："
                          f"{'；'.join(event.placeholder_errors)}")
                # 老核验：只有在确有未溯源数字时才提。
                # ⚠️ 不能无条件打 —— 否则会变成「⚠️ 未完全代入」+「✅ 都可溯源」
                #    自相矛盾，而那句 ✅ 正是本功能要拿掉的弱断言。
                if event.unverified:
                    print(f"\n       {len(event.unverified)} 个数字未经计算验证："
                          f"{'、'.join(event.unverified)}")
                    print("       这些数字没有出现在任何代码执行输出中，建议复核。")
                if event.unverified_minor:
                    print(f"       ℹ️  未溯源的小整数："
                          f"{'、'.join(event.unverified_minor)}（通常只是计数）")
            elif event.substituted_count:
                # 完全代入态
                print(
                    f"\n   ✅ 结论正文中 {event.substituted_count} 个数字"
                    f"均由代码变量代入（模型未直接书写数字）"
                )

        elif isinstance(event, StoppedEvent):
            print(f"\n{icon} 已停止：{event.reason}")

    print("\n" + "=" * 66)
    print(f"[token] 输入 {llm.tokens_in} / 输出 {llm.tokens_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
