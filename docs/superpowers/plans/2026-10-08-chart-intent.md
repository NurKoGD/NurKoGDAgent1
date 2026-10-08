# Chart Intent Recognition Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the boolean chart gate with deterministic structured intent that recognizes synonyms, negation, existing-chart questions, ambiguity, and explicit chart-type requirements while preserving current chart compatibility.

**Architecture:** Add a focused `backend/chart_intent.py` parser that normalizes text and returns an immutable `ChartIntent`. Keep `question_requests_chart()` as a compatibility wrapper. `agent.py` passes intent into the system prompt and sandbox; the sandbox remains the final permission and requested-type gate. No frontend schema or database migration is needed because intent is local to one analysis turn.

**Tech Stack:** Python 3, dataclasses, `re`, `unicodedata`, pytest, existing agent event flow, existing `ChartSpec` and ECharts interfaces.

---

### Task 1: Specify parser behavior with failing tests

**Files:**
- Create: `backend/tests/test_chart_intent.py`
- Modify: `backend/tests/test_charting.py`

- [x] **Step 1: Add tests for normalization and all intent modes**

Create `backend/tests/test_chart_intent.py`:

```python
from backend.chart_intent import ChartIntent, detect_chart_intent, normalize_question


def test_normalize_question_applies_nfkc_casefold_and_whitespace_rules():
    assert normalize_question("  请生成ＰＩＥ　ＣＨＡＲＴ  ") == "请生成pie chart"


def test_pie_synonyms_return_generation_intent_with_canonical_type():
    cases = [
        ("各个月份商品销售的饼图", "饼图"),
        ("各个月份商品销售的饼状图", "饼状图"),
        ("各个月份商品销售的饼形图", "饼形图"),
        ("按月份生成 pie chart", "pie chart"),
    ]
    for question, term in cases:
        intent = detect_chart_intent(question)
        assert intent.mode == "generate"
        assert intent.chart_type == "pie"
        assert intent.confidence in {"explicit", "inferred"}
        assert intent.matched_terms == (term,)


def test_bar_line_and_scatter_aliases_return_canonical_types():
    assert detect_chart_intent("各门店画条形图").chart_type == "bar"
    assert detect_chart_intent("展示销售趋势折线图").chart_type == "line"
    assert detect_chart_intent("生成散点图").chart_type == "scatter"
    assert detect_chart_intent("create a bar chart").chart_type == "bar"


def test_explicit_negation_disables_chart_generation():
    intent = detect_chart_intent("不要画图，只告诉我哪个月卖得最好")
    assert intent.mode == "none"
    assert intent.chart_type is None
    assert intent.confidence == "explicit"


def test_existing_chart_analysis_is_not_a_generation_request():
    assert detect_chart_intent("图表中哪个月份最高").mode == "analyze_existing"
    assert detect_chart_intent("饼图中哪个类别占比最高").mode == "analyze_existing"


def test_chart_concept_question_is_not_a_generation_request():
    assert detect_chart_intent("饼图是什么意思").mode == "none"


def test_ambiguous_display_request_requires_clarification():
    intent = detect_chart_intent("展示销售情况")
    assert intent.mode == "clarify"
    assert intent.confidence == "ambiguous"
    assert not intent.allows_generation


def test_plain_analysis_has_no_chart_intent():
    intent = detect_chart_intent("哪个月卖得最好")
    assert intent.mode == "none"
    assert intent.chart_type is None
```

In `backend/tests/test_charting.py`, extend the parameter table for `test_question_requests_chart_only_for_explicit_chart_intent` with:

```python
("各个月份商品销售的饼状图", True),
("展示销售情况", False),
("图表中哪个月份最高", False),
("请生成销售情况图表", True),
```

- [x] **Step 2: Run the focused tests and verify they fail for the missing parser**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_chart_intent.py backend/tests/test_charting.py::test_question_requests_chart_only_for_explicit_chart_intent -q
```

Expected: collection fails because `backend.chart_intent` has not been created yet.

### Task 2: Implement the `ChartIntent` model and parser

**Files:**
- Create: `backend/chart_intent.py`
- Test: `backend/tests/test_chart_intent.py`

- [x] **Step 1: Implement the data model, aliases, normalization, and ordered decisions**

Create `backend/chart_intent.py` with these public definitions and rules:

```python
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

ChartMode = Literal["generate", "analyze_existing", "none", "clarify"]
ChartConfidence = Literal["explicit", "inferred", "ambiguous"]


@dataclass(frozen=True)
class ChartIntent:
    mode: ChartMode
    chart_type: str | None
    confidence: ChartConfidence
    matched_terms: tuple[str, ...]
    reason: str

    @property
    def allows_generation(self) -> bool:
        return self.mode == "generate"


CHART_TYPE_ALIASES: dict[str, tuple[str, ...]] = {
    "pie": ("饼状图", "饼形图", "圆饼图", "饼图", "pie chart", "pie"),
    "bar": ("横向柱状图", "柱状图", "条形图", "bar chart", "bar"),
    "line": ("折线图", "趋势图", "line chart", "line"),
    "scatter": ("散点图", "scatter plot", "scatter"),
}
```

Implement `normalize_question(question: str) -> str` using Unicode NFKC, `casefold()`, whitespace collapse, and trim. Implement `detect_chart_intent(question: str) -> ChartIntent` with this precedence:

1. A direct chart negation (`不要画图`, `无需图表`, `不需要生成图表`, `不用可视化`, `只要文字`) returns `none` with explicit confidence.
2. A concept question (`饼图是什么意思`, `什么是图表`) returns `none`.
3. A reference to an existing visualization (`图表中`, `这张图`, `已有图`, `从图上看`) returns `analyze_existing`.
4. An explicit visualization request (`画/绘制/生成/制作` with a chart/visualization term, or `请可视化...`) returns `generate`; map any matched alias to its canonical type. If no type was specified, use `chart_type=None`.
5. A chart-type alias used as the requested output noun (`各个月份商品销售的饼状图`) returns `generate` with `confidence="inferred"`.
6. A known ambiguous display request (`展示销售情况`, `销售趋势如何`, `销售情况怎样`) returns `clarify` with ambiguous confidence.
7. Otherwise return `none`.

For alias matching, search longest aliases first, use word boundaries for English aliases, and preserve the matched spelling from the normalized question in `matched_terms`. Return a concise Chinese `reason` for every mode.

- [x] **Step 2: Run parser tests and verify they pass**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_chart_intent.py backend/tests/test_charting.py::test_question_requests_chart_only_for_explicit_chart_intent -q
```

Expected: all parser and compatibility-table cases pass.

### Task 3: Wire intent into the compatibility gate and Agent turn

**Files:**
- Modify: `backend/charting.py`
- Modify: `backend/agent.py`
- Modify: `backend/tests/test_charting.py`
- Modify: `backend/tests/test_agent.py`

- [x] **Step 1: Add tests for compatibility and ambiguous-turn behavior**

In `backend/tests/test_agent.py`, add:

```python
def test_ambiguous_chart_request_returns_clarification_without_tool_calls(ctx):
    llm = FakeLLM([])
    events = list(run_analysis("展示销售情况", llm, ctx))

    answers = [event for event in events if isinstance(event, AnswerEvent)]
    assert len(answers) == 1
    assert "是否希望生成图表" in answers[0].text
    assert llm.calls == []
```

Also add this exact test to prove that an existing-chart question cannot create a new chart even if the model attempts it:

```python
def test_existing_chart_analysis_does_not_create_new_chart(ctx):
    llm = FakeLLM([
        Reply(content=None, tool_calls=[ToolCall(
            id="c1",
            name="run_python",
            args={"code": (
                "publish_chart(chart_type='bar', title='销售额', "
                "categories=['甲','乙'], "
                "series=[{'name':'销售额','data':[10,20]}])"
            )},
        )]),
        Reply(content="图表中乙最高。", tool_calls=[]),
    ])

    events = list(run_analysis("图表中哪个月份最高", llm, ctx))
    observation = next(event for event in events if isinstance(event, ObservationEvent))

    assert observation.ok is True
    assert observation.chart_id is None
```

- [x] **Step 2: Run the two new Agent tests and verify they fail**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_agent.py::test_ambiguous_chart_request_returns_clarification_without_tool_calls -q
```

Expected: FAIL because `run_analysis()` does not yet distinguish `clarify`.

- [x] **Step 3: Make the legacy boolean function delegate to the parser**

In `backend/charting.py`, import `detect_chart_intent` and replace the regex implementation in `question_requests_chart()` with:

```python
def question_requests_chart(question: str) -> bool:
    """Compatibility wrapper: return whether the current turn may generate a chart."""
    return detect_chart_intent(question).allows_generation
```

Remove `_CHART_INTENT_PATTERNS` and its direct regex imports if unused.

- [x] **Step 4: Pass the structured intent through `run_analysis()`**

In `backend/agent.py`:

- Detect `chart_intent = detect_chart_intent(question)` once at the beginning of `run_analysis()`.
- If `chart_intent.mode == "clarify"`, emit the `QuestionEvent`, then one `AnswerEvent` asking whether the user wants a chart, and return without calling `llm.chat()` or any tool.
- Set sandbox chart permission from `chart_intent.allows_generation`.
- Extend `build_system_prompt(df, chart_intent=None)` with an optional argument. Include a short, turn-specific instruction for `generate`, `analyze_existing`, and `none`.
- When `chart_type` is explicit, tell the model to use that exact type.

Keep the optional argument so existing callers and tests using `build_system_prompt(df)` remain compatible.

- [x] **Step 5: Run Agent and chart intent tests**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_agent.py backend/tests/test_chart_intent.py backend/tests/test_charting.py -q
```

Expected: all relevant tests pass.

### Task 4: Enforce explicit requested type at the sandbox boundary

**Files:**
- Modify: `backend/sandbox.py`
- Modify: `backend/agent.py`
- Modify: `backend/tests/test_sandbox.py`
- Modify: `backend/tests/test_agent.py`

- [x] **Step 1: Add a failing test for chart-type mismatch**

In `backend/tests/test_sandbox.py`, add:

```python
def test_publish_chart_rejects_type_different_from_explicit_user_request(sb):
    sb.set_charting_enabled(True, expected_type="pie")
    obs = sb.run(
        "publish_chart(chart_type='line', title='销售', categories=['甲','乙'], "
        "series=[{'name':'销售额','data':[10,20]}])"
    )

    assert obs.ok is False
    assert "用户明确要求的是 pie" in obs.result
    assert "当前提交的是 line" in obs.result
```

- [x] **Step 2: Run the test and verify it fails**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_sandbox.py::test_publish_chart_rejects_type_different_from_explicit_user_request -q
```

Expected: FAIL because the sandbox does not yet store or enforce an expected chart type.

- [x] **Step 3: Extend sandbox chart configuration without breaking the old API**

Change the signature to:

```python
def set_charting_enabled(
    self,
    enabled: bool,
    *,
    expected_type: str | None = None,
) -> None:
```

Store `expected_type` only when `enabled` is true. In `publish_chart()`, before normalizing the spec, raise `ValueError` if an expected type exists and differs from `chart_type`, with the exact user-readable message asserted by the test. In `run_analysis()`, call `set_charting_enabled(chart_intent.allows_generation, expected_type=chart_intent.chart_type)`; `None` leaves model type selection open.

- [x] **Step 4: Run sandbox and Agent tests**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest backend/tests/test_sandbox.py backend/tests/test_agent.py -q
```

Expected: all sandbox and Agent tests pass, including ordinary-question blocking and existing PNG/interactive chart compatibility.

### Task 5: Verify the full system and update progress records

**Files:**
- Modify: `docs/开发进度.md`
- Verify: `backend/tests/`, `frontend/`

- [x] **Step 1: Add the new implementation record**

Append a dated section to `docs/开发进度.md` describing the structured intent modes, normalization and synonym registry, sandbox enforcement, compatibility wrapper, clarification behavior, type mismatch response, and focused regression coverage. Record only test results actually observed.

- [x] **Step 2: Run all backend tests**

Run:

```powershell
$env:PYTHONUTF8='1'; python -m pytest -q
```

Expected: all backend tests pass.

- [x] **Step 3: Run all frontend tests and production build**

From `frontend/`, run:

```powershell
npm test
npm run build
```

Expected: all frontend tests pass and Vite builds successfully. An existing large-chunk warning may remain.

- [x] **Step 4: Check final diff formatting**

Run:

```powershell
git diff --check
```

Expected: no whitespace errors.
