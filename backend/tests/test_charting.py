import math

import pytest

from backend.charting import normalize_chart_spec, question_requests_chart


def test_normalize_bar_chart_preserves_categories_series_and_unit():
    spec = normalize_chart_spec(
        chart_type="bar",
        title="月度销售额",
        categories=["1月", "2月"],
        series=[{"name": "销售额", "data": [1200, 1800]}],
        unit="元",
    )

    assert spec == {
        "schema_version": 1,
        "chart_type": "bar",
        "title": "月度销售额",
        "categories": ["1月", "2月"],
        "series": [{"name": "销售额", "data": [1200.0, 1800.0]}],
        "unit": "元",
        "x_axis": {"name": "", "type": "category"},
        "y_axis": {"name": "", "unit": "元"},
    }


@pytest.mark.parametrize(
    "kwargs",
    [
        {"chart_type": "radar"},
        {"categories": ["1月"], "series": []},
        {"categories": ["1月"], "series": [{"name": "销售额", "data": [1, 2]}]},
        {"categories": ["1月"], "series": [{"name": "销售额", "data": [math.nan]}]},
    ],
)
def test_normalize_chart_spec_rejects_invalid_input(kwargs):
    base = {
        "chart_type": "bar",
        "title": "图表",
        "categories": ["1月"],
        "series": [{"name": "销售额", "data": [1]}],
    }
    base.update(kwargs)

    with pytest.raises(ValueError):
        normalize_chart_spec(**base)


def test_normalize_chart_spec_supports_axes_and_scatter_values():
    spec = normalize_chart_spec(
        chart_type="scatter",
        title="散点",
        categories=[1, 2],
        series=[{"name": "样本", "data": [[1, 3], [2, 4]]}],
        x_axis={"name": "x", "type": "value"},
        y_axis={"name": "y", "unit": "分"},
    )

    assert spec["chart_type"] == "scatter"
    assert spec["x_axis"] == {"name": "x", "type": "value"}
    assert spec["y_axis"] == {"name": "y", "unit": "分"}


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("哪个月卖得最好？", False),
        ("总销售额是多少？", False),
        ("把各门店销售额画成柱状图", True),
        ("请展示销售额图表", True),
        ("请可视化销售趋势", True),
        ("各个月份商品销售的饼状图", True),
        ("各个月份商品销售的饼形图", True),
        ("那你用环形图给我展示吧", True),
        ("请用圆环图展示门店占比", True),
        ("展示销售情况", False),
        ("图表中哪个月份最高", False),
        ("请生成销售情况图表", True),
        ("图表中哪个类别最高？", False),
    ],
)
def test_question_requests_chart_only_for_explicit_chart_intent(question, expected):
    assert question_requests_chart(question) is expected
