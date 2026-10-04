"""数字溯源演示 —— 不用 API，2 秒出结果。

**为什么要单独写这个脚本？**

因为数字溯源这东西，如果你靠"打真 API 跑一次看模型编不编"来验证，
你是在**赌运气** —— 模型编不编是随机的。赌输了你什么都看不到，
赌赢了也不可复现。

这个脚本把"结论"和"执行记录"直接喂给核验器，
**七个场景全部是确定性的**，每次跑结果都一样。

**分两幕**：
  第一幕（场景 1-4）—— 数值级核验：证明"模型确实会编数字"这个问题真实存在
  第二幕（场景 5-7）—— 变量级溯源：证明"数字由代码变量代入"怎么根治它
**先问题、后解法** —— 这个叙事比单演任何一幕都强。

跑法：
    PYTHONIOENCODING=utf-8 PYTHONUTF8=1 .venv/Scripts/python.exe -m legacy.provenance.demo_provenance

⚠️ 用 -m 跑（文件依赖 legacy.provenance 下的旧模块）。

**场景 1 和 2 用的是真实抓到的数据**，不是编的：
见 docs/答辩准备.md §5。
"""
from __future__ import annotations

from legacy.provenance.audit import audit_detailed
from legacy.provenance.placeholders import fill

# ══════════════════════════════════════════════════════════════
# 四个场景。每个都是 (标题, 一句话说明, 执行记录, 模型结论)
#
# "执行记录" 模拟的是：模型写的代码跑出来的输出（全部，不截断）。
# ══════════════════════════════════════════════════════════════

CASES: list[tuple[str, str, list[str], str]] = [
    (
        "场景 1 · 模型编了数字",
        "代码明明算出了 23476.5，模型总结时写成了 24477 —— 真实抓包",
        [
            "总金额: 23476.5\n"
            "最高月份: 9 2374.5\n"
            "9月占比: 10.11%",
        ],
        "根据计算，全年总销售额约为 24,477 元，其中 9 月占比约 9.7%。",
    ),
    (
        "场景 2 · 数字真的算过（不误报）",
        "结论里 12 个数字全部能在执行记录里找到出处 —— 真实运行结果",
        [
            "1     1728.0\n"
            "2     2021.5\n"
            "3     1925.0\n"
            "4     1717.5\n"
            "5     1922.5\n"
            "6     2255.5\n"
            "7     1763.0\n"
            "8     1930.0\n"
            "9     2374.5\n"
            "10    1822.5\n"
            "11    2251.5\n"
            "12    1765.0\n"
            "Name: 金额, dtype: float64\n"
            "全年总额: 23476.5\n\n"
            "销量最好的月份: 9 月，金额 2374.5\n"
            "占全年百分比: 10.11%",
        ],
        "✅ 根据实际计算，结果如下：\n\n"
        "- 卖得最好的月份是 9 月，销售额为 2374.5 元。\n"
        "- 全年总销售额为 23476.5 元，9 月占全年的 10.11%。\n\n"
        "补充参考：9 月（2374.5 元）之后是 6 月（2255.5 元）和 11 月（2251.5 元），"
        "各月销售额整体较为接近，9 月仅以微弱优势领先。",
    ),
    (
        "场景 3 · 四舍五入 + 千分位（不误报）",
        "输出是 3866.666…，结论写 3866.67；输出 23476.5，结论写 23,476.5",
        [
            "平均单价: 3866.6666666666665\n"
            "总金额: 23476.5",
        ],
        "平均单价为 3866.67 元，总金额 23,476.5 元。",
    ),
    (
        "场景 4 · 小整数单独归类",
        "「9 月」的 9 是数出来的不是算出来的，不该淹没有价值的信号",
        [
            "总金额: 23476.5",
        ],
        "数据共覆盖 12 个月，卖得最好的是 9 月，总额 99999 元。",
    ),
]


# ══════════════════════════════════════════════════════════════
# 第二幕：变量级溯源
#
# 第一幕证明"问题真实存在"（模型会编数字）。
# 第二幕证明"我们怎么根治"（数字由代码变量代入）。
# 先问题、后解法 —— 这个叙事比单演任何一幕都强。
# ══════════════════════════════════════════════════════════════

# (标题, 说明, 沙箱命名空间, 模型写的结论)
SUB_CASES: list[tuple[str, str, dict, str]] = [
    (
        "场景 5 · 数字由代码变量代入 ★",
        "模型不写数字，写 {{变量}}；代入后的数字全部来自代码",
        {"best_sales": 2374.5, "total": 23476.5, "best_ratio": 0.101058},
        "九月卖得最好，销售额 {{best_sales:.1f}} 元，"
        "占全年（{{total:,.1f}} 元）的 {{best_ratio:.2%}}。",
    ),
    (
        "场景 6 · 引用了不存在的变量（失效关闭）",
        "模型引用了没创建过的变量 —— 当场失败，而不是静默给出可疑数字",
        {"best_sales": 2374.5},
        "九月卖得最好，销售额 {{best_sales:.1f}} 元，占全年约 {{june_ratio:.2%}}。",
    ),
    (
        "场景 7 · 模型不听话，自己写了数字",
        "裸数字会被检出 —— 这是降级态，说明这条结论没走代入",
        {"best_sales": 2374.5},
        "九月卖得最好，销售额 2374.5 元，占全年约 9.7%。",
    ),
]


def render_substitution(title: str, desc: str, ns: dict, answer: str) -> None:
    """跑一个第二幕场景。格式和网页上那条状态条一致。"""
    result = fill(answer, ns)

    print("=" * 70)
    print(f"▸ {title}")
    print(f"  {desc}")
    print("-" * 70)
    print("  沙箱里的变量（模型代码算出来的）：")
    for k, v in ns.items():
        print(f"      {k} = {v!r}")
    # 标签跟着数据走 —— 场景 7 的答案**就是**自己写了数字，
    # 写死"它一个数字都没写"会和紧挨着的下一行直接打架。
    # （这是要投屏的东西，标签和输出自相矛盾很难看。）
    label = (
        "模型写的结论（注意：它一个数字都没写）"
        if "{{" in answer
        else "模型写的结论（它自己写了数字 —— 违反规矩）"
    )
    print(f"  {label}：")
    for line in answer.splitlines():
        print(f"      {line}" if line.strip() else "")
    print("-" * 70)
    print("  代入后的结论：")
    for line in result.text.splitlines():
        print(f"      {line}" if line.strip() else "")
    print("-" * 70)

    # ↓↓↓ 这一段是产品里真实显示的三种状态 ↓↓↓
    # ⚠️ 这里用的是 FillResult 的字段名（`.errors`），
    #    不是 AnswerEvent 的（`.placeholder_errors`）—— 两者名字不同。
    if result.errors or result.bare_numbers:
        print("  ⚠️  这条结论未完全由代码代入")
        if result.bare_numbers:
            print(f"       · {len(result.bare_numbers)} 处数字由模型直接写出："
                  f"{'、'.join(result.bare_numbers)}")
        if result.errors:
            print(f"       · {len(result.errors)} 个变量取值失败："
                  f"{'；'.join(result.errors)}")
    elif result.filled:
        print(f"  ✅ 结论正文中 {result.filled} 个数字"
              f"均由代码变量代入（模型未直接书写数字）")

    print()


def render(title: str, desc: str, corpus: list[str], answer: str) -> None:
    """跑一个场景并打印结果。格式和网页上那条核验条一致。"""
    result = audit_detailed(answer, corpus)

    print("=" * 70)
    print(f"▸ {title}")
    print(f"  {desc}")
    print("-" * 70)
    print("  执行记录（模型代码的真实输出）：")
    for part in corpus:
        for line in part.splitlines():
            print(f"      {line}")
    print("  模型结论：")
    for line in answer.splitlines():
        print(f"      {line}" if line.strip() else "")
    print("-" * 70)

    # ↓↓↓ 这一段是产品里真实显示的两种状态 ↓↓↓
    if result.unverified:
        print(f"  ⚠️  {len(result.unverified)} 个数字未经计算验证："
              f"{'、'.join(result.unverified)}")
        print("      这些数字没有出现在任何代码执行输出中，可能由模型推算得出，建议复核。")
    elif result.verified_count:
        print(f"  ✅ 结论中 {result.verified_count} 个数字均可追溯到代码执行输出")

    if result.unverified_minor:
        print(f"  ℹ️  未溯源的小整数：{'、'.join(result.unverified_minor)}（通常只是计数）")

    if not result.has_numbers:
        print("  （结论里没有数字可核验，不显示核验条）")

    print()


def main() -> int:
    print()
    print("数字溯源演示 —— 结论里的数字，是算出来的还是模型推的？")
    print("（本脚本不打 API，全部是确定性场景，每次跑结果一样）")
    print()

    for title, desc, corpus, answer in CASES:
        render(title, desc, corpus, answer)

    print()
    print("━" * 70)
    print("第二幕：变量级溯源 —— 让模型根本不写数字")
    print("━" * 70)
    print()

    for title, desc, ns, answer in SUB_CASES:
        render_substitution(title, desc, ns, answer)

    print("=" * 70)
    print("看懂了什么：")
    print()
    print("  第一幕（数值级核验 —— 事后查找）")
    print("    场景 1 —— 抓到了模型编的数字（24,477 和 9.7% 都不在输出里）")
    print("    场景 2 —— 真算过的数字一个都没误报（12 个全部匹配上）")
    print("    场景 3 —— 四舍五入和千分位不算编造（否则会天天误报）")
    print("    场景 4 —— 小整数单独放，不淹没真正有价值的信号")
    print()
    print("  第二幕（变量级溯源 —— 构造上杜绝）")
    print("    场景 5 —— 模型不写数字，代入的值全部由代码产生")
    print("    场景 6 —— 引用了不存在的变量当场报错（失效关闭）")
    print("    场景 7 —— 模型不听话写了数字，会被检出（降级态）")
    print()
    print("  ★ 两幕的关系：第一幕说明问题真实存在，第二幕说明怎么根治。")
    print("  ★ 场景 2 和场景 1 一样重要 —— 一个动不动就报警的核验器，")
    print("    用户三天就学会无视它了。")
    print("=" * 70)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
