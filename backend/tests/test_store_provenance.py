from backend.store import Store


def test_store_roundtrips_structured_provenance(tmp_path):
    store = Store(str(tmp_path / "provenance.db"))
    dataset_id = store.create_dataset("d", "d.csv", {}, "/tmp/d.csv")
    session_id = store.create_session(dataset_id, "s")

    snapshot_id = store.create_dataset_snapshot(
        dataset_id, "sha256:d", {"columns": ["金额"]}
    )
    execution_id = store.add_execution(
        session_id=session_id,
        run_id="run-1",
        tool_name="run_python",
        code="total = 30",
        status="succeeded",
        environment={"python": "3"},
    )
    artifact_id = store.add_artifact(
        execution_id=execution_id,
        kind="scalar",
        name="total",
        value_preview="30",
        schema={"type": "number"},
        source_rows=[],
        source_columns=["金额"],
        lineage_quality="coarse",
    )
    claim_id = store.add_claim(
        session_id=session_id,
        answer_event_id=f"{session_id}:4",
        text="总额为 30 元。",
        kind="metric",
        value=30,
        unit="元",
        status="unverified",
        numeric_evidence=[{"text": "30", "status": "computed", "artifact_ids": [artifact_id]}],
        metric_ids=["sales_total"],
        semantic_status="computed_exact",
    )
    store.add_claim_evidence(claim_id, artifact_id, "summarized_from")

    data = store.list_provenance(session_id)

    assert data["dataset_snapshots"][0]["id"] == snapshot_id
    assert data["executions"][0]["id"] == execution_id
    assert data["artifacts"][0]["id"] == artifact_id
    assert data["claims"][0]["id"] == claim_id
    assert data["claims"][0]["numeric_evidence"][0]["status"] == "computed"
    assert data["claims"][0]["metric_ids"] == ["sales_total"]
    assert data["claims"][0]["semantic_status"] == "computed_exact"
    store.add_artifact(
        execution_id=execution_id,
        kind="metric",
        name="sales_september",
        value_preview="2374.5",
        schema={"type": "metric"},
        source_rows=[],
        source_columns=["月份", "金额"],
        lineage_quality="exact",
        metric_id="sales_september",
        label="九月销售额",
        dimensions={"月份": "九月"},
        formula="sum(金额) where 月份='九月'",
    )
    metric = next(
        item for item in store.list_provenance(session_id)["artifacts"]
        if item["metric_id"] == "sales_september"
    )
    assert metric["label"] == "九月销售额"
    assert metric["dimensions"] == {"月份": "九月"}
    assert metric["formula"] == "sum(金额) where 月份='九月'"
    assert data["claim_evidence"][0]["relation"] == "summarized_from"
    store.close()
