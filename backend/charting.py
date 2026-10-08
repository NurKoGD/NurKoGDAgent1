"""Structured chart specifications shared by the sandbox and API layers."""
from __future__ import annotations

import math
import re
from numbers import Integral, Real
from typing import Any


SUPPORTED_CHART_TYPES = {"bar", "line", "scatter", "pie"}
MAX_CATEGORIES = 5000
MAX_SERIES = 12
MAX_POINTS = 60_000

# 这是“是否允许生成图表”的最小确定性闸门。
# 不能只依赖模型理解提示词，否则普通问题也可能被模型自行扩展成绘图任务。
_CHART_INTENT_PATTERNS = (
    re.compile(r"(画|绘|作|制|生成|展示|显示|做|给我).{0,16}(图|可视化)"),
    re.compile(r"可视化"),
    re.compile(r"(柱状图|条形图|折线图|饼图|散点图|直方图|趋势图)"),
    re.compile(r"\b(plot|chart|visualize|visualization)\b"),
)


def question_requests_chart(question: str) -> bool:
    """Return whether the user explicitly asks for a chart or visualization."""
    if not isinstance(question, str):
        return False
    normalized = question.strip().lower()
    return any(pattern.search(normalized) for pattern in _CHART_INTENT_PATTERNS)


def _plain_value(value: Any, *, numeric: bool = False) -> Any:
    """Convert common NumPy/Python scalars to JSON-safe values."""
    if numeric:
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError("图表数值必须是有限数字")
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("图表数值必须是有限数字")
        return result

    if isinstance(value, (str, Integral, Real, bool)) or value is None:
        if isinstance(value, Real) and not isinstance(value, bool):
            result = float(value)
            if math.isfinite(result):
                return int(result) if result.is_integer() else result
            raise ValueError("图表分类必须是有限数字或文本")
        return value

    item = getattr(value, "item", None)
    if callable(item):
        return _plain_value(item(), numeric=numeric)

    raise ValueError("图表分类必须是 JSON 可序列化的文本或数字")


def _normalize_point(value: Any) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("散点图数据必须是 [x, y] 数值对")
    return [_plain_value(value[0], numeric=True), _plain_value(value[1], numeric=True)]


def normalize_chart_spec(
    *,
    chart_type: str,
    title: str,
    categories: list,
    series: list[dict],
    unit: str | None = None,
    x_axis: dict | None = None,
    y_axis: dict | None = None,
) -> dict:
    """Validate and return a bounded, JSON-safe chart specification."""
    if chart_type not in SUPPORTED_CHART_TYPES:
        raise ValueError(f"不支持的图表类型：{chart_type}")
    if not isinstance(title, str):
        raise ValueError("图表标题必须是文本")
    if not isinstance(categories, (list, tuple)) or not categories:
        raise ValueError("图表分类不能为空")
    if len(categories) > MAX_CATEGORIES:
        raise ValueError("图表分类数量超过上限")
    if not isinstance(series, (list, tuple)) or not series:
        raise ValueError("图表系列不能为空")
    if len(series) > MAX_SERIES:
        raise ValueError("图表系列数量超过上限")

    normalized_categories = [_plain_value(value) for value in categories]
    normalized_series: list[dict[str, Any]] = []
    point_count = 0
    for item in series:
        if not isinstance(item, dict):
            raise ValueError("图表系列必须是对象")
        name = item.get("name")
        data = item.get("data")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("图表系列缺少名称")
        if not isinstance(data, (list, tuple)) or len(data) != len(normalized_categories):
            raise ValueError("图表系列数据长度必须与分类一致")

        if chart_type == "scatter":
            normalized_data = [_normalize_point(point) for point in data]
        else:
            normalized_data = [_plain_value(value, numeric=True) for value in data]
        point_count += len(normalized_data)
        if point_count > MAX_POINTS:
            raise ValueError("图表数据点数量超过上限")
        normalized_series.append({"name": name.strip(), "data": normalized_data})

    def normalize_axis(
        value: dict | None,
        default_type: str,
        default_unit: str | None = None,
        *,
        include_default_type: bool = True,
    ) -> dict:
        if value is None:
            value = {}
        if not isinstance(value, dict):
            raise ValueError("坐标轴配置必须是对象")
        axis_type = value.get("type", default_type)
        if axis_type not in {"category", "value", "time", "log"}:
            raise ValueError(f"不支持的坐标轴类型：{axis_type}")
        name = value.get("name", "")
        if not isinstance(name, str):
            raise ValueError("坐标轴名称必须是文本")
        axis_unit = value.get("unit", default_unit)
        if axis_unit is not None and not isinstance(axis_unit, str):
            raise ValueError("坐标轴单位必须是文本")
        result = {"name": name}
        if "type" in value or include_default_type:
            result["type"] = axis_type
        if axis_unit:
            result["unit"] = axis_unit
        return result

    return {
        "schema_version": 1,
        "chart_type": chart_type,
        "title": title,
        "categories": normalized_categories,
        "series": normalized_series,
        "unit": unit if isinstance(unit, str) else None,
        "x_axis": normalize_axis(x_axis, "category"),
        "y_axis": normalize_axis(y_axis, "value", unit, include_default_type=False),
    }
