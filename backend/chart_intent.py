"""Deterministic chart-request intent parsing.

The parser is deliberately local and conservative.  It decides whether a
turn asks for a new chart, refers to an existing chart, needs clarification,
or is an ordinary non-chart question.  It never calls an LLM and therefore
can be used as the permission boundary before sandbox execution.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal


ChartMode = Literal["generate", "analyze_existing", "none", "clarify"]
ChartConfidence = Literal["explicit", "inferred", "ambiguous"]


@dataclass(frozen=True)
class ChartIntent:
    """The chart-related meaning extracted from one user question."""

    mode: ChartMode
    chart_type: str | None
    confidence: ChartConfidence
    matched_terms: tuple[str, ...]
    reason: str

    @property
    def allows_generation(self) -> bool:
        """Whether the sandbox may publish a new chart for this turn."""
        return self.mode == "generate"


# Longest aliases must be checked first so ``doughnut chart`` wins over
# ``doughnut``, ``pie chart`` wins over ``pie``, and ``横向柱状图`` wins over
# the shorter ``柱状图``.  Donut/doughnut terminology is normalized to the
# existing ``pie`` contract: the frontend already renders ``pie`` with an
# inner radius, so no new backend chart type is needed.
CHART_TYPE_ALIASES: dict[str, tuple[str, ...]] = {
    "pie": (
        "甜甜圈图",
        "doughnut chart",
        "donut chart",
        "环形图",
        "圆环图",
        "饼状图",
        "饼形图",
        "圆饼图",
        "饼图",
        "doughnut",
        "donut",
        "pie chart",
        "pie",
    ),
    "bar": ("横向柱状图", "柱状图", "条形图", "bar chart", "bar"),
    "line": ("折线图", "趋势图", "line chart", "line"),
    "scatter": ("散点图", "scatter plot", "scatter"),
}

_NEGATION_RE = re.compile(
    r"(?:不要|无需|不需要|不用|别|勿).{0,12}(?:画|绘|作|制|生成|展示|显示|可视化|图表|图)"
)
_TEXT_ONLY_RE = re.compile(r"(?:只要|只需|仅需|只给我|只告诉我).{0,8}(?:文字|文本|结论|答案)")
_CONCEPT_RE = re.compile(r"(?:什么是|是什么意思|如何理解|介绍一下).{0,12}(?:图表|可视化|图)")
_EXISTING_RE = re.compile(r"(?:图表中|图中|这张图|该图|已有图|从图上看|根据图表)")
_EXPLICIT_ACTION_RE = re.compile(
    r"(?:画|绘制|绘|作|制作|生成|创建|展示|显示|可视化|"
    r"draw|make|create|show|display|plot|visuali[sz]e)"
)
_CHART_OBJECT_RE = re.compile(r"(?:图表|图形|可视化|chart|plot|visuali[sz]ation)")
_AMBIGUOUS_RE = re.compile(r"(?:展示|显示|看看|看下|分析一下).{0,8}(?:销售情况|销售趋势|趋势|情况|表现)")


def normalize_question(question: str) -> str:
    """Normalize full-width text, case, and whitespace before matching."""
    if not isinstance(question, str):
        return ""
    normalized = unicodedata.normalize("NFKC", question).casefold()
    return re.sub(r"\s+", " ", normalized).strip()


def _alias_matches(question: str) -> list[tuple[str, str]]:
    """Return ``(canonical_type, matched_alias)`` in question order."""
    matches: list[tuple[int, int, str, str]] = []
    for chart_type, aliases in CHART_TYPE_ALIASES.items():
        for alias in aliases:
            alias_pattern = re.escape(alias)
            if alias.isascii() and any(char.isalpha() for char in alias):
                pattern = rf"(?<![a-z0-9]){alias_pattern}(?![a-z0-9])"
            else:
                pattern = alias_pattern
            for match in re.finditer(pattern, question, re.IGNORECASE):
                matches.append((match.start(), -(match.end() - match.start()), chart_type, match.group()))
    matches.sort(key=lambda item: (item[0], item[1], item[2]))
    selected: list[tuple[str, str]] = []
    occupied_until = -1
    for start, _negative_length, chart_type, matched in matches:
        end = start + len(matched)
        if start < occupied_until:
            continue
        selected.append((chart_type, matched))
        occupied_until = end
    return selected


def _intent(
    mode: ChartMode,
    *,
    chart_type: str | None,
    confidence: ChartConfidence,
    matched_terms: tuple[str, ...] = (),
    reason: str,
) -> ChartIntent:
    return ChartIntent(
        mode=mode,
        chart_type=chart_type,
        confidence=confidence,
        matched_terms=matched_terms,
        reason=reason,
    )


def detect_chart_intent(question: str) -> ChartIntent:
    """Classify whether a question requests, references, or avoids a chart."""
    normalized = normalize_question(question)
    if not normalized:
        return _intent(
            "none",
            chart_type=None,
            confidence="explicit",
            reason="问题为空，未请求图表",
        )

    aliases = _alias_matches(normalized)
    matched_terms = tuple(alias for _chart_type, alias in aliases)
    chart_type = aliases[0][0] if aliases else None

    if _NEGATION_RE.search(normalized) or _TEXT_ONLY_RE.search(normalized):
        return _intent(
            "none",
            chart_type=None,
            confidence="explicit",
            matched_terms=matched_terms,
            reason="用户明确不要生成图表",
        )

    if _CONCEPT_RE.search(normalized):
        return _intent(
            "none",
            chart_type=None,
            confidence="explicit",
            matched_terms=matched_terms,
            reason="用户在询问图表概念，不是在请求生成图表",
        )

    if _EXISTING_RE.search(normalized):
        return _intent(
            "analyze_existing",
            chart_type=chart_type,
            confidence="explicit",
            matched_terms=matched_terms,
            reason="用户在分析已有图表，不生成新图表",
        )

    has_explicit_action = bool(_EXPLICIT_ACTION_RE.search(normalized))
    has_chart_object = bool(_CHART_OBJECT_RE.search(normalized))
    if has_explicit_action and (has_chart_object or chart_type):
        return _intent(
            "generate",
            chart_type=chart_type,
            confidence="explicit",
            matched_terms=matched_terms,
            reason="用户明确要求生成图表",
        )

    # A type name at the end of a noun phrase is a common Chinese request,
    # e.g. “各月份商品销售的饼状图”, even without an imperative verb.
    if chart_type and normalized.endswith(matched_terms[0]):
        return _intent(
            "generate",
            chart_type=chart_type,
            confidence="inferred",
            matched_terms=matched_terms,
            reason="问题末尾明确指定了图表类型",
        )

    if _AMBIGUOUS_RE.search(normalized):
        return _intent(
            "clarify",
            chart_type=None,
            confidence="ambiguous",
            matched_terms=matched_terms,
            reason="展示对象不明确，无法判断用户是否需要生成图表",
        )

    return _intent(
        "none",
        chart_type=None,
        confidence="explicit",
        matched_terms=matched_terms,
        reason="未检测到生成新图表的明确请求",
    )
