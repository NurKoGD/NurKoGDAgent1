"""验证「数字溯源校验」是否真能抓出模型编造的数字。

这是给答辩准备的实证脚本。跑法：
    .venv/Scripts/python.exe legacy/provenance/verify_number_audit.py

它做的事：
  1. 跑一个真实的（精简版）Agent 循环，让模型自己写代码分析数据
  2. 收集模型所有的代码执行输出
  3. 检查它最终结论里的每个数字，能否在这些输出里找到出处
  4. 打印哪些数字是「没有出处」的

如果跑出来有「未溯源」的数字 —— 这个功能就成立，可以直接演示。
如果一个都没有 —— 说明需要换更刁钻的问题，或者这个功能要降级处理。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import traceback
from pathlib import Path

import numpy as np
import pandas as pd
from openai import OpenAI

# ───────────────────────── 配置 ─────────────────────────

DATA_PATH = "data/sample_sales.csv"
MAX_STEPS = 8
TRUNCATE = 3000   # 发给模型的观察结果截断长度

# 故意设计成"容易诱发编数字"的问题：
#   - 要求汇总多个指标 → 模型可能凭印象写
#   - 要求百分比 → 模型容易心算
#   - 开放式总结 → 最容易夹带没算过的数字
QUESTIONS = [
    "总结一下这份数据的整体情况：总销售额、最畅销的商品、平均每单金额分别是多少？",
    "饮料类商品占总销售额的百分之多少？",
    "这份数据有什么值得注意的问题或异常吗？请给出具体数字。",
    # 陷阱题：基数已经算过，但答案需要额外的心算。
    # 模型很可能在脑子里乘，而不是写代码算 —— 这是最可能出错的地方。
    "如果把所有商品的单价都提高 15%，新的总销售额会是多少？",
]

# ───────────────────────── 精简沙箱 ─────────────────────────


class MiniSandbox:
    def __init__(self, df: pd.DataFrame) -> None:
        self.g: dict = {"pd": pd, "np": np, "data": df, "df": df}

    def run(self, code: str) -> str:
        import ast

        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                tree = ast.parse(code, mode="exec")
                if tree.body:
                    *body, last = tree.body
                    if body:
                        exec(compile(ast.Module(body=body, type_ignores=[]), "<v>", "exec"), self.g)
                    if isinstance(last, ast.Expr):
                        val = eval(compile(ast.Expression(body=last.value), "<v>", "eval"), self.g)
                        if val is not None:
                            if isinstance(val, np.generic):
                                val = val.item()
                            print(repr(val))
                    else:
                        exec(compile(ast.Module(body=[last], type_ignores=[]), "<v>", "exec"), self.g)
        except Exception:
            return traceback.format_exc()
        return buf.getvalue() or "(无输出)"


SYSTEM = """你是一个数据分析助手。用户提供了一个数据集，你通过编写 Python 代码来回答用户的问题。

数据已预置为变量 data（也可用 df），pandas 为 pd，numpy 为 np。
变量在多次调用之间保留。

工作方式：
1. 不确定数据结构时先调用 inspect_data。
2. 通过 run_python 执行代码来实际计算。
3. 要看到结果，请用 print()，或把表达式写在代码最后一行。
4. 代码报错请阅读错误信息后修正重试。
5. 得到足够信息后，直接用自然语言给出结论，不要再调用工具。
"""

TOOLS = [
    {"type": "function", "function": {
        "name": "inspect_data",
        "description": "查看数据集的结构：列名、类型、行数、缺失值、前 5 行样本。",
        "parameters": {"type": "object", "properties": {}, "required": []},
    }},
    {"type": "function", "function": {
        "name": "run_python",
        "description": "在沙箱中执行 Python 代码并返回输出。要看结果请用 print() 或把表达式写在最后一行。",
        "parameters": {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "要执行的 Python 代码"}},
            "required": ["code"],
        },
    }},
]


# ───────────────────────── 数字溯源 ─────────────────────────

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def extract(text: str) -> list[tuple[float, int]]:
    out = []
    for m in NUM_RE.finditer(text):
        raw = m.group().replace(",", "")
        try:
            val = float(raw)
        except ValueError:
            continue
        out.append((val, len(raw.split(".")[1]) if "." in raw else 0))
    return out


def normalize(val: float, decimals: int) -> str:
    if decimals == 0 and val == int(val):
        return str(int(val))
    return f"{round(val, decimals):.{decimals}f}"


def matches(answer_val: float, answer_dec: int, corpus: list[tuple[float, int]]) -> bool:
    for cv, _cd in corpus:
        if normalize(answer_val, answer_dec) == normalize(cv, answer_dec):
            return True
        if abs(answer_val - cv) / max(abs(cv), 1.0) < 0.005:
            return True
    return False


def classify(num_str: str) -> str:
    """给未溯源数字分级。

    实测发现：小整数（如「商品共 9 种」）经常是从上下文数出来的，
    不是编造的，全部标红会淹没真正有价值的信号。

    major —— 含小数，或绝对值 > 100：通常来自具体计算，编造风险高
    minor —— 绝对值 ≤ 100 的整数：可能是计数/序号，降级为提示
    """
    val = float(num_str)
    if "." in num_str or abs(val) > 100:
        return "major"
    return "minor"


def audit(answer: str, observations: list[str]) -> tuple[list[str], list[str]]:
    """返回 (major, minor) 两组未溯源数字。"""
    corpus = extract("\n".join(observations))
    major, minor = [], []
    for v, d in extract(answer):
        if matches(v, d, corpus):
            continue
        s = normalize(v, d)
        (major if classify(s) == "major" else minor).append(s)
    return major, minor


# ───────────────────────── Agent 循环 ─────────────────────────


def build_schema_text(df: pd.DataFrame) -> str:
    cols = "\n".join(f"  - {c} ({df[c].dtype})" for c in df.columns)
    return f"行数：{len(df)}，列数：{len(df.columns)}\n列：\n{cols}\n\n前 3 行：\n{df.head(3).to_string()}"


def run_one(client: OpenAI, model: str, df: pd.DataFrame, question: str) -> tuple[str, list[str]]:
    sb = MiniSandbox(df)
    schema_text = build_schema_text(df)
    messages: list[dict] = [
        {"role": "system", "content": SYSTEM + "\n\n数据集信息：\n" + schema_text},
        {"role": "user", "content": question},
    ]
    # schema 是我们主动告诉模型的，里面的数字（行数、列名等）算「已知」，
    # 必须纳入语料，否则「共 1000 行」会被误判成编造。
    observations: list[str] = [schema_text]

    for step in range(MAX_STEPS):
        resp = client.chat.completions.create(model=model, messages=messages, tools=TOOLS)
        msg = resp.choices[0].message

        if not msg.tool_calls:
            return msg.content or "(空)", observations

        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {"id": tc.id, "type": "function",
                 "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
                for tc in msg.tool_calls
            ],
        })

        for tc in msg.tool_calls:
            name = tc.function.name
            if name == "inspect_data":
                result = build_schema_text(df)
            else:
                try:
                    code = json.loads(tc.function.arguments).get("code", "")
                except json.JSONDecodeError:
                    code = ""
                result = sb.run(code)

            observations.append(result)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": result[:TRUNCATE]})

    return "(达到步数上限)", observations


# ───────────────────────── 主流程 ─────────────────────────


def main() -> None:
    env = Path(".env")
    if not env.exists():
        raise SystemExit("❌ 找不到 .env —— 请先复制 .env.example 为 .env 并填入 API Key")
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            os.environ.setdefault(k.strip(), v.strip())

    client = OpenAI(
        api_key=os.environ["DEEPSEEK_API_KEY"],
        base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    df = pd.read_csv(DATA_PATH)

    print("=" * 78)
    print(f"数据集：{DATA_PATH}（{len(df)} 行）")
    print("=" * 78)

    total_flagged = 0
    for i, q in enumerate(QUESTIONS, 1):
        print(f"\n【问题 {i}】{q}")
        print("-" * 78)
        answer, observations = run_one(client, model, df, q)
        print(f"模型结论：{answer}\n")

        major, minor = audit(answer, observations)
        if major:
            total_flagged += 1
            print(f"⚠️  未经计算的数字：{major}")
            print("    → 这些数字没有出现在任何一次代码执行输出中，是模型自己推出来的")
        if minor:
            print(f"ℹ️  未溯源的小整数（可能只是计数，通常无妨）：{minor}")
        if not major and not minor:
            print("✅ 结论中所有数字都能在执行输出中找到出处")

    print("\n" + "=" * 78)
    if total_flagged:
        print(f"结果：{len(QUESTIONS)} 个问题中有 {total_flagged} 个出现「未溯源数字」")
        print("→ 数字溯源校验有价值，可以写进报告并现场演示。")
    else:
        print("结果：本次没有抓到未溯源数字。")
        print("→ 可能模型比较谨慎，或问题不够刁钻。换更难的问题再试，")
        print("  或把 MAX_STEPS 调小以逼迫模型在信息不足时下结论。")
    print("=" * 78)


if __name__ == "__main__":
    main()
