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
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

# ← 语法提示：这一行必须在 import pyplot **之前**执行。
#   Agg 是"只出图、不开窗口"的后端；服务器上没有屏幕，用默认后端会报错。
matplotlib.use("Agg")

# ⚠️ 中文字体配置 —— 不配的话图上所有中文都会变成方块（豆腐块）。
#
# 原因：matplotlib 默认字体 DejaVu Sans **不含中文字形**。
# 它按顺序找第一个装了的字体，所以列表里放几个常见中文名，谁在就用谁。
matplotlib.rcParams["font.sans-serif"] = [
    "Microsoft YaHei",   # Windows 自带，最稳
    "SimHei",            # 黑体
    "SimSun",            # 宋体
    "Noto Sans SC",      # Linux / 部分环境
    "DejaVu Sans",       # 兜底（没有中文，但不至于崩）
]
# 负号也是同理：默认用的是 U+2212，中文字体里大多没有这个字形，
# 结果 -5 会显示成 ▯5。换成 ASCII 的连字符就好了。
matplotlib.rcParams["axes.unicode_minus"] = False
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from backend.charting import normalize_chart_spec

# 单个工具返回值的字符上限。注意：省略提示也要算在长度内。
MAX_OUTPUT_CHARS = 3000


def _infer_fact_type(value) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float, np.number)):
        return "numeric"
    if isinstance(value, str):
        return "text"
    if hasattr(value, "isoformat"):
        return "date"
    return "text"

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
    # 结构化溯源引用；不再把溯源信息拼接到内核出口的答案文本里。
    execution_id: str | None = None
    artifact_ids: list[str] = field(default_factory=list)


def _safe_import(name, *args, **kwargs):
    """白名单导入。沙箱代码里写的 import 都会走到这里。

    **原理**：Python 里 `import os` 这句话，背后其实是在调用一个叫
    `__import__` 的内置函数。我们可以把它换成自己的版本 ——
    这样代码里的 import 就会经过我们的检查。

    没有这一层，模型写一句 `import os; os.system('...')` 就危险了。
    """
    root = name.split(".")[0]      # "os.path" → "os"，只看最外层包名
    if root not in ALLOWED_IMPORTS:
        allowed = ", ".join(sorted(ALLOWED_IMPORTS))
        raise ImportError(
            f"import '{name}' is not allowed in this sandbox. "
            f"允许导入：{allowed}。"
            "分析代码不要导入 tools、tool_utils、inspect、decimal 或 backend 内部模块；"
            "data、df、pd、np 已预置，不需要 import；需要精确数值时请使用 float 或 np。"
        )
    return builtins.__import__(name, *args, **kwargs)   # 放行，走原版


def _build_safe_builtins() -> dict:
    """造一个"过滤过的内置函数表"，塞进沙箱的 globals。

    **原理**：Python 执行代码时，找 `print`、`open`、`len` 这些内置函数，
    是从当前作用域的 `__builtins__` 里找的。

    所以只要我们在 globals 里放一个**过滤过的版本**，
    代码就找不到 `open`、`eval` 这些危险函数了 —— 写 `open(...)` 会直接
    报 `NameError: name 'open' is not defined`。

    这是"屏蔽"而不是"拦截"：给它一个不完整的世界。
    """
    # 字典推导式：遍历 builtins 里所有名字，把黑名单里的剔掉
    safe = {k: v for k, v in vars(builtins).items() if k not in _BLOCKED_BUILTINS}
    # 单独把导入函数换成白名单版本（上面那个）
    safe["__import__"] = _safe_import
    return safe


class Sandbox:
    """持有数据的执行环境。同一个实例的多次 run() 共享变量。

    ⚠️ 关键设计：`self.globals` 是**存在对象上**的，不是每次 run 时新建的。
    这就是"变量跨调用保留"的实现方式 —— 模型第一步算出的中间结果，
    第二步还能用。没有这一条，Agent 就没法分步计算。
    """

    def __init__(
        self,
        df: pd.DataFrame,
        chart_dir: str | Path,
        *,
        charting_enabled: bool = True,
    ) -> None:
        self.chart_dir = Path(chart_dir)
        self.chart_dir.mkdir(parents=True, exist_ok=True)
        # ← 语法：StringIO 是"内存里的一个文件"，用来接住 print 的输出。
        #   每次 run 都要换新的，否则会把上一次的输出混进来。
        self._stdout = io.StringIO()

        # ← 语法：str | None 表示"字符串 或 空值(None)"
        self._chart_id: str | None = None
        self._chart_spec: dict | None = None
        self._chart_publications: list[dict] = []
        self._charting_enabled = charting_enabled
        self._expected_chart_type: str | None = None
        self._chart_block_message = "已忽略绘图请求：当前问题未明确要求绘图。"
        self._chart_blocked = False
        self._metric_publications: list[dict] = []

        # 这个字典 = "模型写的代码所看到的世界"。
        # 里面有什么名字，代码里就能直接用；没有的，写了就是 NameError。
        # 这也是为什么 tools.py 的 description 必须告诉模型这些名字叫什么。
        self.globals: dict = {
            "__builtins__": _build_safe_builtins(),   # ← 过滤过的内置函数
            "pd": pd,
            "np": np,
            "data": df,
            "df": df,          # 两个名字都提供，模型爱用哪个都行
            "save_chart": self.save_chart,            # ← 出图入口
            "publish_chart": self.publish_chart,
            "publish_metric": self.publish_metric,
            "publish_fact": self.publish_fact,
        }

    # ── 出图：唯一被认可的文件写入路径 ──────────────────────
    def set_charting_enabled(
        self,
        enabled: bool,
        *,
        expected_type: str | None = None,
        block_message: str | None = None,
    ) -> None:
        """Set whether this analysis turn is allowed to create chart artifacts."""
        self._charting_enabled = bool(enabled)
        self._expected_chart_type = expected_type if enabled else None
        self._chart_block_message = (
            block_message or "已忽略绘图请求：当前问题未明确要求绘图。"
        )

    def _block_chart(self) -> str:
        self._chart_blocked = True
        plt.close("all")
        return ""

    def save_chart(self) -> str:
        """把当前 matplotlib 图保存到服务端指定目录，返回 chart_id。

        文件名由服务端生成，模型无法指定路径。
        """
        if not self._charting_enabled:
            return self._block_chart()

        chart_id = self._chart_id or uuid.uuid4().hex
        # ← 语法：Path 对象用 / 拼路径（不是除法！），等价于 os.path.join
        plt.savefig(self.chart_dir / f"{chart_id}.png", bbox_inches="tight", dpi=110)
        plt.close("all")
        self._chart_id = chart_id
        return chart_id

    def publish_chart(
        self,
        *,
        chart_type: str,
        title: str,
        categories: list,
        series: list[dict],
        unit: str | None = None,
        x_axis: dict | None = None,
        y_axis: dict | None = None,
    ) -> str:
        """Publish a validated interactive chart specification."""
        if not self._charting_enabled:
            return self._block_chart()
        if self._expected_chart_type and chart_type != self._expected_chart_type:
            raise ValueError(
                f"用户明确要求的是 {self._expected_chart_type}，"
                f"当前提交的是 {chart_type}。请修改 chart_type。"
            )

        spec = normalize_chart_spec(
            chart_type=chart_type,
            title=title,
            categories=categories,
            series=series,
            unit=unit,
            x_axis=x_axis,
            y_axis=y_axis,
        )
        chart_id = self._chart_id or uuid.uuid4().hex
        self._chart_id = chart_id
        self._chart_spec = spec
        self._chart_publications = [{"chart_id": chart_id, "spec": spec}]
        return chart_id

    def publish_metric(
        self,
        metric_id: str | None = None,
        label: str | None = None,
        value=None,
        unit: str | None = None,
        dimensions: dict | None = None,
        formula: str | None = None,
        source_columns: list[str] | None = None,
        required_dimensions: dict | None = None,
        context_dimensions: dict | None = None,
        *,
        name: str | None = None,
        business_label: str | None = None,
        **aliases,
    ) -> str:
        """Publish a metric using the legacy API, normalized to a generic fact."""
        alias_map = {
            "指标名称": "metric_id",
            "指标ID": "metric_id",
            "业务标签": "label",
            "数值": "value",
            "单位": "unit",
            "维度": "dimensions",
            "必要维度": "required_dimensions",
            "上下文维度": "context_dimensions",
            "公式": "formula",
            "来源列": "source_columns",
        }
        values = {
            "metric_id": metric_id if metric_id is not None else name,
            "label": label if label is not None else business_label,
            "value": value,
            "unit": unit,
            "dimensions": dimensions,
            "required_dimensions": required_dimensions,
            "context_dimensions": context_dimensions,
            "formula": formula,
            "source_columns": source_columns,
        }
        unknown = set(aliases) - set(alias_map)
        if unknown:
            names = ", ".join(sorted(unknown))
            raise TypeError(
                f"publish_metric() got unexpected keyword argument(s): {names}. "
                "Use metric_id, label, value, unit, dimensions, formula, source_columns."
            )
        for alias, value_from_alias in aliases.items():
            canonical = alias_map[alias]
            if values[canonical] is None:
                values[canonical] = value_from_alias

        metric_id = values["metric_id"]
        label = values["label"] or metric_id
        legacy_dimensions = values["dimensions"] or {}
        required = values["required_dimensions"] or legacy_dimensions
        context = values["context_dimensions"] or {}
        return self._record_fact(
            fact_id=metric_id,
            fact_type=_infer_fact_type(values["value"]),
            subject=label,
            predicate=None,
            value=values["value"],
            label=label,
            unit=values["unit"],
            required_dimensions=required,
            context_dimensions=context,
            formula=values["formula"],
            source_columns=values["source_columns"],
            legacy_dimensions=legacy_dimensions,
        )

    def publish_fact(
        self,
        fact_id: str,
        fact_type: str,
        subject: str,
        predicate: str,
        value,
        *,
        label: str | None = None,
        unit: str | None = None,
        required_dimensions: dict | None = None,
        context_dimensions: dict | None = None,
        formula: str | None = None,
        source_columns: list[str] | None = None,
    ) -> str:
        """Publish a typed fact of any JSON-scalar value."""
        supported_types = {"numeric", "category", "date", "boolean", "ranking", "text"}
        if fact_type not in supported_types:
            raise ValueError(f"fact_type must be one of {sorted(supported_types)}")
        inferred_label = label or " ".join(part for part in (subject, predicate) if part)
        return self._record_fact(
            fact_id=fact_id,
            fact_type=fact_type,
            subject=subject,
            predicate=predicate,
            value=value,
            label=inferred_label,
            unit=unit,
            required_dimensions=required_dimensions or {},
            context_dimensions=context_dimensions or {},
            formula=formula,
            source_columns=source_columns,
        )

    def _record_fact(
        self,
        *,
        fact_id,
        fact_type,
        subject,
        predicate,
        value,
        label,
        unit,
        required_dimensions,
        context_dimensions,
        formula,
        source_columns,
        legacy_dimensions=None,
    ) -> str:
        if not isinstance(fact_id, str) or not fact_id.strip():
            raise ValueError("fact_id/metric_id must be a non-empty string")
        if not isinstance(label, str) or not label.strip():
            raise ValueError("label must be a non-empty string")
        if not isinstance(required_dimensions, dict) or not isinstance(context_dimensions, dict):
            raise TypeError("required_dimensions and context_dimensions must be dictionaries")
        dimensions = dict(legacy_dimensions or {})
        dimensions.update(required_dimensions)
        dimensions.update(context_dimensions)
        self._metric_publications.append(
            {
                "metric_id": fact_id,
                "fact_id": fact_id,
                "fact_type": fact_type,
                "subject": subject,
                "predicate": predicate,
                "label": label,
                "value": value,
                "unit": unit,
                "dimensions": dimensions,
                "required_dimensions": required_dimensions,
                "context_dimensions": context_dimensions,
                "formula": formula,
                "source_columns": source_columns or [],
            }
        )
        return fact_id

    def consume_metric_publications(self) -> list[dict]:
        publications = list(self._metric_publications)
        self._metric_publications.clear()
        return publications

    def consume_chart_publications(self) -> list[dict]:
        publications = list(self._chart_publications)
        self._chart_publications.clear()
        return publications

    # ── 执行 ────────────────────────────────────────────────
    def run(self, code: str) -> Observation:
        """执行一次代码。**永不抛异常**——出错也返回 Observation(ok=False)。"""
        # 每次执行前清空，否则会把上一次的输出和图表混进来
        self._stdout = io.StringIO()
        self._chart_id = None
        self._chart_spec = None
        self._chart_publications.clear()
        self._chart_blocked = False
        self._metric_publications.clear()

        try:
            # redirect_stdout 把 print 的输出"改道"到我们自己的缓冲区，
            # 这样就能把它抓下来当返回值，而不是打到服务器日志里
            # ← 语法：with 块结束时会自动"恢复原状"（这里是把 print 改回正常）
            with contextlib.redirect_stdout(self._stdout):
                self._exec(code)
        except Exception:
            # ⚠️ 完整 traceback，不能只回一句"执行失败"。
            # 模型要靠错误信息（哪一行、什么类型、什么消息）来定位并修正代码。
            # 截断掉就没法自我纠错了 —— 这是本项目的核心能力，不能省。
            return Observation(ok=False, result=self._truncate(traceback.format_exc()))

        result = self._stdout.getvalue()
        if self._chart_blocked:
            result += f"{self._chart_block_message}\n"

        return Observation(
            ok=True,
            result=self._truncate(result),                    # 抓到的 print 输出
            chart_id=self._chart_id,                          # 如果这轮出图了
        )

    def _exec(self, code: str) -> None:
        """执行代码，并把"最后一条表达式"的值也捕获下来。

        为什么不直接 exec(code)？

        因为 exec 永远返回 None —— 它只执行，不接结果。
        模型很自然会写这种代码：

            data.groupby('月份')['金额'].sum()

        用 exec 跑，它算完了，但结果被丢掉了。模型看不到输出，
        会以为失败了，然后反复重试，白烧 token。

        所以要把代码拆开：最后一条如果是"表达式"，单独用 eval 求值接住。
        """
        tree = ast.parse(code, mode="exec")   # 代码文本 → 结构化的语法树
        if not tree.body:
            return

        # 星号解包：前面所有语句进 body，最后一条进 last
        *body, last = tree.body

        if body:
            exec(
                compile(ast.Module(body=body, type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

        if isinstance(last, ast.Expr):
            # 是表达式 → 用 eval 才能拿到返回值（exec 拿不到）
            value = eval(
                compile(ast.Expression(body=last.value), "<agent>", "eval"),
                self.globals,
            )
            if value is not None:
                # numpy 标量的 repr 长这样：np.int64(11600)
                # 转成 Python 原生类型再打印，模型看到的才是干净的 11600
                if isinstance(value, np.generic):
                    value = value.item()
                print(repr(value), file=self._stdout)
        else:
            # 不是表达式（是赋值、循环、import 等语句）→ 只能 exec
            exec(
                compile(ast.Module(body=[last], type_ignores=[]), "<agent>", "exec"),
                self.globals,
            )

    # ← 语法：@staticmethod 表示"这个方法不用 self"，就是个放在类里的普通函数
    @staticmethod
    def _truncate(text: str) -> str:
        """截断到 MAX_OUTPUT_CHARS。

        ⚠️ 省略提示本身也占长度，直接 text[:3000] + "..." 会超出上限。
        """
        if len(text) <= MAX_OUTPUT_CHARS:
            return text
        suffix = f"\n...[已截断，原长 {len(text)} 字符]"
        keep = max(0, MAX_OUTPUT_CHARS - len(suffix))   # ← 语法：max(a, b) 取较大的那个
        # ← 语法：切片。text[:keep] 意思是"取前 keep 个字符"
        return text[:keep] + suffix
