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


def test_publish_metric_accepts_common_model_aliases(sb):
    obs = sb.run(
        "publish_metric(name='sales_september', business_label='九月销售额', "
        "value=100, unit='元', dimensions={'月份': '九月'})"
    )

    assert obs.ok, obs.result
    publications = sb.consume_metric_publications()
    assert publications[0]["metric_id"] == "sales_september"
    assert publications[0]["label"] == "九月销售额"


def test_publish_metric_accepts_chinese_model_keyword_aliases(sb):
    obs = sb.run(
        "publish_metric(指标名称='sales_september', 业务标签='九月销售额', "
        "数值=100, 单位='元', 维度={'月份': '九月'}, "
        "公式='sum(金额)', 来源列=['月份', '金额'])"
    )

    assert obs.ok, obs.result
    publication = sb.consume_metric_publications()[0]
    assert publication["metric_id"] == "sales_september"
    assert publication["fact_id"] == "sales_september"
    assert publication["fact_type"] == "numeric"
    assert publication["label"] == "九月销售额"
    assert publication["value"] == 100
    assert publication["unit"] == "元"
    assert publication["dimensions"] == {"月份": "九月"}
    assert publication["required_dimensions"] == {"月份": "九月"}
    assert publication["context_dimensions"] == {}
    assert publication["formula"] == "sum(金额)"
    assert publication["source_columns"] == ["月份", "金额"]


def test_publish_metric_rejects_unknown_keyword_aliases(sb):
    obs = sb.run("publish_metric(业务名称='sales_september', 业务标签='九月销售额', value=100)")

    assert obs.ok is False
    assert "业务名称" in obs.result
    assert "metric_id" in obs.result


def test_publish_fact_accepts_category_value_and_separates_required_context_dimensions(sb):
    obs = sb.run(
        "publish_fact("
        "fact_id='largest_department', fact_type='category', "
        "subject='部门', predicate='员工数量最多', value='研发部', "
        "required_dimensions={'统计对象': '员工'}, context_dimensions={'排名': 1}, "
        "formula='按部门统计员工数后取最大值', source_columns=['部门', '员工编号'])"
    )

    assert obs.ok, obs.result
    fact = sb.consume_metric_publications()[0]
    assert fact["metric_id"] == "largest_department"
    assert fact["fact_type"] == "category"
    assert fact["value"] == "研发部"
    assert fact["required_dimensions"] == {"统计对象": "员工"}
    assert fact["context_dimensions"] == {"排名": 1}


def test_blocked_import_explains_preloaded_analysis_names(sb):
    obs = sb.run("import inspect")

    assert obs.ok is False
    assert "data" in obs.result
    assert "pd" in obs.result
    assert "不需要 import" in obs.result


def test_blocked_import_explains_allowed_modules_and_decimal_alternative(sb):
    """禁止导入时要能直接告诉模型可用范围和替代写法。"""
    obs = sb.run("import decimal")

    assert obs.ok is False
    assert "decimal" in obs.result
    assert "允许导入" in obs.result
    assert "float" in obs.result
    assert "numpy" in obs.result


def test_save_chart_records_chart_id(sb):
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "plt.plot([1, 2, 3])\n"
        "save_chart()"
    )
    assert obs.ok
    assert obs.chart_id is not None


def test_publish_chart_records_valid_spec_and_chart_id(sb):
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲','乙'], "
        "series=[{'name':'金额','data':[10, 20]}], unit='元')"
    )

    assert obs.ok, obs.result
    assert obs.chart_id is not None
    published = sb.consume_chart_publications()
    assert published[0]["chart_id"] == obs.chart_id
    assert published[0]["spec"]["series"][0]["data"] == [10.0, 20.0]


def test_publish_chart_rejects_invalid_spec_without_breaking_sandbox(sb):
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲'], "
        "series=[{'name':'金额','data':[10, 20]}])"
    )

    assert obs.ok is False
    assert "长度" in obs.result or "length" in obs.result.lower()


def test_publish_chart_series_error_includes_correct_shape(sb):
    """series 写错时，错误必须给出模型可直接照抄的结构。"""
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲','乙'], "
        "series=[10, 20])"
    )

    assert obs.ok is False
    assert "series=[{'name': '销售额', 'data': [10, 20]}]" in obs.result


def test_publish_chart_axis_error_includes_correct_shape(sb):
    """坐标轴必须是对象，并给出 name 字段的正确示例。"""
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲','乙'], "
        "series=[{'name':'金额','data':[10, 20]}], x_axis='月份')"
    )

    assert obs.ok is False
    assert "x_axis={'name': '月份'}" in obs.result


def test_save_chart_and_publish_chart_reuse_one_chart_id(sb):
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "publish_chart(chart_type='line', title='金额', "
        "categories=['甲','乙'], series=[{'name':'金额','data':[1,2]}])\n"
        "plt.plot([1, 2])\n"
        "save_chart()"
    )

    assert obs.ok, obs.result
    assert obs.chart_id is not None
    assert len(sb.consume_chart_publications()) == 1
    assert (sb.chart_dir / f"{obs.chart_id}.png").exists()


def test_charting_can_be_disabled_without_writing_png_or_publication(sb):
    sb.set_charting_enabled(False)
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "plt.plot([1, 2, 3])\n"
        "publish_chart(chart_type='line', title='金额', "
        "categories=['甲','乙','丙'], series=[{'name':'金额','data':[1,2,3]}])\n"
        "save_chart()"
    )

    assert obs.ok, obs.result
    assert obs.chart_id is None
    assert sb.consume_chart_publications() == []
    assert list(sb.chart_dir.glob("*.png")) == []
    assert "未明确要求绘图" in obs.result


def test_charting_block_message_can_explain_existing_chart_mode(sb):
    sb.set_charting_enabled(
        False,
        block_message="当前请求用于分析已有图表，不重新生成图表。",
    )
    obs = sb.run(
        "publish_chart(chart_type='bar', title='金额', "
        "categories=['甲','乙'], series=[{'name':'金额','data':[1,2]}])"
    )

    assert obs.ok is True
    assert "分析已有图表" in obs.result


def test_publish_chart_rejects_type_different_from_explicit_user_request(sb):
    sb.set_charting_enabled(True, expected_type="pie")
    obs = sb.run(
        "publish_chart(chart_type='line', title='销售', categories=['甲','乙'], "
        "series=[{'name':'销售额','data':[10,20]}])"
    )

    assert obs.ok is False
    assert "用户明确要求的是 pie" in obs.result
    assert "当前提交的是 line" in obs.result


def test_plot_uses_chinese_font():
    """画图必须配中文字体 —— 否则图上所有中文都变成方块 ▯▯▯。

    这是实际踩过的坑：matplotlib 默认字体 DejaVu Sans 不含中文字形，
    标题、坐标轴标签、图例全变豆腐块，答辩时很难看。
    """
    import matplotlib
    from matplotlib import font_manager

    configured = matplotlib.rcParams["font.sans-serif"]
    installed = {f.name for f in font_manager.fontManager.ttflist}
    available = [f for f in configured if f in installed]

    assert available, f"配置里没有任何已安装的字体：{configured}"

    cjk_fonts = {"Microsoft YaHei", "SimHei", "SimSun", "Noto Sans SC", "Source Han Sans SC"}
    assert cjk_fonts & set(available), (
        f"没有可用的中文字体，图上会显示方块。已配置：{configured}"
    )

    # 负号也要关掉 unicode 版本，否则 -5 会显示成 ▯5
    assert matplotlib.rcParams["axes.unicode_minus"] is False


def test_chart_renders_with_chinese_title(sb):
    """真的画一张带中文标题的图，确认不报错且文件生成。"""
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "plt.bar(['东区','西区'], [1, 2])\n"
        "plt.title('各门店销售额')\n"
        "save_chart()"
    )
    assert obs.ok, obs.result
    assert obs.chart_id is not None
    png = sb.chart_dir / f"{obs.chart_id}.png"
    assert png.exists() and png.stat().st_size > 1000
