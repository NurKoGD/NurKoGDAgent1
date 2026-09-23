"""教学级代码沙箱。

能力（对应你们第 05 课看到的四个问题）：
  ① 变量跨调用持久化   —— 所有 exec 共用同一个 globals 字典
  ② AST 捕获末表达式   —— exec 丢弃表达式值，用 ast 拆开单独 eval
  ③ 完整 traceback     —— 模型靠它自我纠错，不能吞
  ④ 导入白名单         —— 自定义 __import__ + 过滤内置函数

⚠️ 已知限制（必须写进报告）：
  - 代码在**当前进程**内执行，不是独立进程/容器隔离
  - Windows 无 SIGALRM，只能做软超时，`while True` 等极端情况仍可能挂住
  - 白名单挡不住所有逃逸手段
  生产环境应使用独立进程/容器 + 资源限制（内存、CPU、文件系统）。
"""
from __future__ import annotations

import ast
import builtins
import contextlib
import io
import traceback
import uuid
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 必须在 import pyplot 之前，否则需要 GUI 后端
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

# 单个工具返回值的字符上限。注意：省略提示也要算在长度内。
MAX_OUTPUT_CHARS = 3000

ALLOWED_IMPORTS = {"pandas", "numpy", "matplotlib", "datetime", "json", "math", "re"}

# 从内置函数里剔除的危险项
_BLOCKED_BUILTINS = {
    "open",          # 文件写入只允许走 save_chart
    "eval",
    "exec",
    "compile",
    "__import__",    # 换成白名单版本
    "input",
    "exit",
    "quit",
    "globals",
    "locals",
    "vars",
}


@dataclass
class Observation:
    """一次工具调用的结果。工具永不抛异常，一律返回它。"""

    ok: bool
    result: str
    chart_id: str | None = None


def _safe_import(name, *args, **kwargs):
    """白名单导入。沙箱代码里的 import 都走这里。"""
    root = name.split(".")[0]
    if root not in ALLOWED_IMPORTS:
        raise ImportError(f"import '{name}' is not allowed in this sandbox")
    return builtins.__import__(name, *args, **kwargs)


def _build_safe_builtins() -> dict:
    safe = {k: v for k, v in vars(builtins).items() if k not in _BLOCKED_BUILTINS}
    safe["__import__"] = _safe_import
    return safe


class Sandbox:
    """持有数据的执行环境。同一个实例的多次 run() 共享变量。"""

    def __init__(self, df: pd.DataFrame, chart_dir: str | Path) -> None:
        self.chart_dir = Path(chart_dir)
        self.chart_dir.mkdir(parents=True, exist_ok=True)
        self._stdout = io.StringIO()
        self._chart_id: str | None = None
        self.globals: dict = {
            "__builtins__": _build_safe_builtins(),
            "pd": pd,
            "np": np,
            "data": df,
            "df": df,          # 两个名字都提供，模型爱用哪个都行
            "save_chart": self.save_chart,
        }

    # ── 出图：唯一被认可的文件写入路径 ──────────────────────
    def save_chart(self) -> str:
        """把当前 matplotlib 图保存到服务端指定目录，返回 chart_id。

        文件名由服务端生成，模型无法指定路径。
        """
        chart_id = uuid.uuid4().hex
        plt.savefig(self.chart_dir / f"{chart_id}.png", bbox_inches="tight", dpi=110)
        plt.close("all")
        self._chart_id = chart_id
        return chart_id

    # ── 执行 ────────────────────────────────────────────────
    def run(self, code: str) -> Observation:
        self._stdout = io.StringIO()
        self._chart_id = None
        try:
            with contextlib.redirect_stdout(self._stdout):
                self._exec(code)
        except Exception:
            # 完整 traceback —— 模型靠它定位问题，不能只回一句"失败了"
            return Observation(ok=False, result=self._truncate(traceback.format_exc()))
        return Observation(
            ok=True,
            result=self._truncate(self._stdout.getvalue()),
            chart_id=self._chart_id,
        )

    def _exec(self, code: str) -> None:
        tree = ast.parse(code, mode="exec")
        if not tree.body:
            return
        *body, last = tree.body

        if body:
            exec(
                compile(ast.Module(body=body, type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

        if isinstance(last, ast.Expr):
            # exec 丢弃表达式值，这里单独 eval 取回
            value = eval(
                compile(ast.Expression(body=last.value), "<agent>", "eval"),
                self.globals,
            )
            if value is not None:
                # numpy 标量的 repr 是 np.int64(11600)，转成原生类型更好读
                if isinstance(value, np.generic):
                    value = value.item()
                print(repr(value), file=self._stdout)
        else:
            exec(
                compile(ast.Module(body=[last], type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

    @staticmethod
    def _truncate(text: str) -> str:
        """截断到 MAX_OUTPUT_CHARS。

        ⚠️ 省略提示本身也占长度，直接 text[:3000] + "..." 会超出上限。
        """
        if len(text) <= MAX_OUTPUT_CHARS:
            return text
        suffix = f"\n...[已截断，原长 {len(text)} 字符]"
        keep = max(0, MAX_OUTPUT_CHARS - len(suffix))
        return text[:keep] + suffix
