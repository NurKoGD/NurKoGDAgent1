# Interactive Chart Results Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将沙箱生成的图表从思考过程中的静态 PNG 升级为结论区的交互式 ECharts 结果卡片，同时保留旧 PNG 和现有 Python 绘图流程。

**Architecture:** Python 代码继续在沙箱中使用 matplotlib 和 `save_chart()` 生成 PNG；新增 `publish_chart()` 发布经过校验的结构化图表规格。后端保存规格并提供独立 JSON 接口，前端按本轮事件收集图表 ID，第一张渲染为主图，其余折叠展示；没有规格时回退到 PNG。图表展示不接入事实溯源，事实溯源仍由现有结论证据链路负责。

**Tech Stack:** Python 3、FastAPI、SQLite、Pydantic、pandas、numpy、matplotlib、React 19、TypeScript、ECharts 6、Node `node:test`、pytest。

---

## 文件结构与职责

实施时按以下边界组织改动：

- Create: `backend/charting.py` —— 结构化图表规格、类型、校验和 JSON 归一化。
- Modify: `backend/sandbox.py` —— 暴露 `publish_chart()`，保存本次执行的图表规格，并与 `save_chart()` 兼容。
- Modify: `backend/tools.py` —— 更新 `run_python` 的工具说明，让模型知道结构化图表调用规则。
- Modify: `backend/agent.py` —— 更新系统提示词，要求画图时同步发布结构化数据。
- Modify: `backend/events.py` —— 保持 `chart_id` 兼容，并为必要的结构化图表事件元数据增加可选字段。
- Modify: `backend/store.py` —— 给 `chart` 表增加可选规格字段，兼容已有数据库。
- Modify: `backend/server.py` —— 保存结构化规格、提供图表规格 API、保留 PNG API。
- Create: `backend/tests/test_charting.py` —— 图表规格纯函数和校验测试。
- Modify: `backend/tests/test_sandbox.py` —— 沙箱发布图表和旧 PNG 兼容测试。
- Modify: `backend/tests/test_store.py` —— 图表规格保存、读取和旧记录测试。
- Modify: `backend/tests/test_server.py` —— 图表规格 API、404 和静态回退测试。
- Modify: `frontend/src/lib/api.ts` —— 图表规格类型和请求函数。
- Modify: `frontend/src/lib/turns.ts` —— 从轮次事件按顺序提取并去重图表 ID。
- Modify: `frontend/src/lib/turns.test.mjs` —— 图表 ID 聚合测试。
- Create: `frontend/src/lib/chartSpec.ts` —— 前端图表规格类型、轻量校验和数据表行转换。
- Create: `frontend/src/lib/chartSpec.test.mjs` —— 前端规格和数据表转换测试。
- Create: `frontend/src/components/InteractiveChart.tsx` —— ECharts 生命周期、交互、数据表和降级回调。
- Create: `frontend/src/components/ChartResultCard.tsx` —— 主图、额外图表折叠和结果卡片。
- Modify: `frontend/src/components/ChatPanel.tsx` —— 在 Markdown 结论下渲染结果卡片。
- Modify: `frontend/src/components/ThoughtTrail.tsx` —— 保留图表生成记录，避免重复显示大图。

## Task 1: 建立后端结构化图表规格契约

**Files:**
- Create: `backend/charting.py`
- Create: `backend/tests/test_charting.py`

- [ ] **Step 1: Write the failing validation tests**

```python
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
```

- [ ] **Step 2: Run the focused tests and verify they fail**

Run:

```powershell
python -m pytest backend/tests/test_charting.py -q
```

Expected: FAIL because `backend.charting` and `normalize_chart_spec` do not exist.

- [ ] **Step 3: Implement the minimal chart contract**

`backend/charting.py` must define:

```python
SUPPORTED_CHART_TYPES = {"bar", "line", "scatter", "pie"}
MAX_CATEGORIES = 5000
MAX_SERIES = 12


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
    """Validate and return a JSON-safe chart spec."""
```

The implementation must reject unsupported types, empty or oversized arrays, length mismatches, missing series names/data, non-finite numeric values, and unsupported nested values. It must convert integer/NumPy numeric scalars to JSON-safe Python numbers and return `schema_version=1`.

- [ ] **Step 4: Run the focused tests and verify they pass**

Run:

```powershell
python -m pytest backend/tests/test_charting.py -q
```

Expected: all chart contract tests PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/charting.py backend/tests/test_charting.py
git commit -m "feat: add structured chart specification"
```

## Task 2: Publish structured chart data from the sandbox

**Files:**
- Modify: `backend/sandbox.py:84-180,330-365`
- Modify: `backend/tools.py:140-160`
- Modify: `backend/agent.py:80-105`
- Modify: `backend/tests/test_sandbox.py`
- Modify: `backend/tests/test_tools.py`

- [ ] **Step 1: Write failing sandbox tests**

Add to `backend/tests/test_sandbox.py`:

```python
def test_publish_chart_records_valid_spec_and_chart_id(sb):
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲','乙'], "
        "series=[{'name':'金额','data':[10, 20]}], unit='元')"
    )

    assert obs.ok, obs.result
    assert obs.chart_id is not None
    published = sb.consume_chart_publications()
    assert published[0]["chart_id"] == obs.chart_id
    assert published[0]["spec"]["series"][0]["data"] == [10.0, 20.0]


def test_publish_chart_rejects_invalid_spec_without_breaking_sandbox(sb):
    obs = sb.run(
        "publish_chart("
        "chart_type='bar', title='金额', categories=['甲'], "
        "series=[{'name':'金额','data':[10, 20]}])"
    )

    assert obs.ok is False
    assert "长度" in obs.result or "length" in obs.result.lower()


def test_save_chart_and_publish_chart_reuse_one_chart_id(sb):
    obs = sb.run(
        "import matplotlib.pyplot as plt\n"
        "publish_chart(chart_type='line', title='金额', "
        "categories=['甲','乙'], series=[{'name':'金额','data':[1,2]}])\n"
        "plt.plot([1, 2])\n"
        "save_chart()"
    )

    assert obs.ok, obs.result
    assert obs.chart_id is not None
    assert len(sb.consume_chart_publications()) == 1
    assert (sb.chart_dir / f"{obs.chart_id}.png").exists()
```

- [ ] **Step 2: Run the focused sandbox tests and verify they fail**

Run:

```powershell
python -m pytest backend/tests/test_sandbox.py -q
```

Expected: FAIL because `publish_chart` and `consume_chart_publications` do not exist.

- [ ] **Step 3: Implement sandbox publication**

Add to `Sandbox.globals`:

```python
"publish_chart": self.publish_chart,
```

Maintain `_chart_id`, `_chart_spec`, and a per-run publication buffer. `publish_chart()` must call `normalize_chart_spec`, reuse an existing chart ID if `save_chart()` already created one, otherwise create one, and return the chart ID. `save_chart()` must reuse a published chart ID when present so PNG and interactive spec refer to one chart. `run()` must clear per-run chart state before execution. `consume_chart_publications()` must return and clear bounded records shaped as:

```python
{"chart_id": chart_id, "spec": normalized_spec}
```

Update `run_python` tool documentation and `SYSTEM_PROMPT_TEMPLATE` to require publishing the same computed categories/series used for the plot, while retaining `save_chart()` for PNG fallback. The prompt must not mention chart provenance or ask the model to publish facts for the chart itself.

- [ ] **Step 4: Run sandbox and tools tests**

Run:

```powershell
python -m pytest backend/tests/test_sandbox.py backend/tests/test_tools.py -q
```

Expected: existing PNG, import-safety, metric/fact tests and new structured chart tests PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/sandbox.py backend/tools.py backend/agent.py backend/tests/test_sandbox.py backend/tests/test_tools.py
git commit -m "feat: publish interactive chart specs from sandbox"
```

## Task 3: Persist chart specifications and expose a JSON endpoint

**Files:**
- Modify: `backend/store.py:28-46,95-120,470-490`
- Modify: `backend/server.py:528-545,643-652`
- Modify: `backend/tests/test_store.py`
- Modify: `backend/tests/test_server.py`

- [ ] **Step 1: Write failing store and API tests**

Add to `backend/tests/test_store.py`:

```python
def test_chart_roundtrip_with_interactive_spec(store, sid):
    spec = {
        "schema_version": 1,
        "chart_type": "bar",
        "title": "金额",
        "categories": ["甲", "乙"],
        "series": [{"name": "金额", "data": [10.0, 20.0]}],
        "unit": "元",
    }
    store.add_chart(
        sid,
        "interactive-1",
        "/tmp/interactive-1.png",
        spec=spec,
        render_mode="interactive",
    )

    chart = store.get_chart("interactive-1")
    assert chart["render_mode"] == "interactive"
    assert chart["spec"] == spec


def test_old_image_chart_roundtrip_has_no_spec(store, sid):
    store.add_chart(sid, "legacy-1", "/tmp/legacy-1.png")
    chart = store.get_chart("legacy-1")
    assert chart["render_mode"] == "image"
    assert chart["spec"] is None
```

Add to `backend/tests/test_server.py`:

```python
def test_chart_spec_endpoint_returns_interactive_json(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]
    spec = {
        "schema_version": 1,
        "chart_type": "line",
        "title": "金额",
        "categories": ["甲", "乙"],
        "series": [{"name": "金额", "data": [1.0, 2.0]}],
    }
    server.get_store().add_chart(
        sid, "chart-1", str(Path(server.CHART_DIR) / "chart-1.png"),
        spec=spec, render_mode="interactive",
    )

    response = client.get("/api/charts/chart-1/spec")

    assert response.status_code == 200
    assert response.json() == {
        "chart_id": "chart-1",
        "render_mode": "interactive",
        "spec": spec,
        "image_url": "/api/charts/chart-1",
    }


def test_chart_spec_endpoint_returns_404_for_image_only_chart(client):
    did = _upload(client)
    sid = client.post("/api/sessions", json={"dataset_id": did, "title": "t"}).json()["session_id"]
    server.get_store().add_chart(sid, "legacy-1", "/tmp/legacy-1.png")

    assert client.get("/api/charts/legacy-1/spec").status_code == 404
```

- [ ] **Step 2: Run the focused tests and verify they fail**

Run:

```powershell
python -m pytest backend/tests/test_store.py::test_chart_roundtrip_with_interactive_spec backend/tests/test_server.py::test_chart_spec_endpoint_returns_interactive_json -q
```

Expected: FAIL because the chart schema and JSON endpoint do not yet exist.

- [ ] **Step 3: Add additive SQLite columns and store methods**

Extend the `chart` table with nullable `spec_json`, `render_mode`, `title`, and `chart_type` columns. In `Store.__init__`, use the existing `PRAGMA table_info(chart)` plus additive `ALTER TABLE` logic so existing databases remain readable. `add_chart()` accepts optional `spec`, derives `render_mode` (`interactive` when spec exists, otherwise `image`), and serializes only JSON-safe normalized specs. `get_chart()` decodes `spec_json` to a `spec` key and defaults old rows to `render_mode="image"`.

- [ ] **Step 4: Persist sandbox publications during a run**

In the server run loop, after each `run_analysis` event, consume pending chart publications from the same sandbox and call `store.add_chart()` with the current session, chart ID, PNG path, and spec. Keep the existing `event.chart_id` path and `/api/charts/{id}` PNG endpoint unchanged.

- [ ] **Step 5: Add the structured chart endpoint**

Add `GET /api/charts/{chart_id}/spec`. Return the exact JSON contract in the test for interactive rows. Return 404 for image-only or missing rows. Keep `/api/charts/{id}` as the image endpoint used by legacy `ThoughtTrail`.

- [ ] **Step 6: Run all backend storage/API tests**

Run:

```powershell
python -m pytest backend/tests/test_store.py backend/tests/test_server.py -q
```

Expected: all existing session/event/provenance/chart tests and new spec tests PASS.

- [ ] **Step 7: Commit**

```powershell
git add backend/store.py backend/server.py backend/tests/test_store.py backend/tests/test_server.py
git commit -m "feat: persist and serve interactive chart specs"
```

## Task 4: Make chart IDs available as ordered turn data

**Files:**
- Modify: `frontend/src/lib/turns.ts:10-165`
- Modify: `frontend/src/lib/api.ts:180-205`
- Modify: `frontend/src/lib/turns.test.mjs`

- [ ] **Step 1: Write failing turn aggregation tests**

Add:

```javascript
test('本轮按事件顺序收集并去重图表 ID', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '画图' },
    { seq: 2, type: 'observation', chart_id: 'chart-a' },
    { seq: 3, type: 'observation', chart_id: 'chart-a' },
    { seq: 4, type: 'observation', chart_id: 'chart-b' },
    { seq: 5, type: 'answer', text: '完成' },
  ])

  assert.deepEqual(turns[0].chartIds, ['chart-a', 'chart-b'])
})

test('旧事件没有 chart_id 时图表 ID 为空', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '回答' },
    { seq: 2, type: 'answer', text: '完成' },
  ])

  assert.deepEqual(turns[0].chartIds, [])
})
```

- [ ] **Step 2: Run the focused frontend tests and verify they fail**

Run:

```powershell
cd frontend
npm test -- src/lib/turns.test.mjs
```

Expected: FAIL because `Turn.chartIds` is not defined or populated.

- [ ] **Step 3: Implement ordered chart aggregation**

Add `chartIds: string[]` to `Turn` and `emptyTurn()`. In `deriveTurns`, when a non-answer event has a string `chart_id`, append it only if it is not already present in the current turn. Keep `AgentEvent.chart_id` unchanged for historical compatibility. Add:

```typescript
export interface ChartSpecResponse {
  chart_id: string
  render_mode: 'interactive'
  spec: ChartSpec
  image_url: string
}

export const chartSpecUrl = (id: string) => `/api/charts/${id}/spec`
```

and a typed `getChartSpec(id)` fetch helper that rejects non-2xx responses.

- [ ] **Step 4: Add pure frontend chart-spec helpers**

Create `frontend/src/lib/chartSpec.ts` with `ChartSpec`, `ChartSeries`, `ChartPoint`, `isChartSpec`, `chartTableRows`, and `uniqueChartIds`. `chartTableRows` must return rows using the same category and series values that ECharts renders. Invalid API data must return `false` from `isChartSpec` rather than throw.

- [ ] **Step 5: Run frontend unit tests**

Run:

```powershell
cd frontend
npm test -- src/lib/turns.test.mjs src/lib/chartSpec.test.mjs
```

Expected: all turn and chart-spec tests PASS.

- [ ] **Step 6: Commit**

```powershell
git add frontend/src/lib/turns.ts frontend/src/lib/api.ts frontend/src/lib/chartSpec.ts frontend/src/lib/chartSpec.test.mjs frontend/src/lib/turns.test.mjs
git commit -m "feat: expose ordered chart results per turn"
```

## Task 5: Build the reusable ECharts interaction component

**Files:**
- Create: `frontend/src/components/InteractiveChart.tsx`
- Modify: `frontend/src/index.css`
- Create: `frontend/src/components/InteractiveChart.test.mjs` only if a pure adapter test is needed; keep DOM-independent assertions in `chartSpec.test.mjs`.

- [ ] **Step 1: Define the component contract**

Implement:

```typescript
export default function InteractiveChart({
  chartId,
  spec,
  imageUrl,
  onLoadError,
}: {
  chartId: string
  spec: ChartSpec
  imageUrl: string
  onLoadError: () => void
})
```

The component owns an ECharts instance in a `ref`, calls `echarts.init()` once after mount, calls `setOption()` when `spec` changes, calls `resize()` from `ResizeObserver`, and calls `dispose()` during cleanup. It must never call a backend mutation from an interaction.

- [ ] **Step 2: Add the interaction controls**

Render:

- a chart container with a non-empty accessible label;
- a “图表 / 数据表” native button group;
- a “下载图片” button using ECharts `getDataURL`;
- the ECharts tooltip;
- `dataZoom` for line/bar charts with enough categories;
- legend selection for multiple series;
- a semantic HTML table in data mode.

Use the project color tokens and existing button styles. Do not hardcode light/dark palette values. Keep chart height responsive and avoid page-level horizontal overflow.

- [ ] **Step 3: Add non-blocking load/error behavior**

The component should render an error callback only for invalid spec or ECharts initialization failure. The parent decides whether to show the PNG. A chart interaction error must not throw into `ChatPanel` or stop the analysis view.

- [ ] **Step 4: Run TypeScript and production build**

Run:

```powershell
cd frontend
npm run build
```

Expected: TypeScript and Vite build PASS with ECharts imports resolved.

- [ ] **Step 5: Commit**

```powershell
git add frontend/src/components/InteractiveChart.tsx frontend/src/index.css
git commit -m "feat: add interactive ECharts component"
```

## Task 6: Render the chart result card in the final answer

**Files:**
- Create: `frontend/src/components/ChartResultCard.tsx`
- Modify: `frontend/src/components/ChatPanel.tsx:90-220`
- Modify: `frontend/src/components/ThoughtTrail.tsx:105-133`
- Modify: `frontend/src/lib/turns.ts`

- [ ] **Step 1: Define result-card behavior**

`ChartResultCard` accepts `chartIds: string[]`. It fetches specs independently for each ID, preserving order. The first interactive or image chart becomes the primary chart; additional IDs appear under a collapsed `<details>` section labeled `还有 N 张图表`.

Each chart item must have three states:

```text
loading → interactive chart when spec succeeds
loading → image fallback when spec returns 404
loading → error text when both spec and image fail
```

- [ ] **Step 2: Add the final-answer placement**

In `ChatPanel` render `ChartResultCard` immediately after `<Markdown>{turn.answer}</Markdown>` and before the existing evidence button/status blocks. Do not show an empty card when `turn.chartIds.length === 0`.

The card must not display provenance badges or Artifact IDs. The existing `onEvidence` button remains responsible for conclusion facts.

- [ ] **Step 3: Remove duplicate large chart rendering from the thought trail**

Keep the observation event and a compact “已生成图表” link in `ThoughtTrail`, but replace the large `<img>` preview with a small link or text indicator. The link may still open `/api/charts/{id}` for legacy PNG viewing. The final-answer card is the only place that renders the main chart at full size.

- [ ] **Step 4: Add card-level styling and responsive behavior**

Use existing `bg-surface`, `border-line`, `text-fg`, and related tokens. The primary chart must stack above data table and controls under 640px. The extra-chart disclosure must not nest inside the provenance panel.

- [ ] **Step 5: Run frontend tests and build**

Run:

```powershell
cd frontend
npm test
npm run build
```

Expected: all existing tests, chart-spec tests, turn tests, TypeScript checks, and Vite production build PASS.

- [ ] **Step 6: Commit**

```powershell
git add frontend/src/components/ChartResultCard.tsx frontend/src/components/ChatPanel.tsx frontend/src/components/ThoughtTrail.tsx frontend/src/lib/turns.ts
git commit -m "feat: show interactive charts in final answer"
```

## Task 7: Add end-to-end compatibility coverage and documentation

**Files:**
- Modify: `backend/tests/test_agent.py`
- Modify: `backend/tests/test_server.py`
- Modify: `backend/tests/test_sandbox.py`
- Modify: `frontend/src/lib/turns.test.mjs`
- Modify: `docs/学习进度.md` —— 记录交互图表原理、PNG 与结构化数据的区别、降级策略和验证命令。

- [ ] **Step 1: Add an agent/tool-cycle fixture for chart publication**

Use the existing FakeLLM test pattern to return a `run_python` call that publishes a chart and then a final answer. Assert that the observation has a chart ID, the server/store path can retrieve the chart spec, and the final answer still contains only natural-language text.

- [ ] **Step 2: Add historical compatibility coverage**

Create a store row with only `file_path` and assert:

```text
GET /api/charts/{id}      → existing PNG behavior
GET /api/charts/{id}/spec → 404
frontend chart result     → image fallback path
```

- [ ] **Step 3: Add multiple-chart ordering coverage**

Record two observation events with `chart-a`, `chart-a`, and `chart-b`, then assert the derived turn contains exactly `['chart-a', 'chart-b']`; assert the card contract chooses `chart-a` as primary and exposes one additional chart.

- [ ] **Step 4: Run the full verification suite**

Run:

```powershell
python -m pytest -q
cd frontend
npm test
npm run build
git diff --check
```

Expected:

- all backend tests PASS;
- all frontend tests PASS;
- Vite production build PASS;
- `git diff --check` reports no whitespace errors.

- [ ] **Step 5: Record the implementation/test contract**

Update `docs/学习进度.md` with:

1. why PNG cannot provide true chart interaction;
2. why the same Python calculation publishes both PNG and structured data;
3. why chart display is intentionally separate from fact provenance;
4. how old image-only charts degrade safely;
5. the commands used to verify the feature.

- [ ] **Step 6: Commit the compatibility and learning record**

```powershell
git add backend/tests/test_agent.py backend/tests/test_server.py backend/tests/test_sandbox.py frontend/src/lib/turns.test.mjs docs/项目理解学习.md
git commit -m "test: cover interactive chart compatibility"
```

## Final acceptance checklist

- [ ] A chart generated by a sandbox Python run appears directly below the final answer.
- [ ] The first chart is the primary chart; additional charts are collapsed.
- [ ] ECharts supports tooltip, click details, zoom/drag, legend toggles, data-table view, and image download.
- [ ] Existing matplotlib/PNG charts continue to display.
- [ ] Invalid interactive data does not break the answer.
- [ ] Chart cards do not show provenance status or Artifact IDs.
- [ ] Conclusion facts continue to use the existing provenance panel.
- [ ] Backend tests, frontend tests, production build, and whitespace checks pass.
