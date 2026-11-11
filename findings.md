# Findings

## 2026-10-04

- 当前 `annotate_answer_numbers()` 只扫描数字，因此“九月”“研发部”“设备03”没有独立事实证据。
- `ArtifactRecord` 只有 `dimensions`，`_metric_is_semantically_exact()` 要求所有维度值出现在句子中，辅助维度如 `排名=1` 会导致不必要的 `computed_coarse`。
- 当前 `publish_metric()` 可以保存字符串 value，但没有通用事实证据出口。
- 新 CSV 通过新 dataset/session/run 隔离；本轮不改变该边界。
- 旧 `numeric_evidence`、`metric_id`、`dimensions` 字段必须继续可读取。

## 2026-10-08：计算证据侧栏误显示整个会话

- `/api/sessions/{sid}/provenance` 是会话级接口，返回整个会话的 claims/artifacts。
- 用户操作是轮次级的，但 ChatPanel 原先只存 `showEvidence: boolean`，没有把被点击轮次传给侧栏。
- answer 事件已包含每轮 `claims[].id` 与 `evidence_artifact_ids`，可在前端精确关联，无需改后端 API 或数据库。
- 选择顺序：优先按当前 answer 的 claim ID；旧数据缺少 claim ID 时按 Artifact ID 及 `claim_evidence` 关系兜底；无法定位必须返回空列表，不能退回全量会话结果。

## 2026-10-08：数据预览弹窗

- 现有 Schema 已包含列名、dtype、行数、缺失数和前 5 行，不需要新增接口。
- 预览 UI 适合分成底部摘要和模态检查弹窗：摘要服务于快速确认，弹窗服务于详细检查。
- 弹窗必须锁定页面滚动，并支持遮罩/关闭按钮/Escape 三种关闭方式。

## 2026-10-09：列概览必须转置为水平表

- “一个字段一张纵向卡片”会按字段数量线性增加弹窗高度，挤压数据样例表。
- 更适合的结构是“属性为行、字段为列”：字段名在表头横向排列，类型/非空/缺失/示例值各占一行。
- 字段多时只让列概览容器横向滚动，并固定左侧属性列；这样不会牺牲样例数据区域的纵向空间。
- 当前预览后端提供最多 50 行样例，不能把它误解为全量数据浏览；全量查看需要后续分页接口。

## 2026-10-09：新建对话推荐问题不能写死

- 推荐问题原来定义在 `ChatPanel.tsx` 的 `EXAMPLES` 常量中，换 CSV 后仍显示销售场景问题。
- 当前数据集已经有 `Schema`（columns、dtypes、missing、row_count），足以在前端生成第一版确定性推荐，不必为每次新文件额外调用模型。
- 生成器先识别日期、数值和分类列，再填充汇总、分组、统计和数据质量模板；ID/编号类数值列默认排除。
- 推荐问题必须引用 schema 中真实存在的列名；无法识别业务列时只给结构检查类问题，宁可通用也不假设业务含义。
- 切换历史会话时，只有 dataset ID 与 session.dataset_id 一致才向 ChatPanel 传 schema，防止异步加载期间显示上一份 CSV 的字段。
- 推荐问题不能只覆盖文字统计；日期+数值列应提供折线图，分类+数值列应提供柱状图，并且绘图问题必须使用后端图表意图识别器已经支持的词汇。
