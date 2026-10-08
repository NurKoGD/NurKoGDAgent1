# 溯源展示降噪与语义优先 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or subagent-driven-development) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复答案下方溯源把普通 Python 中间数字误标成“代码计算”的问题，让结构化事实优先、普通产物降级并统一展示。

**Architecture:** 保持后端旧状态和持久化协议兼容，在 `annotate_answer_numbers()` 中对普通 Artifact 做安全的噪声过滤并禁止其获得语义精确状态；前端用一个统一的展示映射将旧 `computed` 状态显示为待确认。结构化事实证据继续走现有维度/标签校验路径。

**Tech Stack:** Python、pytest、React/TypeScript、Node test runner、Vite。

---

### Task 1: 固化普通产物与结构化事实的回归测试

**Files:**
- Modify: `backend/tests/test_provenance.py`
- Modify: `frontend/src/lib/provenance.test.mjs`

- [x] **Step 1: 添加后端失败测试**

覆盖三种行为：普通产物的小整数被过滤；普通产物金额/百分比不变成 `computed_exact`；结构化 fact 仍可精确标注。

- [x] **Step 2: 运行后端定向测试确认失败**

Run: `python -m pytest backend/tests/test_provenance.py -q`

Expected: 新增断言失败，现状会保留小整数或把普通产物状态记为 `computed`。

- [x] **Step 3: 添加前端失败测试**

验证 `computed` 的用户文案和语义颜色映射都按“计算得到，语义待确认”处理。

- [x] **Step 4: 运行前端定向测试确认失败**

Run: `Push-Location frontend; node --test src/lib/provenance.test.mjs; Pop-Location`

Expected: 现状文案仍是“代码执行产生了这个值，业务含义未单独确认”。

### Task 2: 实现后端普通 Artifact 降级与降噪

**Files:**
- Modify: `backend/provenance.py:446-518`

- [x] **Step 1: 增加答案上下文单位识别辅助函数**

识别 `%` 和常用业务单位，只用于判断小整数是否有业务上下文，不改变原始数字解析。

- [x] **Step 2: 在 `annotate_answer_numbers()` 中区分结构化 Artifact**

普通 Artifact 的匹配状态最多为 `computed_coarse`/兼容 `computed`；只有 `metric_id`/`fact_id` Artifact 才进入已有精确语义匹配。

- [x] **Step 3: 过滤明确标记为中间值/步骤/索引等低信号语境的小整数**

仅对无结构化 ID、无单位、无百分比、绝对值不大于 100，且答案明确称为中间值/步骤/索引等低信号语境的普通产物数字跳过输出；保留普通无单位结果、金额、百分比和带业务单位数字。

- [x] **Step 4: 运行后端定向测试并修复回归**

Run: `python -m pytest backend/tests/test_provenance.py -q`

Expected: 全部通过，旧的日期、Markdown 序号、精确/粗粒度语义测试保持通过。

### Task 3: 统一前端证据文案与颜色

**Files:**
- Modify: `frontend/src/lib/provenance.ts`
- Modify: `frontend/src/lib/provenance.test.mjs`
- Modify: `frontend/src/components/ChatPanel.tsx`
- Modify: `frontend/src/components/ProvenancePanel.tsx`

- [x] **Step 1: 导出兼容展示状态函数**

新增纯函数，将 `computed` 映射为 `computed_coarse`，供答案区和右侧面板共同使用；保留原始后端状态。

- [x] **Step 2: 替换答案区硬编码状态判断**

`computed` 使用信息色和“计算得到，语义待确认”，不再使用绿色“代码计算”。

- [x] **Step 3: 替换右侧面板文案入口**

右侧面板使用同一展示映射，避免两个区域对同一旧状态给出不同解释。

- [x] **Step 4: 运行前端测试与构建**

Run: `Push-Location frontend; npm test; npm run build; Pop-Location`

Expected: 测试和构建退出码为 0。

### Task 4: 更新项目记录并完成验证

**Files:**
- Modify: `docs/开发进度.md`

- [x] **Step 1: 记录根因、规则与测试结果**

补充本次截图差异的原因：普通 Python 数字反查只能证明数值出现过，结构化 fact 才能确认业务语义。

- [x] **Step 2: 运行全量验证**

Run: `python -m pytest -q`; `git diff --check`

Expected: 全量测试通过且无空白错误；保留工作区原有未提交改动，不执行回滚或清理。

- [x] **Step 3: 检查工作区变更**

Run: `git status --short`

确认只增加本任务需要的文档、测试和实现改动，临时 PNG 与既有图表意图改动不删除。
