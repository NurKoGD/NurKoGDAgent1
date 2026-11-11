"""Structured provenance records.

This module records execution facts and derived artifacts.  It deliberately does
not inspect or rewrite a final Markdown answer; an answer can only reference
evidence that was emitted while code was running.
"""
from __future__ import annotations

import hashlib
import re
import uuid
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# ``\w`` 是 Unicode 感知的，会把中文也当成“单词字符”，导致
# “销售额100元”里的数字被错误跳过。这里的边界只排除 ASCII 标识符，
# 让中文自然语言中的数字可以被识别，同时避免从变量名/小数中间截取。
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])-?\d[\d,]*(?:\.\d+)?%?")
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|`[^`]*`")
_METRIC_CLAIMS_RE = re.compile(r"<!--\s*metric_claims\s*:\s*(\[[\s\S]*?\])\s*-->")
_METRIC_CLAIMS_BLOCK_RE = re.compile(
    r"<!--\s*metric_claims\b[\s\S]*?-->\s*", re.IGNORECASE
)
_METRIC_CLAIMS_UNTERMINATED_BLOCK_RE = re.compile(
    r"<!--\s*metric_claims\b(?:(?!-->)[\s\S])*$", re.IGNORECASE
)
_METRIC_CLAIMS_TEXT_HEADER_RE = re.compile(
    r"(?im)^[ \t]*metric_claims[ \t]*:[ \t]*(?:\r?\n|$)"
)
_PLAIN_METRIC_CLAIM_RE = re.compile(
    r"^[ \t]*-[ \t]*fact_id[ \t]*:[ \t]*(?P<fact_id>[^,\r\n]+?)"
    r"[ \t]*,[ \t]*value[ \t]*:[ \t]*(?P<value>.+?)[ \t]*$",
    re.IGNORECASE,
)
_MONTH_MENTION_RE = re.compile(
    r"\d{4}\s*[-/年]\s*\d{1,2}\s*月?|"
    r"\d{1,2}\s*月|"
    r"十一月|十二月|十月|一月|二月|三月|四月|五月|六月|七月|八月|九月|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)\b",
    re.IGNORECASE,
)
_DATE_MENTION_RE = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
_BUSINESS_UNIT_RE = re.compile(
    r"%|百分比|百分点|[$€£¥₹]|元|万元|亿元|美元|欧元|英镑|日元|人民币|"
    r"USD|EUR|JPY|CNY|RMB|dollars?|euros?|"
    r"people|persons?|items?|units?|stores?|shops?|rows?|records?|steps?|"
    r"个|家|笔|次|天|件|条|户|人|位|台|箱|吨|公斤|千|万|亿",
    re.IGNORECASE,
)
_LOW_SIGNAL_CONTEXT_RE = re.compile(
    r"中间|步骤|索引|序号|记录|临时|循环|行号|下标|内部值|中间结果",
    re.IGNORECASE,
)
_MARKDOWN_TABLE_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")
_RANK_COLUMN_HEADER_RE = re.compile(
    r"^(?:序号|排名|名次|rank(?:ing)?|row\s*(?:number|no\.?)?|#)$",
    re.IGNORECASE,
)


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class ExecutionRecord:
    id: str
    session_id: str
    run_id: str
    tool_name: str
    code: str
    code_hash: str
    started_at: str
    finished_at: str | None = None
    status: str = "running"
    environment: dict[str, Any] = field(default_factory=dict)


@dataclass
class ArtifactRecord:
    id: str
    execution_id: str
    kind: str
    name: str
    value_preview: str
    schema: dict[str, Any] = field(default_factory=dict)
    unit: str | None = None
    source_rows: list[str] = field(default_factory=list)
    source_columns: list[str] = field(default_factory=list)
    parent_artifacts: list[str] = field(default_factory=list)
    lineage_quality: str = "unavailable"
    numeric_values: list[float] = field(default_factory=list)
    metric_id: str | None = None
    label: str | None = None
    dimensions: dict[str, Any] = field(default_factory=dict)
    formula: str | None = None
    fact_id: str | None = None
    fact_type: str | None = None
    subject: str | None = None
    predicate: str | None = None
    fact_value: Any = None
    value_candidates: list[Any] = field(default_factory=list)
    required_dimensions: dict[str, Any] = field(default_factory=dict)
    context_dimensions: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClaimRecord:
    id: str
    session_id: str
    answer_event_id: str
    text: str
    kind: str = "explanation"
    value: Any = None
    unit: str | None = None
    status: str = "unverified"
    numeric_evidence: list[dict[str, Any]] = field(default_factory=list)
    metric_ids: list[str] = field(default_factory=list)
    semantic_status: str = "unverified"
    metric_claims: list[dict[str, Any]] = field(default_factory=list)
    fact_evidence: list[dict[str, Any]] = field(default_factory=list)


class ProvenanceRecorder:
    """Collect immutable execution and artifact records for one analysis run."""

    def __init__(self, session_id: str, run_id: str) -> None:
        self.session_id = session_id
        self.run_id = run_id
        self.executions: list[ExecutionRecord] = []
        self.artifacts: list[ArtifactRecord] = []
        self.claims: list[ClaimRecord] = []
        self.claim_evidence: list[tuple[str, str, str]] = []

    def start_execution(self, tool_name: str, code: str) -> ExecutionRecord:
        record = ExecutionRecord(
            id=_uid("exec"),
            session_id=self.session_id,
            run_id=self.run_id,
            tool_name=tool_name,
            code=code,
            code_hash=hashlib.sha256(code.encode("utf-8")).hexdigest(),
            started_at=_now(),
        )
        self.executions.append(record)
        return record

    def finish_execution(
        self,
        record: ExecutionRecord,
        *,
        ok: bool,
        result: str,
        namespace: dict[str, Any],
        chart_id: str | None = None,
        metric_publications: list[dict] | None = None,
    ) -> list[ArtifactRecord]:
        record.finished_at = _now()
        record.status = "succeeded" if ok else "failed"
        if not ok:
            return []

        names = [name for name in namespace if not name.startswith("_")]
        changed = [
            name for name in names
            if name not in {
                "pd", "np", "data", "df", "save_chart", "publish_metric", "publish_fact"
            }
        ]
        publications = metric_publications or []
        artifacts = [
            ArtifactRecord(
                id=_uid("artifact"),
                execution_id=record.id,
                kind="metric" if publication.get("predicate") is None else "fact",
                name=publication["metric_id"],
                value_preview=repr(publication["value"])[:1000],
                schema={"type": publication.get("fact_type", "metric")},
                unit=publication.get("unit"),
                source_columns=list(publication.get("source_columns") or []),
                lineage_quality="exact" if publication.get("source_columns") else "coarse",
                numeric_values=_numeric_candidates_from_value(publication["value"]),
                metric_id=publication["metric_id"],
                label=publication["label"],
                dimensions=dict(publication.get("dimensions") or {}),
                formula=publication.get("formula"),
                fact_id=publication.get("fact_id", publication["metric_id"]),
                fact_type=publication.get("fact_type"),
                subject=publication.get("subject"),
                predicate=publication.get("predicate"),
                fact_value=publication["value"],
                value_candidates=[publication["value"]],
                required_dimensions=dict(publication.get("required_dimensions") or {}),
                context_dimensions=dict(publication.get("context_dimensions") or {}),
            )
            for publication in publications
        ]
        if artifacts:
            self.artifacts.extend(artifacts)
            return artifacts

        kind = "chart" if chart_id else _artifact_kind(result, namespace, changed)
        artifact = ArtifactRecord(
            id=_uid("artifact"),
            execution_id=record.id,
            kind=kind,
            name=changed[-1] if changed else "result",
            value_preview=(chart_id or result).strip()[:1000],
            schema={"type": kind},
            source_columns=_source_columns(record.code),
            lineage_quality="coarse" if _source_columns(record.code) else "unavailable",
            numeric_values=_numeric_candidates(result, namespace, changed),
        )
        self.artifacts.append(artifact)
        return [artifact]

    def add_claim(
        self,
        *,
        answer_event_id: str,
        text: str,
        kind: str = "explanation",
        value: Any = None,
        unit: str | None = None,
        status: str = "unverified",
        numeric_evidence: list[dict[str, Any]] | None = None,
        metric_ids: list[str] | None = None,
        semantic_status: str | None = None,
        metric_claims: list[dict[str, Any]] | None = None,
        fact_evidence: list[dict[str, Any]] | None = None,
    ) -> ClaimRecord:
        claim = ClaimRecord(
            id=_uid("claim"), session_id=self.session_id,
            answer_event_id=answer_event_id, text=text, kind=kind,
            value=value, unit=unit, status=status,
            numeric_evidence=numeric_evidence or [],
            metric_ids=metric_ids or [],
            semantic_status=semantic_status or _claim_semantic_status(numeric_evidence or []),
            metric_claims=metric_claims or [],
            fact_evidence=fact_evidence or [],
        )
        self.claims.append(claim)
        return claim

    def add_claim_evidence(self, claim_id: str, artifact_id: str, relation: str) -> None:
        self.claim_evidence.append((claim_id, artifact_id, relation))


def _source_columns(code: str) -> list[str]:
    return list(dict.fromkeys(re.findall(r"(?:data|df)\[['\"]([^'\"]+)['\"]\]", code)))


def _artifact_kind(result: str, namespace: dict[str, Any], changed: list[str]) -> str:
    if any(_is_table(namespace.get(name)) for name in changed):
        return "table"
    if any(_is_series(namespace.get(name)) for name in changed):
        return "series"
    if result.strip():
        return "scalar"
    return "text"


def _is_table(value: Any) -> bool:
    return value.__class__.__name__ == "DataFrame"


def _is_series(value: Any) -> bool:
    return value.__class__.__name__ == "Series"


def _numeric_candidates(result: str, namespace: dict[str, Any], changed: list[str]) -> list[float]:
    """Collect values emitted by code, including a percentage view of ratios."""
    values: list[float] = []
    for match in NUMBER_RE.finditer(result):
        raw = match.group().replace(",", "").rstrip("%")
        try:
            values.append(float(raw))
        except ValueError:
            pass
    for name in changed:
        value = namespace.get(name)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            numeric = float(value)
            values.append(numeric)
            if abs(numeric) <= 1:
                values.append(numeric * 100)
    return list(dict.fromkeys(values))


def _numeric_candidates_from_value(value: Any) -> list[float]:
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        numeric = float(value)
        values = [numeric]
        if abs(numeric) <= 1:
            values.append(numeric * 100)
        return list(dict.fromkeys(values))
    return []


_CHINESE_MONTHS = {
    "一月": 1, "二月": 2, "三月": 3, "四月": 4, "五月": 5, "六月": 6,
    "七月": 7, "八月": 8, "九月": 9, "十月": 10, "十一月": 11, "十二月": 12,
}
_ENGLISH_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def normalize_semantic_value(value: Any, value_type: str | None = None) -> Any:
    """Normalize common representations for comparison without changing source values."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return ("number", round(float(value), 10))

    text = unicodedata.normalize("NFKC", str(value)).strip()
    if value_type == "numeric":
        try:
            return ("number", round(float(text.replace(",", "").rstrip("%")), 10))
        except ValueError:
            pass

    if _effective_value_type(value, value_type) == "month":
        compact = re.sub(r"\s+", "", text)
        for month_name, month_number in _CHINESE_MONTHS.items():
            if compact == month_name:
                return ("month", None, month_number)
        if compact.casefold() in _ENGLISH_MONTHS:
            return ("month", None, _ENGLISH_MONTHS[compact.casefold()])
        match = re.fullmatch(r"(?:(\d{4})[-/年])?(\d{1,2})月?", compact)
        if match:
            year, month = match.groups()
            month_number = int(month)
            if 1 <= month_number <= 12:
                return ("month", int(year) if year else None, month_number)

    if _effective_value_type(value, value_type) == "date":
        compact = text.replace("/", "-")
        try:
            parsed = datetime.fromisoformat(compact)
            return ("date", parsed.date().isoformat())
        except ValueError:
            pass

    if _effective_value_type(value, value_type) == "numeric":
        return ("text", text.replace(",", "").casefold())
    return ("text", re.sub(r"\s+", "", text).casefold())


def _effective_value_type(value: Any, value_type: str | None) -> str | None:
    if value_type in {"month", "date", "numeric", "boolean"}:
        return value_type
    if isinstance(value, str):
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", value))
        if (
            compact in _CHINESE_MONTHS
            or compact.casefold() in _ENGLISH_MONTHS
            or (
                re.fullmatch(r"(?:(?:\d{4})[-/年])?\d{1,2}月?", compact)
                and re.search(r"月|年|[-/]", compact)
            )
        ):
            return "month"
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", compact):
            return "date"
    return value_type


def _semantic_values_match(left: Any, right: Any, value_type: str | None = None) -> bool:
    value_type = _effective_value_type(left, value_type) or _effective_value_type(right, value_type)
    normalized_left = normalize_semantic_value(left, value_type)
    normalized_right = normalize_semantic_value(right, value_type)
    if normalized_left == normalized_right:
        return True
    if (
        isinstance(normalized_left, tuple)
        and isinstance(normalized_right, tuple)
        and normalized_left[0] == normalized_right[0] == "month"
    ):
        left_year, left_month = normalized_left[1:]
        right_year, right_month = normalized_right[1:]
        return left_month == right_month and (
            left_year is None or right_year is None or left_year == right_year
        )
    return False


def _value_in_answer(answer: str, value: Any, value_type: str | None) -> tuple[str, int, int] | None:
    if value is None:
        return None
    value_type = _effective_value_type(value, value_type)
    if value_type == "numeric":
        try:
            expected = float(str(value).replace(",", "").rstrip("%"))
        except ValueError:
            return None
        for match in NUMBER_RE.finditer(answer):
            try:
                candidate = float(match.group().replace(",", "").rstrip("%"))
            except ValueError:
                continue
            if _number_matches(candidate, expected):
                return match.group(), match.start(), match.end()
        return None

    if value_type == "month":
        for match in _MONTH_MENTION_RE.finditer(answer):
            if _semantic_values_match(match.group(), value, "month"):
                return match.group(), match.start(), match.end()
        return None

    if value_type == "date":
        for match in _DATE_MENTION_RE.finditer(answer):
            if _semantic_values_match(match.group(), value, "date"):
                return match.group(), match.start(), match.end()
        return None

    if value_type == "boolean":
        positive = re.search(r"\b(?:true|yes)\b|是|异常|启用|通过|anomalous", answer, re.IGNORECASE)
        negative = re.search(r"\b(?:false|no)\b|否|正常|禁用|未通过", answer, re.IGNORECASE)
        if bool(value) and positive:
            match = positive
        elif not bool(value) and negative:
            match = negative
        else:
            return None
        return match.group(), match.start(), match.end()

    expected = normalize_semantic_value(value, value_type)
    expected_text = expected[1] if isinstance(expected, tuple) and expected[0] == "text" else str(value)
    folded_answer = unicodedata.normalize("NFKC", answer).casefold()
    compact_answer = re.sub(r"\s+", "", folded_answer)
    compact_expected = re.sub(r"\s+", "", str(expected_text)).casefold()
    if not compact_expected:
        return None
    position = compact_answer.find(compact_expected)
    if position < 0:
        return None
    # Evidence display retains the original spelling; offsets are only used to find its sentence.
    source_value = str(value)
    source_position = answer.casefold().find(source_value.casefold())
    if source_position < 0:
        source_position = position
    return source_value, source_position, source_position + len(source_value)


def annotate_answer_numbers(
    answer: str,
    artifacts: list[ArtifactRecord],
    validated_claims: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Classify each numeric literal in an answer independently.

    Markdown code is excluded.  A match means only that the value was emitted
    or held by a successful code execution; it does not assert semantic
    correctness of the surrounding sentence.
    """
    visible_parts: list[str] = []
    last = 0
    for match in _CODE_BLOCK_RE.finditer(answer):
        visible_parts.append(answer[last:match.start()])
        last = match.end()
    visible_parts.append(answer[last:])
    visible = "".join(visible_parts)

    ignored_spans = _non_claim_number_spans(visible)
    out: list[dict[str, Any]] = []
    for match in NUMBER_RE.finditer(visible):
        if any(start <= match.start() and match.end() <= end for start, end in ignored_spans):
            continue
        raw = match.group()
        try:
            number = float(raw.replace(",", "").rstrip("%"))
        except ValueError:
            continue
        matches = [
            artifact.id
            for artifact in artifacts
            if any(_number_matches(number, candidate) for candidate in artifact.numeric_values)
        ]
        if matches:
            matched_artifacts = [artifact for artifact in artifacts if artifact.id in matches]
            structured_matches = [
                artifact for artifact in matched_artifacts
                if artifact.metric_id or artifact.fact_id
            ]
            if not structured_matches and _should_hide_unstructured_number(
                visible,
                match,
                number,
                matched_artifacts,
            ):
                # 普通执行产物只能证明“这个数字曾经出现过”。没有单位或
                # 业务上下文的小整数通常是循环计数、索引或中间值，不能给
                # 用户制造一条看似可靠的数字证据。
                continue
        evidence: dict[str, Any] = {"text": raw, "status": "model_stated", "artifact_ids": matches}
        if matches:
            metric_artifacts = [
                artifact for artifact in artifacts
                if artifact.metric_id or artifact.fact_id
            ]
            matched_metrics = [artifact for artifact in metric_artifacts if artifact.id in matches]
            if metric_artifacts:
                sentence = _sentence_for_match(visible, match.start(), match.end())
                exact = [
                    artifact for artifact in matched_metrics
                    if _metric_is_semantically_exact(artifact, sentence)
                ]
                mismatched = [
                    artifact for artifact in matched_metrics
                    if _metric_is_semantically_mismatched(artifact, sentence, metric_artifacts)
                ]
                if exact:
                    evidence["status"] = "computed_exact"
                    evidence["artifact_ids"] = [artifact.id for artifact in exact]
                    _attach_metric_reference(evidence, exact)
                elif mismatched:
                    evidence["status"] = "semantic_mismatch"
                    _attach_metric_reference(evidence, mismatched)
                else:
                    evidence["status"] = "computed_coarse"
                    _attach_metric_reference(evidence, matched_metrics)
            else:
                evidence["status"] = "computed"
        for claim in validated_claims or []:
            if claim.get("status") != "computed_exact":
                continue
            if claim.get("artifact_id") not in evidence["artifact_ids"]:
                continue
            if _value_matches_numeric(raw, claim.get("value")):
                evidence["status"] = "computed_exact"
                if claim.get("fact_id"):
                    evidence["fact_id"] = claim["fact_id"]
                break
        out.append(evidence)
    return out


def _should_hide_unstructured_number(
    answer: str,
    match: re.Match[str],
    number: float,
    artifacts: list[ArtifactRecord],
) -> bool:
    """Hide low-signal small values from unstructured execution artifacts.

    This deliberately applies only to ordinary artifacts.  A structured fact
    with a label/dimension remains visible even when its value is a small
    integer (for example, “3 个门店”).
    """
    if any(artifact.unit or artifact.label for artifact in artifacts):
        return False
    if abs(number) > 100 or not number.is_integer():
        return False
    # 只看数字紧邻的上下文。若窗口扩得过大，会把后面另一项金额的“元”
    # 错误地借给当前这个中间值（例如“5、28；西区销售额为233014元”）。
    local_context = answer[max(0, match.start() - 6): match.end() + 7]
    if _BUSINESS_UNIT_RE.search(local_context):
        return False
    sentence = _sentence_for_match(answer, match.start(), match.end())
    return bool(_LOW_SIGNAL_CONTEXT_RE.search(sentence))


def _non_claim_number_spans(answer: str) -> list[tuple[int, int]]:
    """Return spans that are structural markers rather than numeric claims.

    A Markdown table cell is ignored only when its column has an explicit
    ordinal/ranking header.  We deliberately do not infer a rank column merely
    from consecutive values: identifiers, months, quantities, and other
    business numbers can also be consecutive.
    """
    spans = [(match.start(), match.end()) for match in _MONTH_MENTION_RE.finditer(answer)]
    for line in re.finditer(r"(?m)^\s*\d+[.)](?=\s)", answer):
        spans.append((line.start(), line.end()))
    spans.extend(_markdown_rank_cell_spans(answer))
    return spans


def _markdown_rank_cell_spans(answer: str) -> list[tuple[int, int]]:
    """Return numeric spans in explicitly labelled Markdown rank columns."""
    lines = list(re.finditer(r"(?m)^[^\r\n]*(?:\r?\n|$)", answer))
    spans: list[tuple[int, int]] = []
    index = 0
    while index + 1 < len(lines):
        header_match = lines[index]
        separator_match = lines[index + 1]
        header_text = header_match.group(0).rstrip("\r\n")
        separator_text = separator_match.group(0).rstrip("\r\n")
        header_cells = _markdown_table_cells(header_text, header_match.start())
        separator_cells = _markdown_table_cells(separator_text, separator_match.start())
        if not header_cells or len(header_cells) != len(separator_cells):
            index += 1
            continue
        if not all(
            _MARKDOWN_TABLE_SEPARATOR_CELL_RE.fullmatch(cell_text.strip())
            for _, _, cell_text in separator_cells
        ):
            index += 1
            continue
        rank_columns = {
            column
            for column, (_, _, cell_text) in enumerate(header_cells)
            if _RANK_COLUMN_HEADER_RE.fullmatch(
                re.sub(r"\s+", " ", cell_text.strip())
            )
        }
        if not rank_columns:
            index += 1
            continue

        row_index = index + 2
        while row_index < len(lines):
            row_match = lines[row_index]
            row_text = row_match.group(0).rstrip("\r\n")
            row_cells = _markdown_table_cells(row_text, row_match.start())
            if len(row_cells) != len(header_cells):
                break
            for column in rank_columns:
                cell_start, cell_end, _ = row_cells[column]
                for number_match in NUMBER_RE.finditer(
                    answer[cell_start:cell_end]
                ):
                    spans.append(
                        (cell_start + number_match.start(), cell_start + number_match.end())
                    )
            row_index += 1
        index = max(index + 1, row_index)
    return spans


def _markdown_table_cells(
    line: str,
    line_start: int,
) -> list[tuple[int, int, str]]:
    """Return content spans for one pipe-delimited Markdown table row."""
    if "|" not in line:
        return []
    left_trimmed = line.lstrip()
    leading_offset = len(line) - len(left_trimmed)
    content = left_trimmed
    content_start = line_start + leading_offset
    if content.startswith("|"):
        content = content[1:]
        content_start += 1
    if content.endswith("|"):
        content = content[:-1]
    cells: list[tuple[int, int, str]] = []
    cell_start = 0
    for match in re.finditer(r"(?<!\\)\|", content):
        raw_start = cell_start
        raw_end = match.start()
        raw = content[raw_start:raw_end]
        leading = len(raw) - len(raw.lstrip())
        trailing = len(raw.rstrip())
        cells.append(
            (
                content_start + raw_start + leading,
                content_start + raw_start + trailing,
                raw.strip(),
            )
        )
        cell_start = match.end()
    raw = content[cell_start:]
    leading = len(raw) - len(raw.lstrip())
    trailing = len(raw.rstrip())
    cells.append(
        (
            content_start + cell_start + leading,
            content_start + cell_start + trailing,
            raw.strip(),
        )
    )
    return cells


def annotate_answer_facts(
    answer: str,
    artifacts: list[ArtifactRecord],
    validated_claims: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Attach categorical/date/boolean and numeric fact references to answer values."""
    visible = _visible_answer(answer)
    claim_by_id = {
        item.get("fact_id") or item.get("metric_id"): item
        for item in (validated_claims or [])
        if item.get("fact_id") or item.get("metric_id")
    }
    out: list[dict[str, Any]] = []
    for artifact in artifacts:
        fact_id = artifact.fact_id or artifact.metric_id
        if not fact_id:
            continue
        explicit = claim_by_id.get(fact_id)
        if explicit:
            value = explicit.get("value", artifact.fact_value)
            status = explicit.get("status", "unverified")
            mention = _value_in_answer(visible, value, artifact.fact_type)
            if mention is None:
                continue
            if status == "computed_exact":
                _, start, end = mention
                sentence = _sentence_for_match(visible, start, end)
                required = artifact.required_dimensions or artifact.dimensions
                if all(
                    _dimension_value_mentioned(sentence, key, dimension_value)
                    for key, dimension_value in required.items()
                ):
                    out.append(_fact_evidence(artifact, value, status))
                else:
                    out.append(_fact_evidence(artifact, value, "computed_coarse"))
            elif status in {"semantic_mismatch", "unverified"}:
                out.append(_fact_evidence(artifact, value, status))
            continue

        value = artifact.fact_value
        if value is None:
            value = _parse_artifact_value(artifact.value_preview)
        mention = _value_in_answer(visible, value, artifact.fact_type)
        if mention is None:
            continue
        _, start, end = mention
        sentence = _sentence_for_match(visible, start, end)
        if _fact_semantics_match(artifact, sentence):
            status = "computed_exact"
        else:
            status = "computed_coarse"
        out.append(_fact_evidence(artifact, value, status))
    return out


def _visible_answer(answer: str) -> str:
    visible_parts: list[str] = []
    last = 0
    for match in _CODE_BLOCK_RE.finditer(answer):
        visible_parts.append(answer[last:match.start()])
        last = match.end()
    visible_parts.append(answer[last:])
    visible = "".join(visible_parts)
    return _METRIC_CLAIMS_RE.sub("", visible).strip()


def _parse_artifact_value(value_preview: str) -> Any:
    text = value_preview.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '"'}:
        return text[1:-1]
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return text


def _fact_semantics_match(artifact: ArtifactRecord, sentence: str) -> bool:
    label = artifact.label or ""
    compact_sentence = re.sub(r"\s+", "", unicodedata.normalize("NFKC", sentence)).casefold()
    if label and re.sub(r"\s+", "", unicodedata.normalize("NFKC", label)).casefold() in compact_sentence:
        return True
    if artifact.fact_type == "boolean":
        if bool(artifact.fact_value):
            return bool(re.search(r"\b(?:true|yes)\b|是|异常|启用|通过|anomalous", sentence, re.IGNORECASE))
        return bool(re.search(r"\b(?:false|no)\b|否|正常|禁用|未通过", sentence, re.IGNORECASE))
    dimensions = artifact.required_dimensions or artifact.dimensions
    if not dimensions:
        # A bare numeric/text value proves computation, but not which business
        # meaning the sentence assigns to it. Date/boolean mentions have a
        # controlled value grammar and can be exact without extra dimensions.
        return artifact.fact_type in {"date", "boolean"}
    return all(
        _dimension_value_mentioned(sentence, key, value)
        for key, value in dimensions.items()
    )


def _dimension_value_mentioned(sentence: str, key: str, value: Any) -> bool:
    if "月" in str(key) or "month" in str(key).casefold():
        return _value_in_answer(sentence, value, "month") is not None
    if "date" in str(key).casefold() or "日期" in str(key):
        return _value_in_answer(sentence, value, "date") is not None
    compact_sentence = re.sub(r"\s+", "", unicodedata.normalize("NFKC", sentence)).casefold()
    compact_value = re.sub(
        r"\s+", "", unicodedata.normalize("NFKC", str(value))
    ).casefold()
    return bool(compact_value) and compact_value in compact_sentence


def _fact_evidence(artifact: ArtifactRecord, value: Any, status: str) -> dict[str, Any]:
    result = {
        "text": str(value),
        "status": status,
        "artifact_ids": [artifact.id],
        "fact_id": artifact.fact_id or artifact.metric_id,
        "fact_type": artifact.fact_type or "numeric",
    }
    if artifact.unit:
        result["unit"] = artifact.unit
    if artifact.label:
        result["label"] = artifact.label
    return result


def _value_matches_numeric(raw: str, value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        parsed = float(raw.replace(",", "").rstrip("%"))
    except ValueError:
        return False
    return _number_matches(parsed, float(value))


def _claim_semantic_status(numeric_evidence: list[dict[str, Any]]) -> str:
    return _merge_semantic_status({item.get("status") for item in numeric_evidence})


def _merge_semantic_status(statuses: set[str | None]) -> str:
    if "semantic_mismatch" in statuses:
        return "semantic_mismatch"
    if "model_stated" in statuses or "unverified" in statuses:
        return "model_stated"
    has_exact = "computed_exact" in statuses
    has_coarse = "computed_coarse" in statuses or "computed" in statuses
    if has_exact and has_coarse:
        return "computed_partial"
    if "computed_coarse" in statuses:
        return "computed_coarse"
    if has_exact:
        return "computed_exact"
    if "computed" in statuses:
        return "computed"
    return "unverified"


def parse_metric_claims(answer: str) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Read an optional machine-readable claim block without exposing it to users."""
    import json

    match = _METRIC_CLAIMS_RE.search(answer)
    block = _METRIC_CLAIMS_BLOCK_RE.search(answer)
    unterminated = _METRIC_CLAIMS_UNTERMINATED_BLOCK_RE.search(answer)
    if unterminated:
        visible = _METRIC_CLAIMS_BLOCK_RE.sub("", answer[:unterminated.start()]).strip()
        return visible, [], ["metric_claims 注释块未闭合"]
    if not match:
        if not block:
            text_header = _METRIC_CLAIMS_TEXT_HEADER_RE.search(answer)
            if not text_header:
                return answer, [], []
            visible = answer[:text_header.start()].rstrip()
            payload = answer[text_header.end():]
            claims: list[dict[str, Any]] = []
            errors: list[str] = []
            for line in payload.splitlines():
                if not line.strip():
                    continue
                plain_claim = _PLAIN_METRIC_CLAIM_RE.fullmatch(line)
                if not plain_claim:
                    errors.append("metric_claims 纯文本块中存在无效记录")
                    continue
                raw_value = plain_claim.group("value").strip()
                if (
                    len(raw_value) >= 2
                    and raw_value[0] == raw_value[-1]
                    and raw_value[0] in {"'", '"'}
                ):
                    value: Any = raw_value[1:-1]
                elif re.fullmatch(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?", raw_value):
                    value = float(raw_value) if any(char in raw_value for char in ".eE") else int(raw_value)
                else:
                    value = raw_value
                claims.append(
                    {"fact_id": plain_claim.group("fact_id").strip(), "value": value}
                )
            if not claims and not errors:
                errors.append("metric_claims 纯文本块中没有可解析的事实")
            return visible, claims, errors
        raw = answer[block.start():block.end()]
        payload = re.sub(
            r"^<!--\s*metric_claims\s*:??\s*|\s*-->\s*$",
            "",
            raw,
            flags=re.IGNORECASE,
        ).strip()
        objects = re.findall(r"\{(?:[^{}]|\{[^{}]*\})*\}", payload)
        claims: list[dict[str, Any]] = []
        errors: list[str] = []
        for item in objects:
            try:
                parsed = json.loads(item)
            except json.JSONDecodeError:
                errors.append("metric_claims 中存在无效 JSON 对象")
                continue
            if isinstance(parsed, dict):
                claims.append(parsed)
        if not claims:
            errors.append("metric_claims 必须是 JSON 对象数组或连续 JSON 对象")
        return _METRIC_CLAIMS_BLOCK_RE.sub("", answer).strip(), claims, errors
    errors: list[str] = []
    try:
        claims = json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        return _METRIC_CLAIMS_RE.sub("", answer).strip(), [], [f"metric_claims JSON 无效: {exc.msg}"]
    if not isinstance(claims, list) or any(not isinstance(item, dict) for item in claims):
        errors.append("metric_claims 必须是对象数组")
        claims = []
    return _METRIC_CLAIMS_RE.sub("", answer).strip(), claims, errors


def validate_metric_claims(
    claims: list[dict[str, Any]],
    artifacts: list[ArtifactRecord],
    *,
    answer: str | None = None,
) -> list[dict[str, Any]]:
    """Validate explicit metric references against this run's successful artifacts."""
    by_id = {
        artifact.fact_id or artifact.metric_id: artifact
        for artifact in artifacts
        if artifact.fact_id or artifact.metric_id
    }
    results: list[dict[str, Any]] = []
    for claim in claims:
        fact_id = claim.get("fact_id") or claim.get("metric_id")
        artifact = by_id.get(fact_id)
        result: dict[str, Any] = {
            "fact_id": fact_id,
            "metric_id": fact_id,
            "value": claim.get("value"),
            "status": "model_stated",
        }
        if artifact is None:
            result["status"] = "unverified"
            result["reason"] = "fact_id 不属于当前分析会话"
            results.append(result)
            continue
        result["artifact_id"] = artifact.id
        value_matches = _claim_value_matches(claim.get("value"), artifact)
        unit_matches = (
            claim.get("unit") == artifact.unit
            if artifact.unit is not None
            else claim.get("unit") is None
        )
        dimensions = claim.get("dimensions") or {}
        required_dimensions = artifact.required_dimensions or artifact.dimensions
        provided_required_dimensions = all(
            key in dimensions
            and _semantic_dimension_matches(key, value, dimensions[key])
            for key, value in required_dimensions.items()
        )
        dimensions_match = all(
            key in artifact.dimensions
            and _semantic_dimension_matches(key, artifact.dimensions[key], value)
            for key, value in dimensions.items()
        )
        answer_semantics_match = True
        if answer is not None and value_matches:
            visible = _visible_answer(answer)
            mention = _value_in_answer(visible, claim.get("value"), artifact.fact_type)
            answer_semantics_match = mention is not None
            if mention is not None:
                _, start, end = mention
                sentence = _sentence_for_match(visible, start, end)
                answer_semantics_match = all(
                    _dimension_value_mentioned(sentence, key, value)
                    for key, value in required_dimensions.items()
                )

        if (
            value_matches
            and unit_matches
            and provided_required_dimensions
            and dimensions_match
            and answer_semantics_match
        ):
            result["status"] = "computed_exact"
        elif value_matches and unit_matches and not provided_required_dimensions:
            result["status"] = "semantic_mismatch"
            result["reason"] = "声明缺少事实的必要维度"
        elif value_matches and unit_matches and not answer_semantics_match:
            result["status"] = "semantic_mismatch"
            result["reason"] = "事实值与必要维度未在可见答案的同一句中出现"
        elif value_matches and unit_matches:
            result["status"] = "semantic_mismatch"
            result["reason"] = "维度与已发布事实不一致"
        elif value_matches:
            result["status"] = "semantic_mismatch"
            result["reason"] = "单位与已发布指标不一致"
        else:
            result["status"] = "semantic_mismatch"
            result["reason"] = "结论值与已发布指标值不一致"
        results.append(result)
    return results


def _claim_value_matches(value: Any, artifact: ArtifactRecord) -> bool:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return any(_number_matches(float(value), candidate) for candidate in artifact.numeric_values)
    candidates = list(artifact.value_candidates)
    if artifact.fact_value is not None:
        candidates.append(artifact.fact_value)
    if artifact.label:
        candidates.append(artifact.label)
    return any(
        _semantic_values_match(value, candidate, artifact.fact_type)
        for candidate in candidates
    )


def _semantic_dimension_matches(key: str, expected: Any, actual: Any) -> bool:
    if expected is None:
        return False
    if "月" in str(key) or "month" in str(key).casefold():
        return _semantic_values_match(expected, actual, "month")
    if "date" in str(key).casefold() or "日期" in str(key):
        return _semantic_values_match(expected, actual, "date")
    return _semantic_values_match(expected, actual)


def _sentence_for_match(text: str, start: int, end: int) -> str:
    separators = "。！？!?；;\n"
    left = max((text.rfind(separator, 0, start) for separator in separators), default=-1)
    right_candidates = [text.find(separator, end) for separator in separators]
    right_candidates = [position for position in right_candidates if position >= 0]
    right = min(right_candidates, default=len(text))
    return text[left + 1:right]


def _metric_is_semantically_exact(artifact: ArtifactRecord, sentence: str) -> bool:
    label = artifact.label or artifact.name
    compact_sentence = re.sub(r"\s+", "", unicodedata.normalize("NFKC", sentence)).casefold()
    if label and re.sub(
        r"\s+", "", unicodedata.normalize("NFKC", label)
    ).casefold() in compact_sentence:
        return True
    dimensions = artifact.required_dimensions or artifact.dimensions or {}
    return bool(dimensions) and all(
        _dimension_value_mentioned(sentence, key, value)
        for key, value in dimensions.items()
    )


def _metric_is_semantically_mismatched(
    artifact: ArtifactRecord,
    sentence: str,
    all_metrics: list[ArtifactRecord],
) -> bool:
    """Detect a conflicting dimension when another published metric names it."""
    # 月份是最常见的业务维度。即使模型没有逐字复述指标 label，
    # 也不能把“十月销售额”里的数字绑定到“九月销售额”产物。
    for key, value in (artifact.dimensions or {}).items():
        if "月" in str(key) or str(value).endswith("月"):
            mentioned_months = set(re.findall(r"(?:一|二|三|四|五|六|七|八|九|十|十一|十二)月", sentence))
            if mentioned_months and str(value) not in mentioned_months:
                return True

    for other in all_metrics:
        if other.id == artifact.id:
            continue
        shared_dimensions = set(artifact.dimensions) & set(other.dimensions)
        has_conflicting_dimension = any(
            artifact.dimensions[key] != other.dimensions[key]
            and str(other.dimensions[key]) in sentence
            for key in shared_dimensions
        )
        other_label = other.label or other.name
        if has_conflicting_dimension and other_label in sentence:
            return True
    return False


def _attach_metric_reference(evidence: dict[str, Any], artifacts: list[ArtifactRecord]) -> None:
    metric_ids = [
        artifact.metric_id or artifact.fact_id
        for artifact in artifacts
        if artifact.metric_id or artifact.fact_id
    ]
    if len(metric_ids) == 1:
        evidence["metric_id"] = metric_ids[0]
    elif metric_ids:
        evidence["metric_ids"] = metric_ids


def _number_matches(answer: float, candidate: float) -> bool:
    return abs(answer - candidate) <= max(abs(candidate), 1.0) * 0.005
