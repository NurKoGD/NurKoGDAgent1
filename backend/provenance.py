"""Structured provenance records.

This module records execution facts and derived artifacts.  It deliberately does
not inspect or rewrite a final Markdown answer; an answer can only reference
evidence that was emitted while code was running.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

# ``\w`` 是 Unicode 感知的，会把中文也当成“单词字符”，导致
# “销售额100元”里的数字被错误跳过。这里的边界只排除 ASCII 标识符，
# 让中文自然语言中的数字可以被识别，同时避免从变量名/小数中间截取。
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])-?\d[\d,]*(?:\.\d+)?%?")
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```|`[^`]*`")
_METRIC_CLAIMS_RE = re.compile(r"<!--\s*metric_claims\s*:\s*(\[[\s\S]*?\])\s*-->")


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
            if name not in {"pd", "np", "data", "df", "save_chart", "publish_metric"}
        ]
        publications = metric_publications or []
        artifacts = [
            ArtifactRecord(
                id=_uid("artifact"),
                execution_id=record.id,
                kind="metric",
                name=publication["metric_id"],
                value_preview=repr(publication["value"])[:1000],
                schema={"type": "metric"},
                unit=publication.get("unit"),
                source_columns=list(publication.get("source_columns") or []),
                lineage_quality="exact" if publication.get("source_columns") else "coarse",
                numeric_values=_numeric_candidates_from_value(publication["value"]),
                metric_id=publication["metric_id"],
                label=publication["label"],
                dimensions=dict(publication.get("dimensions") or {}),
                formula=publication.get("formula"),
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
    ) -> ClaimRecord:
        claim = ClaimRecord(
            id=_uid("claim"), session_id=self.session_id,
            answer_event_id=answer_event_id, text=text, kind=kind,
            value=value, unit=unit, status=status,
            numeric_evidence=numeric_evidence or [],
            metric_ids=metric_ids or [],
            semantic_status=semantic_status or _claim_semantic_status(numeric_evidence or []),
            metric_claims=metric_claims or [],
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


def annotate_answer_numbers(answer: str, artifacts: list[ArtifactRecord]) -> list[dict[str, Any]]:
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

    out: list[dict[str, Any]] = []
    for match in NUMBER_RE.finditer(visible):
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
        evidence: dict[str, Any] = {"text": raw, "status": "model_stated", "artifact_ids": matches}
        if matches:
            matched_artifacts = [artifact for artifact in artifacts if artifact.id in matches]
            metric_artifacts = [artifact for artifact in artifacts if artifact.metric_id]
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
        out.append(evidence)
    return out


def _claim_semantic_status(numeric_evidence: list[dict[str, Any]]) -> str:
    return _merge_semantic_status({item.get("status") for item in numeric_evidence})


def _merge_semantic_status(statuses: set[str | None]) -> str:
    if "semantic_mismatch" in statuses:
        return "semantic_mismatch"
    if "model_stated" in statuses or "unverified" in statuses:
        return "model_stated"
    if "computed_coarse" in statuses:
        return "computed_coarse"
    if "computed_exact" in statuses:
        return "computed_exact"
    if "computed" in statuses:
        return "computed"
    return "unverified"


def parse_metric_claims(answer: str) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Read an optional machine-readable claim block without exposing it to users."""
    import json

    match = _METRIC_CLAIMS_RE.search(answer)
    if not match:
        return answer, [], []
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
) -> list[dict[str, Any]]:
    """Validate explicit metric references against this run's successful artifacts."""
    by_id = {artifact.metric_id: artifact for artifact in artifacts if artifact.metric_id}
    results: list[dict[str, Any]] = []
    for claim in claims:
        metric_id = claim.get("metric_id")
        artifact = by_id.get(metric_id)
        result: dict[str, Any] = {"metric_id": metric_id, "status": "model_stated"}
        if artifact is None:
            result["status"] = "unverified"
            result["reason"] = "metric_id 不属于当前分析会话"
            results.append(result)
            continue
        result["artifact_id"] = artifact.id
        value_matches = _claim_value_matches(claim.get("value"), artifact)
        unit_matches = claim.get("unit") is None or claim.get("unit") == artifact.unit
        dimensions = claim.get("dimensions") or {}
        dimensions_match = all(artifact.dimensions.get(key) == value for key, value in dimensions.items())
        if value_matches and unit_matches and dimensions_match:
            result["status"] = "computed_exact"
        elif value_matches and unit_matches:
            result["status"] = "semantic_mismatch"
            result["reason"] = "维度与已发布指标不一致"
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
    return str(value) == artifact.value_preview or str(value) == artifact.label


def _sentence_for_match(text: str, start: int, end: int) -> str:
    separators = "。！？!?；;\n"
    left = max((text.rfind(separator, 0, start) for separator in separators), default=-1)
    right_candidates = [text.find(separator, end) for separator in separators]
    right_candidates = [position for position in right_candidates if position >= 0]
    right = min(right_candidates, default=len(text))
    return text[left + 1:right]


def _metric_is_semantically_exact(artifact: ArtifactRecord, sentence: str) -> bool:
    label = artifact.label or artifact.name
    if label and label in sentence:
        return True
    dimensions = artifact.dimensions or {}
    return bool(dimensions) and all(str(value) in sentence for value in dimensions.values())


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
    metric_ids = [artifact.metric_id for artifact in artifacts if artifact.metric_id]
    if len(metric_ids) == 1:
        evidence["metric_id"] = metric_ids[0]
    elif metric_ids:
        evidence["metric_ids"] = metric_ids


def _number_matches(answer: float, candidate: float) -> bool:
    return abs(answer - candidate) <= max(abs(candidate), 1.0) * 0.005
