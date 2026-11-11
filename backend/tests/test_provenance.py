"""结构化溯源层契约测试。

溯源应记录执行事实和产物，而不是从最终答案里的数字反向猜来源。
"""
import pandas as pd

import backend.provenance as provenance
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


def test_failed_chart_retry_does_not_remove_prior_semantic_fact(tmp_path):
    """图表重试失败时，之前成功发布的核心事实仍可精确溯源。"""
    df = pd.DataFrame({"月份": ["九月"], "金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)

    published = RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='best_month', fact_type='category', "
                "subject='月份', predicate='销售额最高', value='九月', "
                "label='销售额最高月份', required_dimensions={'指标':'销售额'}, "
                "source_columns=['月份','金额'])"
            )
        },
        ctx,
    )
    failed_chart = RunPythonTool().run(
        {
            "code": (
                "publish_chart(chart_type='bar', title='金额', "
                "categories=['九月'], series=[100])"
            )
        },
        ctx,
    )

    assert published.ok is True
    assert failed_chart.ok is False
    assert recorder.executions[-1].status == "failed"
    assert len(recorder.artifacts) == 1

    evidence = provenance.annotate_answer_facts(
        "按销售额统计，九月销售额最高。",
        recorder.artifacts,
    )
    assert evidence[0]["fact_id"] == "best_month"
    assert evidence[0]["status"] == "computed_exact"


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


def test_unstructured_artifact_hides_small_intermediate_numbers_but_keeps_business_values(tmp_path):
    df = pd.DataFrame({"门店": ["西区", "东区"], "金额": [233014, 231987]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "print('5 28 233014 231987 33.54%')"
            )
        },
        ctx,
    )

    evidence = annotate_answer_numbers(
        "中间值为5、28；西区销售额为233014元，东区销售额为231987元，占比33.54%。",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["233014", "231987", "33.54%"]
    assert all(item["status"] in {"computed", "computed_coarse"} for item in evidence)
    assert all(item["status"] != "computed_exact" for item in evidence)


def test_unstructured_artifact_does_not_become_exact_when_number_matches(tmp_path):
    df = pd.DataFrame({"金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "print(100)"}, ctx)

    evidence = annotate_answer_numbers("成本为100元。", recorder.artifacts)

    assert evidence[0]["artifact_ids"]
    assert evidence[0]["status"] in {"computed", "computed_coarse"}
    assert evidence[0]["status"] != "computed_exact"


def test_unstructured_artifact_hides_uncontextualized_small_numbers(tmp_path):
    df = pd.DataFrame({"金额": [5, 28, 30000]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "print('5 28 30000')"}, ctx)

    evidence = annotate_answer_numbers(
        "中间索引5、28是临时值，业务结果为30000元。",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["30000"]


def test_structured_fact_still_gets_exact_numeric_evidence(tmp_path):
    df = pd.DataFrame({"门店": ["西区"], "金额": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    observation = RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='sale_west', fact_type='numeric', "
                "subject='销售额', predicate='门店销售额', value=100, unit='元', "
                "label='西区销售额', "
                "required_dimensions={'门店':'西区','指标':'销售额'}, "
                "source_columns=['门店','金额'])"
            )
        },
        ctx,
    )
    assert observation.ok, observation.result

    evidence = annotate_answer_numbers(
        "西区销售额为100元。",
        recorder.artifacts,
    )

    assert evidence[0]["status"] == "computed_exact"
    assert evidence[0]["metric_id"] == "sale_west"


def test_number_extraction_ignores_markdown_code_blocks(tmp_path):
    df = pd.DataFrame({"金额": [10]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "print(10)"}, ctx)

    evidence = annotate_answer_numbers("结果是 10。\n```python\nlimit = 999\n```", recorder.artifacts)

    assert [item["text"] for item in evidence] == ["10"]


def test_number_evidence_does_not_split_date_components_into_numeric_claims(tmp_path):
    df = pd.DataFrame({"month": ["2026-06"], "revenue": [59731.5]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {"code": "print('2026-06 59731.5 694684')"},
        ctx,
    )

    evidence = annotate_answer_numbers(
        "2026-06 的销售额为 59,731.5 元，总额为 694,684 元。",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["59,731.5", "694,684"]


def test_number_evidence_does_not_show_markdown_list_ordinals(tmp_path):
    df = pd.DataFrame({"value": [1, 2]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run({"code": "print('1 2026-06 59731.5')"}, ctx)

    evidence = annotate_answer_numbers(
        "1. 2026-06：销售额 59,731.5 元。\n2. 2026-05：销售额 58,775.5 元。",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["59,731.5", "58,775.5"]


def test_number_evidence_ignores_explicit_markdown_table_rank_column(tmp_path):
    df = pd.DataFrame({"value": [1, 2, 59731.5, 58775.5]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {"code": "print('1 2 59731.5 58775.5')"},
        ctx,
    )

    evidence = annotate_answer_numbers(
        "| 排名 | 月份 | 销售额 |\n"
        "| --- | --- | ---: |\n"
        "| 1 | 2026-06 | 59731.5 |\n"
        "| 2 | 2026-05 | 58775.5 |",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["59731.5", "58775.5"]


def test_number_evidence_keeps_business_numbers_in_markdown_table(tmp_path):
    df = pd.DataFrame({"value": [1, 2, 100, 200]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {"code": "print('1 2 100 200')"},
        ctx,
    )

    evidence = annotate_answer_numbers(
        "| 门店编号 | 销售额 |\n"
        "| ---: | ---: |\n"
        "| 1 | 100 |\n"
        "| 2 | 200 |",
        recorder.artifacts,
    )

    assert [item["text"] for item in evidence] == ["1", "100", "2", "200"]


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


def test_required_dimensions_can_match_without_repeating_context_dimensions(tmp_path):
    df = pd.DataFrame({"month": ["2024-09"], "revenue": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    observation = RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='best_revenue_month', fact_type='category', "
                "subject='month', predicate='highest revenue', value='2024-09', "
                "required_dimensions={'measure': 'revenue'}, "
                "context_dimensions={'rank': 1}, "
                "source_columns=['month', 'revenue'])\n"
                "publish_fact(fact_id='best_revenue_value', fact_type='numeric', "
                "subject='revenue', predicate='value for highest month', value=100, "
                "unit='USD', required_dimensions={'month': '2024-09', 'measure': 'revenue'}, "
                "context_dimensions={'rank': 1}, source_columns=['month', 'revenue'])"
            )
        },
        ctx,
    )

    assert observation.ok is True, observation.result
    month_evidence = provenance.annotate_answer_facts(
        "2024年9月 had the highest revenue.",
        recorder.artifacts,
    )
    number_evidence = annotate_answer_numbers("Revenue was $100 for 9月.", recorder.artifacts)

    assert month_evidence[0]["status"] == "computed_exact"
    assert month_evidence[0]["fact_id"] == "best_revenue_month"
    assert number_evidence[0]["status"] == "computed_exact"
    assert number_evidence[0]["metric_id"] == "best_revenue_value"


def test_non_numeric_department_fact_is_semantically_confirmed(tmp_path):
    df = pd.DataFrame(
        {"department": ["研发部", "研发部", "销售部"], "employee_id": [1, 2, 3]}
    )
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    observation = RunPythonTool().run(
        {
            "code": (
                "counts = data.groupby('department')['employee_id'].count()\n"
                "best_department = counts.idxmax()\n"
                "publish_fact(fact_id='largest_department', fact_type='category', "
                "subject='department', predicate='has the most employees', "
                "value=best_department, label='部门员工数最多', "
                "required_dimensions={'统计对象': '员工'}, "
                "context_dimensions={'rank': 1}, "
                "source_columns=['department', 'employee_id'])"
            )
        },
        ctx,
    )

    assert observation.ok is True, observation.result
    validated = provenance.validate_metric_claims(
        [{
            "fact_id": "largest_department",
            "value": "研发部",
            "dimensions": {"统计对象": "员工"},
        }],
        recorder.artifacts,
        answer="研发部的员工数量最多。",
    )
    fact_evidence = provenance.annotate_answer_facts(
        "研发部的员工数量最多。",
        recorder.artifacts,
        validated,
    )

    assert fact_evidence == [
        {
            "text": "研发部",
            "status": "computed_exact",
            "artifact_ids": [recorder.artifacts[0].id],
            "fact_id": "largest_department",
            "fact_type": "category",
            "label": "部门员工数最多",
        }
    ]


def test_date_fact_is_semantically_confirmed_with_normalized_answer(tmp_path):
    df = pd.DataFrame({"event_date": ["2026-10-01"]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    observation = RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='latest_event', fact_type='date', subject='event date', "
                "predicate='latest', value='2026-10-01', label='Latest event date', "
                "source_columns=['event_date'])"
            )
        },
        ctx,
    )

    assert observation.ok is True, observation.result
    evidence = provenance.annotate_answer_facts(
        "The latest event occurred on 2026/10/01.", recorder.artifacts
    )

    assert evidence[0]["status"] == "computed_exact"


def test_boolean_fact_is_semantically_confirmed_from_explicit_words(tmp_path):
    df = pd.DataFrame({"is_anomaly": [True]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    observation = RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='anomaly_detected', fact_type='boolean', subject='device', "
                "predicate='is anomalous', value=True, label='Anomaly detected', "
                "source_columns=['is_anomaly'])"
            )
        },
        ctx,
    )

    assert observation.ok is True, observation.result
    evidence = provenance.annotate_answer_facts(
        "The device is anomalous.", recorder.artifacts
    )

    assert evidence[0]["status"] == "computed_exact"


def test_month_aliases_normalize_to_same_semantic_value():
    assert provenance.normalize_semantic_value("9月", "month") == provenance.normalize_semantic_value(
        "九月", "month"
    )
    assert provenance.normalize_semantic_value("2024-09", "month") == provenance.normalize_semantic_value(
        "2024年9月", "month"
    )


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


def test_metric_claims_without_colon_or_array_are_hidden_and_parsed():
    answer, refs, errors = parse_metric_claims(
        "结论正文。"
        '<!-- metric_claims {"fact_id":"best_month","value":"2026-06",'
        '"dimensions":{"指标":"销售额"}} '
        '{"fact_id":"best_month_amount","value":59731.5,"unit":"元",'
        '"dimensions":{"指标":"销售额"}} -->'
    )

    assert answer == "结论正文。"
    assert errors == []
    assert [item["fact_id"] for item in refs] == [
        "best_month",
        "best_month_amount",
    ]


def test_malformed_metric_claims_block_is_hidden_but_reported():
    answer, refs, errors = parse_metric_claims(
        '结论。<!-- metric_claims {"fact_id":"broken"} {not-json} -->'
    )

    assert answer == "结论。"
    assert refs == [{"fact_id": "broken"}]
    assert errors


def test_unterminated_metric_claims_comment_tail_is_hidden():
    answer, refs, errors = parse_metric_claims(
        '结论。<!-- metric_claims: [{"fact_id":"broken","value":100}'
    )

    assert answer == "结论。"
    assert refs == []
    assert errors


def test_plain_text_metric_claims_tail_is_hidden_and_parsed():
    answer, refs, errors = parse_metric_claims(
        "西区占比最高，为 33.54%。\n\n"
        "metric_claims:\n"
        "- fact_id: share_west, value: 33.54\n"
        "- fact_id: share_east, value: 33.39"
    )

    assert answer == "西区占比最高，为 33.54%。"
    assert refs == [
        {"fact_id": "share_west", "value": 33.54},
        {"fact_id": "share_east", "value": 33.39},
    ]
    assert errors == []


def test_malformed_plain_text_metric_claims_tail_is_hidden_but_reported():
    answer, refs, errors = parse_metric_claims(
        "结论是西区最高。\nmetric_claims:\n- {invalid-json"
    )

    assert "metric_claims" not in answer
    assert "- {invalid-json" not in answer
    assert refs == []
    assert errors


def test_ordinary_metric_claims_mention_is_not_removed():
    ordinary = "说明：metric_claims 是旧协议名称，不是本答案数据。"

    answer, refs, errors = parse_metric_claims(ordinary)

    assert answer == ordinary
    assert refs == []
    assert errors == []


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


def test_explicit_fact_claim_must_include_every_required_dimension(tmp_path):
    df = pd.DataFrame({"department": ["研发部"], "employee_id": [1]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='largest_department', fact_type='category', "
                "subject='department', predicate='has the most employees', "
                "value='研发部', label='员工数量最多的部门', "
                "required_dimensions={'population': 'employees'}, "
                "source_columns=['department', 'employee_id'])"
            )
        },
        ctx,
    )

    validation = validate_metric_claims(
        [{
            "fact_id": "largest_department",
            "value": "研发部",
        }],
        recorder.artifacts,
    )

    assert validation[0]["status"] == "semantic_mismatch"
    assert "必要维度" in validation[0]["reason"]


def test_explicit_category_fact_value_must_appear_in_visible_answer(tmp_path):
    df = pd.DataFrame({"month": ["2024-09"], "revenue": [100]})
    recorder = ProvenanceRecorder(session_id="s1", run_id="r1")
    ctx = ToolContext(df=df, sandbox=Sandbox(df, tmp_path), provenance=recorder)
    RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='best_month', fact_type='category', "
                "subject='month', predicate='highest revenue', value='2024-09', "
                "required_dimensions={'measure': 'revenue'}, "
                "source_columns=['month', 'revenue'])"
            )
        },
        ctx,
    )
    assert recorder.artifacts
    validation = validate_metric_claims(
        [{
            "fact_id": "best_month",
            "value": "September",
            "dimensions": {"measure": "revenue"},
        }],
        recorder.artifacts,
        answer="Revenue was highest in one month.",
    )

    evidence = provenance.annotate_answer_facts(
        "Revenue was highest in one month.",
        recorder.artifacts,
        validation,
    )

    assert evidence == []


def test_claim_with_exact_and_coarse_facts_is_reported_as_partial(tmp_path):
    df = pd.DataFrame({"month": ["2024-09"], "revenue": [100]})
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
                "publish_fact(fact_id='best_month', fact_type='category', subject='month', "
                "predicate='highest revenue', value='2024-09', label='highest revenue month', "
                "required_dimensions={'measure': 'revenue'}, source_columns=['month', 'revenue'])\n"
                "publish_fact(fact_id='best_value', fact_type='numeric', subject='revenue', "
                "predicate='value in highest month', value=100, unit='USD', "
                "required_dimensions={'month': '2024-09', 'measure': 'revenue'}, "
                "source_columns=['month', 'revenue'])\n"
                "publish_fact(fact_id='baseline', fact_type='numeric', subject='baseline', "
                "predicate='historical average', value=120, unit='USD', label='平均值', "
                "source_columns=['revenue'])"
            )},
        )]),
        Reply(
            content=(
                "September had the highest revenue, at $100. Baseline was $120.\n"
                    '<!-- metric_claims: ['
                    '{"fact_id":"best_month","value":"September","dimensions":{"measure":"revenue"}},'
                    '{"fact_id":"best_value","value":100,"unit":"USD","dimensions":{"month":"09月","measure":"revenue"}}'
                    '] -->'
                ),
            tool_calls=[],
        ),
    ])

    answer = [
        event for event in run_analysis("Which month had the highest revenue?", llm, ctx)
        if isinstance(event, AnswerEvent)
    ][0]

    assert answer.text == "September had the highest revenue, at $100. Baseline was $120."
    assert [item["status"] for item in answer.fact_evidence] == [
        "computed_exact",
        "computed_exact",
        "computed_coarse",
    ]
    assert answer.claims[0]["semantic_status"] == "computed_partial"


def test_equal_values_from_different_datasets_are_not_reused_as_fact_evidence(tmp_path):
    first = ProvenanceRecorder(session_id="session-sales", run_id="run-sales")
    second = ProvenanceRecorder(session_id="session-hr", run_id="run-hr")
    sales_df = pd.DataFrame({"month": ["2024-09"], "revenue": [100]})
    people_df = pd.DataFrame({"department": ["R&D"], "headcount": [100]})
    RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='sales_total', fact_type='numeric', subject='revenue', "
                "predicate='total', value=100, unit='USD', source_columns=['revenue'])"
            )
        },
        ToolContext(df=sales_df, sandbox=Sandbox(sales_df, tmp_path / "sales"), provenance=first),
    )
    RunPythonTool().run(
        {
            "code": (
                "publish_fact(fact_id='employee_count', fact_type='numeric', subject='headcount', "
                "predicate='count', value=100, unit='people', source_columns=['headcount'])"
            )
        },
        ToolContext(df=people_df, sandbox=Sandbox(people_df, tmp_path / "people"), provenance=second),
    )

    sales_evidence = annotate_answer_numbers("Revenue was 100 USD.", first.artifacts)
    people_evidence = annotate_answer_numbers("Headcount was 100 people.", second.artifacts)

    assert sales_evidence[0]["metric_id"] == "sales_total"
    assert people_evidence[0]["metric_id"] == "employee_count"
    assert sales_evidence[0]["artifact_ids"] != people_evidence[0]["artifact_ids"]
