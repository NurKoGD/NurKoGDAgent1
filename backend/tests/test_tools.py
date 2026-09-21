"""T5 的验收测试 —— 工具层。

契约：
  - tools.py 导出 ToolContext(df, sandbox) / InspectDataTool / RunPythonTool
    / TOOLS / TOOL_SCHEMAS
  - 工具永不抛异常，一律返回 Observation(ok=False, ...)
  - TOOL_SCHEMAS 是 OpenAI function calling 格式
"""
import pandas as pd
import pytest

from backend.sandbox import Sandbox
from backend.tools import TOOL_SCHEMAS, TOOLS, InspectDataTool, RunPythonTool, ToolContext


@pytest.fixture
def ctx(tmp_path):
    df = pd.DataFrame({"月份": [1, 2, 3], "金额": [3200, 2800, 5600]})
    return ToolContext(df=df, sandbox=Sandbox(df=df, chart_dir=tmp_path))


def test_inspect_data_reports_columns_and_rows(ctx):
    obs = InspectDataTool().run({}, ctx)
    assert obs.ok
    assert "月份" in obs.result
    assert "金额" in obs.result
    assert "3" in obs.result  # 行数


def test_inspect_data_ignores_extra_args(ctx):
    obs = InspectDataTool().run({"nonsense": 1}, ctx)
    assert obs.ok


def test_run_python_executes_code(ctx):
    obs = RunPythonTool().run({"code": "data['金额'].sum()"}, ctx)
    assert obs.ok
    assert "11600" in obs.result


def test_run_python_error_is_returned_not_raised(ctx):
    obs = RunPythonTool().run({"code": "1/0"}, ctx)
    assert obs.ok is False
    assert "ZeroDivisionError" in obs.result


def test_run_python_missing_code_arg_returns_error(ctx):
    obs = RunPythonTool().run({}, ctx)
    assert obs.ok is False
    assert "code" in obs.result


def test_tools_registry_contains_both_tools():
    assert set(TOOLS.keys()) == {"inspect_data", "run_python"}


def test_tool_schemas_are_openai_format():
    names = {s["function"]["name"] for s in TOOL_SCHEMAS}
    assert names == {"inspect_data", "run_python"}
    for schema in TOOL_SCHEMAS:
        assert schema["type"] == "function"
        assert "description" in schema["function"]
        assert "parameters" in schema["function"]
