# 动态推荐问题 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每次导入新的 CSV 后，新建对话中的推荐问题根据该文件的真实列名和类型生成，不再假设固定的“月份/门店/销售额”。

**Architecture:** 在前端新增纯函数 `buildQuestionSuggestions(schema)`，根据 `Schema.columns`、`dtypes`、`missing` 和 `row_count` 确定性选择日期/分类/数值列，并用通用中文模板生成最多 4 个问题。`App` 将当前数据集 schema 传给 `ChatPanel`，`ChatPanel` 只负责展示和点击，不负责业务推断；没有足够列信息时使用数据质量/结构检查类通用问题。

**Tech Stack:** React、TypeScript、Node 内置测试、现有 Tailwind token。

---

### Task 1: 推荐问题纯逻辑

**Files:**
- Create: `frontend/src/lib/questionSuggestions.ts`
- Create: `frontend/src/lib/questionSuggestions.test.mjs`

- [x] 写测试：订单、成绩等不同 schema 必须引用真实列名，不能出现不存在的固定业务字段。
- [x] 写测试：只有文本列或空 schema 时仍返回不超过 4 个、不重复、可直接提问的问题。
- [x] 运行针对性测试，确认它因生成器尚不存在而失败。
- [x] 实现列分类、列名选择和通用问题模板。
- [x] 为日期+数值列生成折线图问题，为分类+数值列生成柱状图问题，并把绘图推荐放在最多 4 条结果的保留范围内。
- [x] 运行针对性测试，确认通过。

### Task 2: 接入新建对话空状态

**Files:**
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/ChatPanel.tsx`
- Modify: `frontend/scripts/style-guards.test.mjs`

- [x] 给 `ChatPanel` 增加可选 `schema` 属性，并从 `App` 传入当前数据集 schema。
- [x] 删除固定 `EXAMPLES` 常量，空状态改为调用 `buildQuestionSuggestions(schema)`。
- [x] 保留无 schema 时的通用结构问题，避免刷新或历史会话数据尚未加载时空白。
- [x] 增加接线守卫，确保组件使用 schema 生成推荐问题，且不恢复固定“月份/门店/销售额”列表。
- [x] 运行前端测试。

### Task 3: 验证与记录

**Files:**
- Modify: `docs/开发进度.md`
- Modify: `findings.md`
- Modify: `progress.md`

- [x] 运行前端全量测试、生产构建和 `git diff --check`。
- [x] 记录根因、动态生成规则、已知边界和验证结果。
