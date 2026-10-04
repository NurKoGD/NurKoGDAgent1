# 通用事实语义确认 Implementation Plan

> **For agentic workers:** Execute this plan task-by-task with TDD and verify every checkpoint.

**Goal:** 让非数字结论拥有独立代码事实证据，并减少必要语义已匹配却被错误降级为 `computed_coarse` 的情况。

**Architecture:** 在现有 `ArtifactRecord`/`publish_metric` 兼容层上增加通用值候选、必要维度和辅助维度；答案出口同时生成数字证据和通用事实证据。旧数字字段继续保留，前端新增事实状态展示。

**Tech Stack:** Python、Pydantic 事件模型、SQLite 现有 JSON 字段、React/TypeScript、pytest、Node test。

---

## Task 1: 建立失败回归测试

**Files:**
- Modify: `backend/tests/test_provenance.py`
- Modify: `backend/tests/test_sandbox.py`

- [ ] 添加分类值、日期值和辅助维度不应降级的失败测试。
- [ ] 添加 `9月`/`九月`/`2024-09` 的归一化失败测试。
- [ ] 添加“最佳月份”答案主体和金额分别有证据的失败测试。
- [ ] 运行新增测试，确认失败原因是现有证据模型缺少通用事实匹配。

## Task 2: 扩展 Artifact 和沙箱事实发布

**Files:**
- Modify: `backend/sandbox.py`
- Modify: `backend/provenance.py`
- Modify: `backend/tools.py`
- Test: `backend/tests/test_sandbox.py`, `backend/tests/test_provenance.py`

- [ ] 给发布记录增加 `required_dimensions`、`context_dimensions` 和通用 `value_candidates`。
- [ ] 增加 `publish_fact()`，并让 `publish_metric()` 转换到同一内部记录。
- [ ] 对旧数据和旧英文/中文参数保持兼容。
- [ ] 让成功执行生成的 Artifact 保留原始值和可比较候选值。

## Task 3: 实现通用事实匹配与状态聚合

**Files:**
- Modify: `backend/provenance.py`
- Modify: `backend/events.py`
- Modify: `backend/agent.py`
- Test: `backend/tests/test_provenance.py`, `backend/tests/test_agent.py`

- [ ] 增加文本、月份、日期、数值和单位的受控归一化。
- [ ] 新增通用 `fact_evidence`，并将数字证据作为兼容/细分视图。
- [ ] 必要维度参与 exact 判定，辅助维度不再强制出现在句子中。
- [ ] 增加 mixed/partial semantic 状态，避免一处 coarse 拉低全部结论。

## Task 4: 持久化与前端显示

**Files:**
- Modify: `backend/store.py`
- Modify: `frontend/src/lib/turns.ts`
- Modify: `frontend/src/components/ChatPanel.tsx`
- Modify: `frontend/src/components/ProvenancePanel.tsx`
- Modify: `frontend/src/lib/api.ts`
- Test: `frontend/src/lib/turns.test.mjs`

- [ ] 保存/读取 `fact_evidence` 和新 Artifact 语义字段。
- [ ] 前端显示分类值和数字值的独立状态。
- [ ] 显示“部分语义已确认”，兼容旧事件和旧数据库。

## Task 5: 跨领域验收与完整验证

**Files:**
- Modify: `backend/tests/test_provenance.py`
- Modify: `backend/tests/test_server.py`
- Modify: `docs/开发进度.md`

- [ ] 用人事/设备类 DataFrame 验证非销售事实。
- [ ] 验证相同数字但不同事实不会互相复用。
- [ ] 运行完整后端测试、前端测试、生产构建和 `git diff --check`。
- [ ] 更新开发记录，写明实际测试结果和已知边界。
