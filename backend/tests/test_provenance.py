"""结构化溯源层契约测试。

溯源应记录执行事实和产物，而不是从最终答案里的数字反向猜来源。
"""
import pandas as pd

from backend.provenance import (
    ProvenanceRecorder,
    annotate_answer_numbers,
    parse_metric_claims,
    validate_metric_claims,
)
from backend.agent import RunContext, run_analysis
from backend.events import AnswerEvent
from backend.llm import FakeLLM, Reply, ToolCall
from backend.sandbox import Sandbox
from backend.tools import RunPythonTool, ToolContext


def test_run_python_records_execution_and_artifact_without_touching_answer_path(tmp_path):
    df = pd.DataFrame({"金额": [10, 20]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(
        df=df,
        sandbox=Sandbox(df, tmp_path),
        provenance=recorder,
    )

    observation = RunPythonTool().run({"code": "total = data['金额'].sum()\ntotal"}, ctx)

    assert observation.ok is True
    assert observation.execution_id
    assert observation.artifact_ids
    assert len(recorder.executions) == 1
    execution = recorder.executions[0]
    assert execution.tool_name == "run_python"
    assert execution.code == "total = data['金额'].sum()\ntotal"
    assert execution.status == "succeeded"
    artifact = recorder.artifacts[0]
    assert artifact.execution_id == execution.id
    assert artifact.kind == "scalar"
    assert artifact.lineage_quality == "coarse"
    assert "30" in artifact.value_preview


def test_failed_execution_is_recorded_without_creating_fake_artifact(tmp_path):
    df = pd.DataFrame({"金额": [10]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)

    observation = RunPythonTool().run({"code": "1 / 0"}, ctx)

    assert observation.ok is False
    assert recorder.executions[0].status == "failed"
    assert recorder.artifacts == []


def test_without_recorder_tool_contract_stays_unchanged(tmp_path):
    df = pd.DataFrame({"金额": [10]})
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path))

    observation = RunPythonTool().run({"code": "data['金额'].sum()"}, ctx)

    assert observation.ok is True
    assert observation.execution_id is None
    assert observation.artifact_ids == []


def test_answer_event_references_artifacts_instead_of_scanning_answer_text(tmp_path):
    df = pd.DataFrame({"金额": [10, 20]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = RunContext(
        session_id="s1",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder),
        provenance=recorder,
    )
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(id="c1", name="run_python", args={"code": "total = data['金额'].sum()\ntotal"})]),
        Reply(content="总额是 30 元。", tool_calls=[]),
    ])

    answer = [event for event in run_analysis("总额", llm, ctx) if isinstance(event, AnswerEvent)][0]

    assert answer.unverified == []
    assert answer.evidence_artifact_ids == [recorder.artifacts[0].id]
    assert answer.claims[0]["evidence"] == answer.evidence_artifact_ids
    assert answer.claims[0]["status"] == "derived"


def test_numbers_are_classified_individually_as_computed_or_model_stated(tmp_path):
    df = pd.DataFrame({"金额": [10, 20]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "total = data['金额'].sum()\nratio = 0.101058\nprint(total)"}, ctx)

    evidence = annotate_answer_numbers(
        "总额 30 元，占比 10.11%，模型另外写了 8.3%。", recorder.artifacts
    )

    assert [item["text"] for item in evidence] == ["30", "10.11%", "8.3%"]
    assert evidence[0]["status"] == "computed"
    assert evidence[0]["artifact_ids"]
    assert evidence[1]["status"] == "computed"
    assert evidence[1]["artifact_ids"]
    assert evidence[2]["status"] == "model_stated"
    assert evidence[2]["artifact_ids"] == []


def test_number_extraction_ignores_markdown_code_blocks(tmp_path):
    df = pd.DataFrame({"金额": [10]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "print(10)"}, ctx)

    evidence = annotate_answer_numbers("结果是 10。\n```python\nlimit = 999\n```", recorder.artifacts)

    assert [item["text"] for item in evidence] == ["10"]


def test_publish_metric_creates_semantic_artifact(tmp_path):
    df = pd.DataFrame({"月份": ["九月"], "金额": [2374.5]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)

    observation = RunPythonTool().run(
        {
            "code": (
                "sales_september = data['金额'].sum()\n"
                "publish_metric(\n"
                "    metric_id='sales_september',\n"
                "    label='九月销售额',\n"
                "    value=sales_september,\n"
                "    unit='元',\n"
                "    dimensions={'月份': '九月'},\n"
                "    formula=\"sum(金额) where 月份='九月'\",\n"
                "    source_columns=['月份', '金额'],\n"
                ")"
            )
        },
        ctx,
    )

    assert observation.ok is True
    metric = next(a for a in recorder.artifacts if a.metric_id == "sales_september")
    assert metric.label == "九月销售额"
    assert metric.unit == "元"
    assert metric.dimensions == {"月份": "九月"}
    assert metric.formula == "sum(金额) where 月份='九月'"
    assert metric.source_columns == ["月份", "金额"]
    assert 2374.5 in metric.numeric_values


def test_metric_number_evidence_distinguishes_exact_and_coarse_semantics(tmp_path):
    df = pd.DataFrame({"月份": ["九月"], "金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_metric(metric_id='sales_september', label='九月销售额', "
                "value=100, unit='元', dimensions={'月份': '九月'}, "
                "source_columns=['月份', '金额'])"
            )
        },
        ctx,
    )

    evidence = annotate_answer_numbers("九月销售额为100元；该指标也为100元。", recorder.artifacts)

    assert evidence[0]["status"] == "computed_exact"
    assert evidence[0]["metric_id"] == "sales_september"
    assert evidence[1]["status"] == "computed_coarse"
    assert evidence[1]["metric_id"] == "sales_september"


def test_equal_value_with_conflicting_month_is_semantic_mismatch(tmp_path):
    df = pd.DataFrame({"月份": ["九月", "十月"], "金额": [100, 80]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_metric(metric_id='sales_september', label='九月销售额', "
                "value=100, unit='元', dimensions={'月份': '九月'}, "
                "source_columns=['月份', '金额'])\n"
                "publish_metric(metric_id='sales_october', label='十月销售额', "
                "value=80, unit='元', dimensions={'月份': '十月'}, "
                "source_columns=['月份', '金额'])"
            )
        },
        ctx,
    )

    evidence = annotate_answer_numbers("十月销售额为100元。", recorder.artifacts)

    assert evidence[0]["status"] == "semantic_mismatch"
    assert evidence[0]["metric_id"] == "sales_september"


def test_best_month_sentence_cannot_reuse_equal_value_from_other_month(tmp_path):
    df = pd.DataFrame({"月份": ["九月", "十月"], "金额": [100, 80]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_metric(metric_id='best_sales_month', label='销售额最高月份', "
                "value='九月', dimensions={'排序依据': '销售额', '排名': 1}, "
                "formula='按月份汇总金额后取最大值', source_columns=['月份', '金额'])\n"
                "publish_metric(metric_id='best_sales_amount', label='销售额最高月份的销售额', "
                "value=100, unit='元', dimensions={'月份': '九月', '指标': '销售额', '排名': 1}, "
                "formula='max(月份销售额汇总)', source_columns=['月份', '金额'])"
            )
        },
        ctx,
    )

    evidence = annotate_answer_numbers("十月卖得最好，销售额为100元。", recorder.artifacts)

    assert evidence[0]["status"] == "semantic_mismatch"
    assert evidence[0]["metric_id"] == "best_sales_amount"


def test_claim_exposes_metric_reference_and_semantic_status(tmp_path):
    df = pd.DataFrame({"月份": ["九月", "十月"], "金额": [100, 80]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = RunContext(
        session_id="s1",
        tool_ctx=ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder),
        provenance=recorder,
    )
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={"code": (
                "publish_metric(metric_id='best_sales_amount', label='销售额最高月份的销售额', "
                "value=100, unit='元', dimensions={'月份': '九月', '指标': '销售额', '排名': 1}, "
                "source_columns=['月份', '金额'])\n"
                "publish_metric(metric_id='best_sales_month', label='销售额最高月份', "
                "value='九月', dimensions={'排序依据': '销售额', '排名': 1}, "
                "source_columns=['月份', '金额'])"
            )},
        )]),
        Reply(content="十月卖得最好，销售额为100元。", tool_calls=[]),
    ])

    answer = [event for event in run_analysis("哪一个月卖得最好", llm, ctx) if isinstance(event, AnswerEvent)][0]

    assert answer.claims[0]["metric_ids"] == ["best_sales_amount"]
    assert answer.claims[0]["semantic_status"] == "semantic_mismatch"
    assert recorder.claims[0].metric_ids == ["best_sales_amount"]


def test_explicit_metric_claims_are_parsed_and_validated(tmp_path):
    df = pd.DataFrame({"月份": ["九月"], "金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_metric(metric_id='best_sales_amount', label='销售额最高月份的销售额', "
                "value=100, unit='元', dimensions={'月份': '九月', '指标': '销售额'}, "
                "formula='max(月份销售额汇总)', source_columns=['月份', '金额'])"
            )
        },
        ctx,
    )

    answer, refs, errors = parse_metric_claims(
        "九月卖得最好，销售额为100元。\n"
        '<!-- metric_claims: [{"metric_id":"best_sales_amount","value":100,"unit":"元",'
        '"dimensions":{"月份":"九月","指标":"销售额"}}] -->'
    )
    validation = validate_metric_claims(refs, recorder.artifacts)

    assert answer == "九月卖得最好，销售额为100元。"
    assert errors == []
    assert validation[0]["status"] == "computed_exact"
    assert validation[0]["artifact_id"] == recorder.artifacts[0].id


def test_explicit_metric_claim_with_wrong_dimension_is_rejected(tmp_path):
    df = pd.DataFrame({"月份": ["九月"], "金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_metric(metric_id='sales_september', label='九月销售额', value=100, unit='元', "
                "dimensions={'月份': '九月'}, source_columns=['月份', '金额'])"
            )
        },
        ctx,
    )

    _, refs, _ = parse_metric_claims(
        '十月销售额为100元。<!-- metric_claims: [{"metric_id":"sales_september",'
        '"value":100,"unit":"元","dimensions":{"月份":"十月"}}] -->'
    )

    assert validate_metric_claims(refs, recorder.artifacts)[0]["status"] == "semantic_mismatch"
