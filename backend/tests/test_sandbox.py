"""T4 的验收测试 —— 代码沙箱。

这是整个项目最容易写错的一块。11 个测试，请逐个攻破。

关键契约：
  - sandbox.py 必须导出 MAX_OUTPUT_CHARS = 3000 和 Observation(ok, result, chart_id)
  - 沙箱 globals 中必须预置 pd / np / data / df / save_chart
  - 变量跨 run() 调用持久化
  - exec 丢弃表达式值，必须用 AST 兜底捕获
  - 截断后的**总长度**（含省略提示）不得超过 MAX_OUTPUT_CHARS
"""
import pandas as pd
import pytest

from backend.sandbox import Sandbox


@pytest.fixture
def sb(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return Sandbox(df=df, chart_dir=tmp_path)


def test_variables_persist_across_calls(sb):
    """核心需求：第一次定义的变量，第二次必须还能访问。"""
    sb.run("x = 41")
    obs = sb.run("x + 1")
    assert obs.ok
    assert "42" in obs.result


def test_dataframe_is_preloaded(sb):
    obs = sb.run("data['金额'].sum()")
    assert obs.ok
    assert "11600" in obs.result


def test_last_expression_value_is_captured(sb):
    """exec 不返回表达式值，必须用 AST 兜底捕获。"""
    obs = sb.run("data['金额'].sum()")
    assert obs.ok
    assert "11600" in obs.result


def test_print_output_is_captured(sb):
    obs = sb.run("print('hello')")
    assert obs.ok
    assert "hello" in obs.result


def test_multiline_with_trailing_expression(sb):
    obs = sb.run("total = data['金额'].sum()\ntotal * 2")
    assert obs.ok
    assert "23200" in obs.result


def test_exception_returns_full_traceback(sb):
    """报错时必须回传完整 traceback，否则 Agent 无法自我修正。"""
    obs = sb.run("data['不存在的列'].sum()")
    assert obs.ok is False
    assert "KeyError" in obs.result
    assert "Traceback" in obs.result


def test_output_is_truncated(sb):
    """截断后的总长度（含省略提示）不得超过上限。"""
    obs = sb.run("print('x' * 10000)")
    assert len(obs.result) <= 3000


def test_dangerous_import_is_blocked(sb):
    obs = sb.run("import os")
    assert obs.ok is False
    assert "not allowed" in obs.result.lower()


def test_open_is_blocked(sb):
    obs = sb.run("open('evil.txt', 'w')")
    assert obs.ok is False


def test_allowed_import_works(sb):
    obs = sb.run("import math\nmath.sqrt(16)")
    assert obs.ok
    assert "4.0" in obs.result


def test_save_chart_records_chart_id(sb):
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "plt.plot([1, 2, 3])\n"
        "save_chart()"
    )
    assert obs.ok
    assert obs.chart_id is not None
