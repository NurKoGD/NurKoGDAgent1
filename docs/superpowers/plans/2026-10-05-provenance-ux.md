# 结论证据与溯源面板体验改进实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 清理答案中的 `metric_claims` 协议泄漏，并将溯源面板改成去重、易读、默认简洁且可展开查看代码依据的体验。

**Architecture:** 后端继续保存现有 Execution、Artifact、Fact、Claim 和证据字段；新答案不再被提示输出机器引用，答案出口兼容解析并清理旧 HTML/纯文本协议块。前端把通用事实和数字证据合成一个视图，只有能通过事实/产物标识确认是同一证据时才去重，并将相关执行代码放在结论级折叠详情中。

**Tech Stack:** Python、pytest、Pydantic、React、TypeScript、Node.js `node:test`、Vite。

**Design:** `docs/superpowers/specs/2026-10-05-provenance-ux-design.md`

---

## 文件职责图

| 文件 | 改动职责 |
|---|---|
| `backend/provenance.py` | 识别、解析并从可见答案中剥离旧 `metric_claims` HTML/纯文本尾部块 |
| `backend/agent.py` | 移除要求新答案输出 `metric_claims` 的系统提示 |
| `backend/tools.py` | 移除工具说明中要求模型在答案末尾输出 `metric_claims` 的指令 |
| `backend/tests/test_provenance.py` | 覆盖协议兼容解析、清理边界、损坏协议和事实关联 |
| `backend/tests/test_agent.py` | 确认新 Agent 提示不再要求答案携带机器协议 |
| `backend/tests/test_server.py` | 确认历史事件和 SSE 回放会清理旧答案，但不改数据库原始记录 |
| `backend/server.py` | 在历史事件和 SSE 响应边界清理旧答案 payload |
| `frontend/src/lib/provenance.ts` | 纯函数：合并/去重证据并将内部状态转换为面向用户的文案 |
| `frontend/src/lib/provenance.test.mjs` | 用 Node 内置测试覆盖证据去重、同值异义和状态文案 |
| `frontend/src/components/ProvenancePanel.tsx` | 统一展示关键事实、折叠显示相关执行依据和代码 |

不新增数据库迁移，不删除 API 中的旧证据字段。避免顺手修改不相关的 Agent、Sandbox、存储逻辑。

## Task 1: 停止生成协议并可靠清理旧协议块

**Files:**
- Modify: `backend/tests/test_provenance.py`
- Modify: `backend/tests/test_agent.py`
- Modify: `backend/provenance.py`
- Modify: `backend/agent.py`
- Modify: `backend/tools.py`

- [x] **Step 1: 为纯文本协议块写回归测试**

在 `backend/tests/test_provenance.py` 增加测试，传入：

```python
answer, claims, errors = parse_metric_claims(
    "西区占比最高，为 33.54%。\n\n"
    "metric_claims:\n"
    "- fact_id: share_west, value: 33.54\n"
    "- fact_id: share_east, value: 33.39"
)
assert answer == "西区占比最高，为 33.54%。"
assert claims == [
    {"fact_id": "share_west", "value": 33.54},
    {"fact_id": "share_east", "value": 33.39},
]
assert errors == []
```

另加两个边界测试：

```python
answer, _, errors = parse_metric_claims(
    "结论是西区最高。\nmetric_claims:\n- {invalid-json"
)
assert "metric_claims" not in answer
assert "- {invalid-json" not in answer
assert errors

ordinary = "说明：metric_claims 是旧协议名称，不是本答案数据。"
answer, claims, errors = parse_metric_claims(ordinary)
assert answer == ordinary
assert claims == []
assert errors == []
```

- [x] **Step 2: 运行定向测试并确认失败原因**

Run: `python -m pytest backend/tests/test_provenance.py -k "plain_text_metric_claims or malformed_plain_metric_claims or ordinary_metric_claims_mention" -q`

Expected: 新增测试失败，当前解析器未从普通 `metric_claims:` 尾部块剥离内容。

- [x] **Step 3: 实现受限的纯文本尾部块解析**

在 `backend/provenance.py` 为 `parse_metric_claims()` 增加专用尾部块识别：

- 只把独立一行的 `metric_claims:`（大小写不敏感、允许外围空白）视为协议起始，不匹配普通句子中的单词。
- 仅处理该标记之后直到答案结尾的尾部内容，避免删除其前面的可见答案。
- 解析 `- fact_id: <id>, value: <scalar>` 记录；数字转为 `int`/`float`，引号包裹值转为字符串。
- 对无法解析的尾部块仍从可见答案中移除，并返回诊断错误。
- 保留当前 HTML 注释格式及其既有测试。

- [x] **Step 4: 运行后端协议测试**

Run: `python -m pytest backend/tests/test_provenance.py -q`

Expected: PASS，包括已有 HTML 注释、损坏 HTML 注释、必要维度和值校验测试。

- [x] **Step 5: 移除新答案的 `metric_claims` 输出要求**

从 `backend/agent.py::SYSTEM_PROMPT_TEMPLATE` 删除要求最终答案附带 `metric_claims` 的条款；从 `backend/tools.py::RunPythonTool.description` 删除要求答案末尾写引用注释的句子。保留 `publish_fact()`、事实校验和旧协议解析能力。

更新 `backend/tests/test_agent.py` 中断言 Prompt 必须包含 `metric_claims` 的测试，使其验证新 Prompt 不要求该协议，且仍要求发布关键事实。

- [x] **Step 6: 运行 Agent 与工具测试**

Run: `python -m pytest backend/tests/test_agent.py backend/tests/test_provenance.py -q`

Expected: PASS；Agent 正常生成自然语言答案，旧格式仍可解析，新 Prompt 不要求机器协议。

## Task 2: 建立单一证据展示模型

**Files:**
- Create: `frontend/src/lib/provenance.ts`
- Create: `frontend/src/lib/provenance.test.mjs`

- [x] **Step 1: 写证据合并和去重测试**

在 `provenance.test.mjs` 使用 Node `node:test` 编写断言，至少覆盖：

1. 相同 `artifact_id`、fact ID、值和单位的 `fact_evidence` 与 `numeric_evidence` 合并成一条，保留事实证据的标签和状态。
2. 值同为 `100`，但 fact ID 分别为 `sales_total` 和 `cost_total` 时保留两条，不得仅按数字合并。
3. 缺少新字段的历史 Claim 输入返回空证据列表，不抛异常。
4. 每种内部状态映射成设计文档中的用户文案。

- [x] **Step 2: 运行测试确认 helper 尚不存在**

Run: `npm test -- --test-name-pattern="溯源证据|事实状态"`, working directory `frontend`.

Expected: FAIL，测试无法导入尚未创建的 `provenance.ts`。

- [x] **Step 3: 实现纯函数**

在 `frontend/src/lib/provenance.ts` 定义 `EvidenceItem` 类型及：

```ts
export function mergeEvidence(
  factEvidence: Array<Record<string, unknown>> = [],
  numericEvidence: Array<Record<string, unknown>> = [],
): EvidenceItem[]

export function evidenceStatusLabel(status: unknown): string
```

去重规则：

- 事实证据先进入结果，数字证据只作兼容补充。
- 只有 artifact ID 相交，或 fact ID、归一化值、单位都一致时才去重。
- 不允许仅按数值或显示文本相同而去重。
- 合并时保留 artifact ID 并优先保留事实类型、标签、单位和通用事实状态。

状态文案严格按设计文档第 4 节映射；未知状态显示“状态待确认”。

- [x] **Step 4: 运行纯函数测试**

Run: `npm test -- --test-name-pattern="溯源证据|事实状态"`, working directory `frontend`.

Expected: PASS，特别确认相同数字的不同 Fact 不会被合并。

## Task 3: 改造溯源面板为“结论 → 关键事实 → 可展开依据”

**Files:**
- Modify: `frontend/src/components/ProvenancePanel.tsx`
- Modify: `frontend/src/lib/api.ts`（仅当当前类型缺少渲染所需字段时）
- Test: `frontend/src/lib/provenance.test.mjs`

- [x] **Step 1: 为展示映射和折叠详情补测试**

扩充纯函数测试，验证：

- 一个 Claim 的事实和数字证据通过 `mergeEvidence()` 得到统一列表。
- 引用相同 Artifact 的重复记录仅出现一次。
- 展示详情所需的 artifact IDs 保留，能够关联 API 中对应 Artifact。
- 两个不同 fact ID 即使值相同仍各有自己的详情依据。

- [x] **Step 2: 更新 `ProvenancePanel`**

在 `ProvenancePanel.tsx`：

- 删除分开的“指标校验”“事实校验”和两组重复证据行。
- 在每条结论下方显示统一的“关键事实”列表及 `evidenceStatusLabel()` 文案。
- 根据 evidence 的 `artifact_ids` 找到对应 Artifact，再根据 `execution_id` 找到执行记录。
- 使用原生 `<details><summary>查看计算依据</summary>...</details>` 折叠展示相关代码、公式、来源列、单位和维度。
- 同一 Claim 的关联 Execution 只展示一次；不要把未被该结论引用的中间 Artifact 默认塞进该 Claim。
- 增加简短说明：“状态表示代码执行结果与结论的对应程度，不代表公式或业务口径已经独立证明正确。”
- 旧事件缺少证据字段时保持页面可用，并显示“暂无可关联的关键事实”，不渲染 `undefined`。

- [x] **Step 3: 运行前端测试和类型构建**

Run: `npm test`, working directory `frontend`.

Expected: PASS。

Run: `npm run build`, working directory `frontend`.

Expected: TypeScript 检查和 Vite 生产构建成功。

## Task 4: 端到端回归与范围验收

**Files:**
- Test: `backend/tests/test_provenance.py`
- Test: `backend/tests/test_agent.py`
- Test: `backend/tests/test_server.py`
- Modify: `backend/server.py`
- Test: `frontend/src/lib/provenance.test.mjs`
- Review: `docs/superpowers/specs/2026-10-05-provenance-ux-design.md`

- [x] **Step 1: 验证历史事件回放的旧协议清理**

在 `backend/tests/test_server.py` 增加测试：创建会话，直接向 Store 写入包含纯文本 `metric_claims` 的旧 `AnswerEvent`，再请求 `/events`。断言响应中的答案正文已剥离协议，而重新读取 Store 中的事件时原始 payload 仍含协议。

再通过 SSE endpoint 读取同一事件，断言发送给浏览器的 `data:` payload 同样没有协议文本。

Run: `python -m pytest backend/tests/test_server.py -k "legacy_answer_protocol" -q`

Expected: 新增测试失败，当前历史事件和 SSE endpoint 原样返回数据库 payload。

- [x] **Step 2: 实现只作用于响应副本的清理**

在 `backend/server.py` 增加小型私有 helper：仅对 `type == "answer"` 且 payload 中有字符串 `text` 的事件调用 `parse_metric_claims()`，复制 payload 并替换 `text` 为可见答案。`/events` 列表与 SSE 生成器都通过此 helper 输出，不改 Store 和数据库内容。

Run: `python -m pytest backend/tests/test_server.py -k "legacy_answer_protocol" -q`

Expected: PASS；事件 API 和 SSE 响应干净，Store 中原始数据不变。

- [x] **Step 3: 运行全部后端测试**

Run: `python -m pytest backend/tests -q`

Expected: 全部 PASS；允许并记录现有非阻断弃用警告。

- [x] **Step 4: 运行全部前端测试**

Run: `npm test`, working directory `frontend`.

Expected: 全部 PASS。

- [x] **Step 5: 运行生产构建和差异格式检查**

Run: `npm run build`, working directory `frontend`.

Expected: 成功。

Run: `git diff --check`

Expected: 无空白错误。

- [x] **Step 6: 按验收清单检查行为**

确认：

- 用户可见答案不包含 HTML 或纯文本 `metric_claims` 协议块。
- 历史事件和 SSE 重放不显示旧协议，数据库原始事件仍未被改写。
- 普通正文中偶然提到 `metric_claims` 不会被误删。
- 数值与通用事实证据合并；同值异义事实仍分别展示。
- 默认显示结论和关键事实，执行代码默认折叠。
- 展开后代码和来源列确实对应当前 Fact 的 Artifact。
- 未确认语义的事实不被提升成 `computed_exact`。
- 状态提示没有宣称公式必然正确。
- 旧 HTML 协议、旧事件字段和旧数据库记录仍兼容。

## 执行说明

- 严格按测试先行：每项先增加失败测试，再实现，再运行定向测试。
- 保留工作区已有未提交修改；不重置、不清理、不覆盖无关文件。
- 本计划不安排自动 Git commit，沿用当前工作区的未提交状态。
- 当前协作约束下按单线程 inline 执行；每个 Task 完成后复核测试结果，再继续下一 Task。
