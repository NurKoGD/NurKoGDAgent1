import math

import pytest

from backend.charting import normalize_chart_spec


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
