"""生成演示用的模拟数据。

跑法：.venv/Scripts/python.exe evals/make_sample_data.py

产出两项：
  data/sample_sales.csv      1000 行，适合开发与演示
  data/sample_sales_big.csv  30000 行，用于"大模型直答会算错"的对照实验
"""
import random
from pathlib import Path

import numpy as np
import pandas as pd

random.seed(7)
np.random.seed(7)

MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
# (商品, 类别, 单价)
GOODS = [
    ("可乐", "饮料", 3.5), ("牛奶", "饮料", 4.5), ("矿泉水", "饮料", 2.0),
    ("薯片", "零食", 6.0), ("巧克力", "零食", 8.0), ("饼干", "零食", 5.0),
    ("笔记本", "文具", 5.5), ("签字笔", "文具", 2.0), ("橡皮", "文具", 1.5),
]
STORES = ["东区", "西区", "北区"]
PAYMENTS = ["微信", "支付宝", "现金", "校园卡"]


def build(rows: int) -> pd.DataFrame:
    records = []
    for _ in range(rows):
        month = random.choice(MONTHS)
        day = random.randint(1, 28)
        goods, category, price = random.choice(GOODS)
        qty = random.randint(1, 10)
        records.append({
            "日期": f"{month}-{day:02d}",
            "商品": goods,
            "类别": category,
            "数量": qty,
            "单价": price,
            "金额": round(qty * price, 2),
            "门店": random.choice(STORES),
            "支付方式": random.choice(PAYMENTS),
        })
    return pd.DataFrame(records)


def main() -> None:
    out = Path("data")
    out.mkdir(parents=True, exist_ok=True)

    small = build(1000)
    small.to_csv(out / "sample_sales.csv", index=False, encoding="utf-8-sig")
    print(f"✓ data/sample_sales.csv       {len(small):>6} 行 × {len(small.columns)} 列")
    print(f"  全年总金额 = {small['金额'].sum():.2f}")

    big = build(30000)
    big.to_csv(out / "sample_sales_big.csv", index=False, encoding="utf-8-sig")
    print(f"✓ data/sample_sales_big.csv   {len(big):>6} 行 × {len(big.columns)} 列")
    print(f"  全年总金额 = {big['金额'].sum():.2f}")
    print()
    print("注意：两份数据行数不同，所以总金额不同 —— 对照实验时要用各自的标准答案。")


if __name__ == "__main__":
    main()
