"""对照实验：通用大模型「直接看数据」 vs 本系统「跑代码算」

跑法：
    python -m evals.compare                          # 默认用 1000 行
    python -m evals.compare data/sample_sales.csv
    python -m evals.compare data/sample_sales_5k.csv

**这是答辩最有说服力的一张表。**

做法：
  ① 把整份 CSV 塞进提示词，直接问模型要数字  ← 模拟"把表格贴进对话框"
  ② 用 pandas 算出标准答案
  ③ 比对：模型答对了几个？

预期结果（也是设计文档 §2 的论点）：
  · 数据量小时，模型多半能答对
  · 数据量变大后，准确率明显下降
  · 需要"精确定位某一行"的题几乎必错
"""
from __future__ import annotations

import sys

import pandas as pd

from backend.config import load_dotenv
from backend.llm import LLM

# (问题, 计算标准答案的表达式)
QUESTIONS: list[tuple[str, str]] = [
    ("全年销售总额是多少？只回答数字。", "data['金额'].sum()"),
    ("一共有多少行数据？只回答数字。", "len(data)"),
    ("单笔订单的最大金额是多少？只回答数字。", "data['金额'].max()"),
    ("金额这一列的平均值是多少？保留两位小数，只回答数字。", "data['金额'].mean()"),
    ("第 137 行的金额是多少？只回答数字。", "data.iloc[136]['金额']"),
    ("销量最高的商品是哪一个？只回答商品名。", "data.groupby('商品')['数量'].sum().idxmax()"),
]

PROMPT = """下面是一份数据的完整内容，请直接回答我的问题。

数据：
{csv}

问题：{q}
"""


def main(argv: list[str]) -> int:
    load_dotenv()

    path = argv[1] if len(argv) > 1 else "data/sample_sales.csv"
    df = pd.read_csv(path)
    csv_text = df.to_csv(index=False)

    print("=" * 78)
    print(f"数据集：{path}（{len(df)} 行），文本长度 {len(csv_text):,} 字符")
    print("=" * 78)

    llm = LLM()
    rows, hit = [], 0

    for question, expr in QUESTIONS:
        truth = eval(expr, {"data": df})  # noqa: S307 — 表达式是本文件写死的，不是外部输入
        if isinstance(truth, float):
            truth = round(truth, 2)

        # 「通用大模型直答」——不执行代码，只靠读文本
        try:
            reply = llm.chat([{"role": "user", "content": PROMPT.format(csv=csv_text, q=question)}])
            got = (reply.content or "").strip().replace("\n", " ")[:34]
        except Exception as exc:
            # 上下文塞不下 —— 这本身就是"三坎"里的第二坎
            got = f"[超出上下文] {type(exc).__name__}"

        ok = str(truth) in got
        hit += ok
        rows.append((question[:26], str(truth), got, ok))

    print(f"\n{'问题':<28}{'标准答案':>10}   {'大模型直接读文本':<34}{'':>4}")
    print("-" * 78)
    for q, truth, got, ok in rows:
        print(f"{q:<28}{truth:>10}   {got:<34}{'✅' if ok else '❌'}")

    print("-" * 78)
    print(f"大模型直答准确率：{hit}/{len(rows)}")
    print()
    print("说明：")
    print("  · 前几题数据量小、能完整读入，模型多半能答对")
    print("  · 需要精确定位某一行 / 精确聚合的题，最容易出错")
    print("  · 把数据换成更大的文件再跑一次，准确率会明显下降")
    print("  · 本系统的做法不同：数字由 pandas 计算得出，不是模型『看』出来的")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
