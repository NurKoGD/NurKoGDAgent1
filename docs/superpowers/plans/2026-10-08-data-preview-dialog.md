# 数据预览检查弹窗 Implementation Plan

> **For agentic workers:** Execute this plan task-by-task with TDD and verify every checkpoint.

**Goal:** 将底部数据预览改造成“紧凑摘要 + 数据检查弹窗”。

**Architecture:** 保留现有 Schema 数据契约，在 DataPreview 内增加摘要计算和弹窗状态；弹窗中的列概览与样例表均由现有 schema.head、dtypes、missing 生成。通过纯函数测试摘要和显示值，通过接线守卫测试弹窗行为。

**Tech Stack:** React、TypeScript、Tailwind token、Node 内置测试。

---

### Task 1: 摘要与显示逻辑

**Files:**
- Modify: `frontend/src/components/DataPreview.tsx`
- Create: `frontend/src/lib/dataPreview.ts`
- Create: `frontend/src/lib/dataPreview.test.mjs`

- [x] 写测试：统计列类型、缺失单元格、缺失值显示和摘要状态。
- [x] 运行测试确认失败。
- [x] 实现纯函数并接入组件。
- [x] 运行测试确认通过。

### Task 2: 弹窗交互与布局

**Files:**
- Modify: `frontend/src/components/DataPreview.tsx`
- Modify: `frontend/scripts/style-guards.test.mjs`

- [x] 增加摘要栏和弹窗状态。
- [x] 增加遮罩、关闭按钮、Escape 关闭、aria 属性和移动端布局。
- [x] 增加接线守卫，确保详情弹窗存在且表格不再直接塞进底栏。
- [x] 将列概览改为“属性为行、字段为列”的水平转置表，列多时只在概览表内部横向滚动。
- [x] 运行前端测试。

### Task 3: 验证与记录

**Files:**
- Modify: `docs/开发进度.md`
- Modify: `progress.md`
- Modify: `findings.md`

- [x] 运行 `npm test`、`npm run build` 和 `git diff --check`。
- [x] 记录设计、实现和已知边界。
