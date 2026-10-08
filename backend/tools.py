"""工具层 —— Agent 的"手"。

Agent 内核（T6）不认识 pandas、不认识沙箱，它只知道"有一批工具可用"。
工具在中间做翻译：把模型的要求（JSON 参数）翻译成真正的函数调用。

统一协议：(args, ctx) -> Observation。**工具永不抛异常。**
新增工具不需要修改 Agent 内核 —— 这就是工具层解耦的意义。

对应学习课：learning/03_tool_calling.py（你写过的 TOOLS 列表）
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

import pandas as pd
from pydantic import BaseModel, Field

from backend.sandbox import MAX_OUTPUT_CHARS, Observation, Sandbox
from backend.provenance import ProvenanceRecorder

# ══════════════════════════════════════════════════════════════
# 工具执行时需要两样东西：数据本身，和一个能跑代码的沙箱。
# 打包成一个对象后，工具函数只收一个参数。以后要加「数据库连接」
# 之类的东西，也只改这里。
# ══════════════════════════════════════════════════════════════


@dataclass
class ToolContext:
    df: pd.DataFrame
    sandbox: Sandbox
    provenance: ProvenanceRecorder | None = None


# ══════════════════════════════════════════════════════════════
# 工具的参数定义。
#
# 用 Pydantic 定义参数，好处有两个：
#   1. 会自动校验（模型给错类型我们能发现）
#   2. 能直接生成 JSON Schema（就是发给模型的那份"说明书"）
#
# 你不用手写 JSON Schema —— 那是手写容易出错的地方。
# ══════════════════════════════════════════════════════════════


class EmptyArgs(BaseModel):
    """不需要参数的工具，用这个。"""


class RunPythonArgs(BaseModel):
    code: str = Field(description="要执行的 Python 代码")


# ══════════════════════════════════════════════════════════════
# 「所有工具长一个样」的约定。
#
# 注意它不是用来继承的——下面两个工具类都没继承它。
# 它只是说：「只要你有 name、description、args_schema、run 这四样，
# 我就把你当工具用。」这叫结构化类型（鸭子类型）。
#
# 好处：**加新工具不用改任何现有代码**。
# ══════════════════════════════════════════════════════════════


class Tool(Protocol):
    name: str
    description: str
    #      ← 语法：type[X] 表示"X 这个类本身"，不是 X 造出来的对象
    args_schema: type[BaseModel]

    def run(self, args: dict, ctx: ToolContext) -> Observation: ...


# ══════════════════════════════════════════════════════════════
# 第 ④ 步：工具一 —— inspect_data
#
# 它的输出会**直接喂给模型看**。所以要想清楚：
#   「模型为了理解这份数据，最少需要看到什么？」
# ══════════════════════════════════════════════════════════════


class InspectDataTool:
    name = "inspect_data"

    # 写给**模型**看的说明（不是给人看的文档）。
    #
    # 两句话，各管一件事：
    #   第一句 = 这工具能干什么
    #   第二句 = 什么时候该调它   ← 这才是模型最需要的
    #
    # 第二句之所以关键：模型手里有两个工具，它必须判断"现在该用哪个"。
    # 你不告诉它"不确定数据结构时先调我"，它就可能直接去写代码，然后报错。
    description = (
        "查看当前数据集的结构：列名、数据类型、行数、缺失值数量，以及前 5 行样本。"
        "在对数据的列名或内容不确定时，先调用它来了解数据长什么样。"
    )

    args_schema = EmptyArgs

    def run(self, args: dict, ctx: ToolContext) -> Observation:
        #      ← 语法：参数后面跟 : 类型 只是提示，Python 不会真检查
        # args 收下就忽略。模型偶尔多传参数，不该因为这个让工具崩掉。
        df = ctx.df
        lines = [
            f"行数：{len(df)}",
            f"列数：{len(df.columns)}",
            "",
            "列信息：",
        ]
        for col in df.columns:
            missing = int(df[col].isna().sum())
            lines.append(f"  - {col} | 类型 {df[col].dtype} | 缺失 {missing}")
        lines += ["", "前 5 行：", df.head(5).to_string()]
        return Observation(ok=True, result="\n".join(lines)[:MAX_OUTPUT_CHARS])


# ══════════════════════════════════════════════════════════════
# 第 ⑤ 步：工具二 —— run_python
#
# 这是整个项目**最关键的一个工具**。
# 它的 description 质量，直接决定模型会不会正确使用它。
# ══════════════════════════════════════════════════════════════


class RunPythonTool:
    name = "run_python"

    # 全项目最该认真写的一段文字。
    #
    # 行业调研显示：**工具描述质量直接影响模型决策准确率，
    # 有实践报告从 60% 提升到 95%。**
    #
    # 下面五句话，每一句都在堵一个具体的坑（坑的后果写在注释里）：
    #
    #   ① 工具是干什么的
    #   ② 数据变量叫什么        ← 不写：模型写的代码第一行就 NameError
    #   ③ 库的别名是什么        ← 不写：模型写 import pandas，而我们白名单里
    #                              放的是 pd，多一个 import 是无谓的开销
    #   ④ 怎么才能看到结果      ← 不写：模型算完了却看不到输出，以为失败了，
    #                              然后反复重试，白烧 token
    #   ⑤ 变量跨调用保留        ← 不写：模型每次调用都重新读文件，浪费又慢
    #   ⑥ 怎么画图              ← 不写：模型会写 plt.savefig(路径)，
    #                              而我们在沙箱里屏蔽了 open，它会失败
    description = (
        "在沙箱中执行 Python 代码并返回输出。用于对数据集做实际计算。"
        "数据集已预置为变量 data（也可写作 df），pandas 已导入为 pd，numpy 已导入为 np，"
        "不需要自己 import；禁止导入 tools、tool_utils、inspect 或 backend 内部模块。"
        "要看到结果，请使用 print()，或把表达式写在代码最后一行。"
        "变量在多次调用之间会保留，可以分步计算（例如先筛选，再对结果汇总）。"
        "只有用户明确要求画图、图表或可视化时才允许生成图表；普通数字/分类/排名问题不要画图。"
        "需要画图时，先 import matplotlib.pyplot as plt，绘图完成后调用 save_chart() 保存，"
        "不要使用 plt.savefig。为了让最终结论区显示可交互图表，"
        "请把同一段代码算出的分类和系列数据同步传给 publish_chart()；"
        "publish_chart() 的 chart_type 只支持 bar、line、scatter、pie，"
        "参数包括 title、categories、series、unit，可选 x_axis 和 y_axis。"
        "series 必须是对象列表，例如 series=[{'name': '销售额', 'data': [10, 20]}]；"
        "坐标轴必须是对象，例如 x_axis={'name': '月份'}、"
        "y_axis={'name': '销售额', 'unit': '元'}。"
        "如果同时发布事实和图表，先单独完成并确认 publish_fact()/publish_metric()，"
        "再在最后一步调用图表函数；图表失败时不要重复发布核心事实。"
        "如果需要 PNG 兼容图，请在 publish_chart() 后继续调用 save_chart()。"
        "结论有可核验的分类、日期、布尔或数值结果时，调用 publish_fact() 分别发布每个核心事实；"
        "使用英文参数 fact_id、fact_type、subject、predicate、value、required_dimensions、"
        "context_dimensions、formula、source_columns，业务值可以中文。"
        "例如 publish_fact(fact_id='best_department', fact_type='category', subject='部门', "
        "predicate='员工数最多', value=best_department, label='员工数最多的部门', "
        "required_dimensions={'统计对象':'员工'}, context_dimensions={'排名':1}, "
        "formula='按部门统计员工后取最大值', source_columns=['部门','员工编号'])。"
        "数值支持结果也要作为独立 numeric fact 发布，并提供 unit。"
        "publish_metric() 仍兼容旧代码。"
    )

    args_schema = RunPythonArgs

    def run(self, args: dict, ctx: ToolContext) -> Observation:
        code = args.get("code")

        # 模型偶尔会忘记给参数（传个空 dict 进来），或者给个 None。
        # 这时**不能抛异常** —— 一抛，Agent 循环就断了。
        # 正确做法是返回一个 ok=False 的结果，让模型自己看到错误、自己改正。
        #
        # 注意 `not code`：它同时挡住 None、空字符串、以及参数缺失三种情况。
        if not code or not isinstance(code, str):
            return Observation(
                ok=False,
                result="参数错误：缺少必需的字符串参数 'code'。请重新调用并传入代码。",
            )

        execution = ctx.provenance.start_execution(self.name, code) if ctx.provenance else None
        # 剩下的交给沙箱。沙箱内部会捕获异常并返回完整 traceback，
        # 所以这里不需要 try/except。
        observation = ctx.sandbox.run(code)
        if execution is None:
            return observation

        artifacts = ctx.provenance.finish_execution(
            execution,
            ok=observation.ok,
            result=observation.result,
            namespace=ctx.sandbox.globals,
            chart_id=observation.chart_id,
            metric_publications=ctx.sandbox.consume_metric_publications(),
        )
        observation.execution_id = execution.id
        observation.artifact_ids = [artifact.id for artifact in artifacts]
        return observation


# ══════════════════════════════════════════════════════════════
# 注册表：工具的「花名册」。
# Agent 内核拿到模型说的工具名后，就是从这里查对应的工具对象。
# ══════════════════════════════════════════════════════════════


TOOLS: dict[str, Any] = {
    InspectDataTool.name: InspectDataTool(),
    RunPythonTool.name: RunPythonTool(),
}


def _to_openai_schema(tool: Any) -> dict:
    """把工具转成 OpenAI function calling 格式。

    注意 parameters 是自动生成的 —— 用 Pydantic 的 model_json_schema()，
    不用手写 JSON Schema（手写容易出错，而且改参数时要改两处）。
    """
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.args_schema.model_json_schema(),
        },
    }


# ← 语法：TOOLS.values() 取字典里所有的"值"（不要键）；
#   右边是列表推导式，等价于 for 循环里逐个 append
TOOL_SCHEMAS: list[dict] = [_to_openai_schema(t) for t in TOOLS.values()]


# ══════════════════════════════════════════════════════════════
# 自测块。直接运行本文件时会执行。
#
# ⚠️ 跑法（注意是 -m，不是直接跑文件）：
#       python -m backend.tools
#
#   为什么？因为本文件有 `from backend.sandbox import ...`。
#     · python backend/tools.py  → sys.path 里是 backend/ 那一层，
#                                  找不到 backend 包 → ModuleNotFoundError
#     · python -m backend.tools  → sys.path 里是当前目录（项目根），
#                                  能找到 backend 包 → 正常
#
#   规则：**只要文件里有 `from backend.xxx import`，就用 -m 跑。**
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

    df = pd.read_csv("data/sample_sales.csv")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, "data/charts"))

    print("=" * 62)
    print("工具一的输出（这就是模型会看到的东西）")
    print("=" * 62)
    print(InspectDataTool().run({}, ctx).result[:600])

    print()
    print("=" * 62)
    print("工具二的输出")
    print("=" * 62)
    print("正常:", RunPythonTool().run({"code": "data['金额'].sum()"}, ctx).result[:200])
    print()
    print("报错:", RunPythonTool().run({"code": "1/0"}, ctx).result.strip().splitlines()[-1])
    print()
    print("缺参数:", RunPythonTool().run({}, ctx).result)

    print()
    print("=" * 62)
    print("发给模型的两份'说明书'（description + parameters）")
    print("=" * 62)
    for s in TOOL_SCHEMAS:
        f = s["function"]
        print(f"\n▸ {f['name']}")
        print(f"  description: {f['description'][:200]}")
        print(f"  parameters : {json.dumps(f['parameters'], ensure_ascii=False)[:200]}")
