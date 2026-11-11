# 溯源证据可读性改进实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 避免 Markdown 表格的明确序号污染数字溯源，并让结论状态和单项证据状态更容易理解、可采取行动。

**Architecture:** 后端仅依据 Markdown 表头中明确的序号/排名语义排除对应列的数字单元格；前端分别映射结论级和证据级状态，并在证据侧栏说明如何阅读状态与展开检查计算依据。API 和存储模型保持不变。

**Tech Stack:** Python、pytest、TypeScript、Node.js `node:test`、React、Vite。

**Design:** `docs/superpowers/specs/2026-10-09-provenance-evidence-clarity-design.md`

---

## 文件职责

| 文件 | 职责 |
|---|---|
| `backend/tests/test_provenance.py` | 覆盖排名/序号表格排除及非序号业务列保留 |
| `backend/provenance.py` | 解析 Markdown 表格表头，定位并排除明确序号列数字范围 |
| `frontend/src/lib/provenance.test.mjs` | 覆盖单项证据状态文案 |
| `frontend/src/lib/provenance.ts` | 提供单项状态与结论整体状态的分别映射 |
| `frontend/src/lib/turns.test.mjs` | 覆盖结论整体状态文案 |
| `frontend/src/lib/turns.ts` | 映射结论整体状态到清晰、可行动的提示 |
| `frontend/src/components/ProvenancePanel.tsx` | 展示如何阅读状态及应检查的计算依据 |

## Task 1：表格序号不再误报为数字证据

- [x] 在 `backend/tests/test_provenance.py` 添加两个回归测试：序号/排名表首列数字不出现在 `annotate_answer_numbers()` 结果中，但同表销售额数字保留；“门店编号”列数字仍作为普通业务数字处理。
- [x] 运行新增测试，确认它们在实现前失败。
- [x] 在 `backend/provenance.py` 中识别 Markdown 表头及分隔行，仅对明确命名为 `序号`、`排名`、`名次`、`rank` 等的列收集数据单元格数字范围；将这些范围与现有日期/列表标记范围一并排除。
- [x] 运行 `python -m pytest backend/tests/test_provenance.py -k "markdown_table"`，确认新增测试通过；再运行完整溯源测试文件。

## Task 2：区分结论整体状态与单项证据状态

- [x] 在 `frontend/src/lib/provenance.test.mjs` 更新状态断言并新增整体状态与单项状态不同的用例；单项文案需说明“找到了什么/没找到什么”和“应核对什么”。
- [x] 运行状态定向测试，确认目标文案的断言失败。
- [x] 在 `frontend/src/lib/provenance.ts` 为单项证据提供状态文案，为 Claim 聚合状态提供独立文案函数；保留历史 `computed` 状态兼容。
- [x] 在 `frontend/src/lib/turns.test.mjs` 覆盖整体状态映射，再在 `frontend/src/lib/turns.ts` 更新对应文案，避免同一状态含义在不同视图中冲突。
- [x] 运行 `cd frontend; npm test`，确认前端测试通过。

## Task 3：给证据面板增加“怎么看”指引并验收

- [x] 在 `frontend/src/components/ProvenancePanel.tsx` 将状态解释更新为简明指引：代码匹配表示记录到相符产物；待核对表示值或业务含义关联不足；建议展开查看代码、事实标签、维度、单位和来源列。
- [x] 明确说明运行记录不独立证明公式或业务口径正确。
- [x] 运行 `python -m pytest backend/tests -q`。
- [x] 运行 `cd frontend; npm test` 和 `npm run build`。
- [x] 运行 `git diff --check`，并检查差异仅包含本计划所列文件及本设计/计划文档。

## 执行约束

- 每个行为改动遵循先写测试、确认失败，再实现并确认通过。
- 不改变证据匹配算法、数据库、API 字段或既有用户工作区状态。
- 本次在当前会话内联执行；不自动提交 Git commit。
