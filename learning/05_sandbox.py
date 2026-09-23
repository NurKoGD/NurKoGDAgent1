"""05 · 代码沙箱 —— 让模型写的代码能安全地跑起来

跑法：
    .venv/Scripts/python.exe learning/05_sandbox.py   （不需要 API Key）

前四课：模型会调用工具了。
但如果工具是"执行模型写的 Python 代码"呢？那才是这个项目的形态。

这一课不讲概念，**直接给你看四个必须解决的问题**，
每一个都是"不知道就会卡一整天"的那种。

跑完你会明白 backend/sandbox.py 里那几行奇怪的代码为什么要那么写。
"""
import ast
import contextlib
import io
import traceback

import numpy as np
import pandas as pd

df = pd.read_csv("data/sample_sales.csv")

print("=" * 68)
print("问题 ①：exec 执行完，变量去哪了？")
print("=" * 68)

# 天真做法：每次执行用一个全新的空字典
exec("total = data['金额'].sum()", {"data": df})
try:
    exec("total * 2", {"data": df})
except NameError as e:
    print(f"❌ 报错：{e}")
print("""
   → 因为第二次执行用的是**另一个**空字典，total 早就没了。

   但 Agent 需要"分步计算"：
     第一步：data['金额'].sum()   → 我看看总额
     第二步：再除以订单数        → 用上一步的结果

   ✅ 解法：**所有执行共用同一个字典**（持久化的 globals）。
""")

# 正确做法：共用一个持久字典
G: dict = {"pd": pd, "np": np, "data": df, "df": df}
exec("total = data['金额'].sum()", G)
exec("print('✅ 共用字典后：total * 2 =', total * 2)", G)

print()
print("=" * 68)
print("问题 ②：exec 不会返回最后一个表达式的值")
print("=" * 68)

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    exec("data['金额'].sum()", G)
print(f"直接 exec 一表达式，抓到的输出是：{buf.getvalue()!r}")
print("""
   → 空的！这一行执行了，但结果**被丢掉了**。

   模型很自然会写「最后一行放个表达式」，它期待看到结果。
   如果拿不到，它会以为算错了 → 重试 → 白烧几轮 token。

   ✅ 解法：用 ast 把代码拆开，最后一条若是表达式，就单独用 eval 求值。
""")

# AST 兜底
def smart_run(code: str, g: dict) -> str:
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            tree = ast.parse(code, mode="exec")
            if tree.body:
                *body, last = tree.body
                if body:
                    exec(compile(ast.Module(body=body, type_ignores=[]), "<s>", "exec"), g)
                if isinstance(last, ast.Expr):
                    val = eval(compile(ast.Expression(body=last.value), "<s>", "eval"), g)
                    if val is not None:
                        if isinstance(val, np.generic):
                            val = val.item()        # np.int64(23476) → 23476，更好读
                        print(repr(val))
                else:
                    exec(compile(ast.Module(body=[last], type_ignores=[]), "<s>", "exec"), g)
    except Exception:
        return traceback.format_exc()
    return buf.getvalue() or "(无输出)"


_demo = smart_run("data['金额'].sum()", G)
print(f"✅ ast 兜底后：{_demo!r}")

print()
print("=" * 68)
print("问题 ③：报错了，模型怎么知道错在哪？")
print("=" * 68)

result = smart_run("data['销售额'].sum()", G)
print("完整回传的内容：")
print("-" * 68)
print(result)
print("-" * 68)
print("""
   → 注意 KeyError 那行，指出了**列名不对**。

   ⚠️ 如果你图省事，只回一句"执行失败"，模型就无从下手，只能瞎猜。
   ✅ 必须把 traceback **完整**交给它。Agent 的自我纠错能力全靠这个。
""")

print("=" * 68)
print("问题 ④：模型能 import os 删你文件吗？")
print("=" * 68)

import builtins

ALLOWED = {"pandas", "numpy", "matplotlib", "datetime", "json", "math", "re"}


def safe_import(name, *args, **kwargs):
    if name.split(".")[0] not in ALLOWED:
        raise ImportError(f"import '{name}' is not allowed in this sandbox")
    return builtins.__import__(name, *args, **kwargs)


SAFE_BUILTINS = {  
    k: v for k, v in vars(builtins).items()
    if k not in {"open", "eval", "exec", "compile", "__import__", "input", "exit", "quit"}
}
SAFE_BUILTINS["__import__"] = safe_import

SG = dict(G)
SG["__builtins__"] = SAFE_BUILTINS

r1 = smart_run("import os", SG).strip().splitlines()[-1]
r2 = smart_run("open('evil.txt', 'w')", SG).strip().splitlines()[-1]
r3 = smart_run("import math\nmath.sqrt(16)", SG).strip()
print(f"尝试 import os   → {r1}")
print(f"尝试 open(...)   → {r2}")
print(f"尝试 import math → {r3}")

print()
print("=" * 68)
print("""
🎯 这四个问题，就是 backend/sandbox.py 存在的全部理由。

   ① 变量持久化   → 一个持久的 globals 字典
   ② AST 末表达式 → ast.parse 拆开，最后一条单独 eval
   ③ 完整 traceback → traceback.format_exc() 原样回传
   ④ 导入白名单   → 自定义 __import__ + 过滤内置函数

   再加上：输出截断（防撑爆上下文）、软超时（防死循环）。

⚠️ 必须知道的边界：
   这是**教学级**沙箱，不是生产级隔离。
   - 代码在**当前进程**里跑，不是独立进程/容器
   - Windows 没有 SIGALRM，超时是**软超时**，while True 仍可能挂死
   - 白名单挡不住所有逃逸手段

   生产环境要用独立进程/容器 + 资源限制。
   **报告里要主动写明这一点** —— 知道自己方案的边界，比假装没有边界强。
""")
