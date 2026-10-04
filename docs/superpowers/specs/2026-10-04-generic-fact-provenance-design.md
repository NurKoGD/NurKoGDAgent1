# 跨领域 CSV 的通用事实溯源设计

- **日期**：2026-10-04
- **状态**：设计已确认，待进入实现计划
- **适用范围**：销售、人事、库存、设备监控、日志等不同结构和不同业务含义的 CSV/Excel 表格

## 1. 背景与问题

当前项目已经可以记录：

- 代码执行记录；
- 执行产生的数字 Artifact；
- `metric_id`、业务标签、单位、维度、公式和来源列；
- 最终答案中的数字与 Artifact 的关联状态。

但这套模型仍然隐含了“销售额/月度金额”的场景假设，导致换成其他类型的 CSV 后出现三个问题：

1. 非数字结论没有独立证据，例如“研发部”“设备 03”“异常”；
2. 所有维度都被当成必须出现在自然语言中的强条件，导致真实匹配容易降级为 `computed_coarse`；
3. 列名能够参与计算，但列的业务含义、单位和领域解释没有单独记录。

目标不是让模型“猜得更像”，而是让系统明确区分：

```text
代码是否算出了结果
结果是否绑定到当前结论
字段的业务含义是否被确认
```

## 2. 设计目标

### 2.1 必须支持

- 同一套协议支持销售、人事、库存、设备、日志等不同 CSV；
- 支持数字、文本分类、日期、布尔值、排名等事实；
- 一个结论可以同时引用多个事实；
- 换数据集后不能复用旧数据集的 Artifact；
- 保留现有 `publish_metric()` 和旧事件/数据库数据的兼容性；
- 无法确认业务含义时，宁可降级为“待确认”，不能伪装成完全可信。

### 2.2 明确不做

- 不为每一种业务建立独立 Agent；
- 不让模型直接修改或伪造 Artifact；
- 不根据两个相同数字推断它们来自同一业务事实；
- 不在本阶段引入向量数据库或外部知识库；
- 不把“列名猜测”当成业务事实。

## 3. 核心概念

### 3.1 FactRecord

将底层证据从“只面向数字的 Metric”扩展为通用事实。保留现有 Metric 字段作为兼容层，新增通用语义字段：

```text
fact_id          稳定事实标识
fact_type        numeric / category / date / boolean / ranking / text
subject          事实主体，例如“部门”“设备”“销售额”
predicate        关系或计算动作，例如“最大”“计数”“是否异常”
value            事实值，可以是数字、文本、日期或布尔值
unit             可选单位
required_dimensions  用于语义绑定的必要维度
context_dimensions  辅助上下文维度
formula          计算公式或自然语言计算说明
source_columns   来源列
dataset_snapshot_id 数据集版本
execution_id     产生事实的代码执行
```

第一阶段可以在现有 `ArtifactRecord` 上增加字段，不立即重命名数据库表；`metric_id` 作为 `fact_id` 的兼容别名。

### 3.2 DatasetProfile

每个上传的数据集生成一份结构画像：

```text
列名、dtype、缺失率、唯一值数量、样例值
可能的时间列、数值列、分类列、ID 列
可能的单位和角色，以及推断置信度
```

画像是“模型分析提示”，不是不可推翻的事实。推断结果必须带 `inferred` 状态，只有用户确认或代码/配置明确声明后才能标记为 `confirmed`。

### 3.3 ClaimRecord

一个最终结论可以包含多个 Claim，每个 Claim 绑定一个或多个 Fact：

```text
“研发部员工最多” → best_department
“共有 128 人” → best_department_count
```

Claim 只证明证据绑定关系，不自动证明业务解释绝对正确。

## 4. 语义状态

数字级状态继续保留，但增加通用事实级状态：

```text
computed_exact       代码产生，值和必要语义均匹配
computed_coarse      代码产生，但缺少明确语义绑定
computed             代码产生，但没有业务指标/事实声明
model_stated         只有模型陈述，未找到代码事实
semantic_mismatch    找到代码事实，但值/单位/必要维度冲突
schema_inferred      列角色或业务含义由模型推断
schema_confirmed     列角色或业务含义已确认
```

整体 Claim 状态不再被单个 coarse 数字简单覆盖，改为：

```text
全部 exact              → 计算且语义一致
exact + coarse           → 部分语义已确认
全部 coarse              → 计算得到，语义待确认
包含 model_stated        → 含模型直接给出的结果
包含 mismatch            → 计算存在，但语义冲突
```

## 5. 必要维度与辅助维度

当前所有维度都被作为强匹配条件，需拆分为两类：

```python
required_dimensions={
    "月份": "九月",
    "指标": "销售额",
},
context_dimensions={
    "排名": 1,
}
```

语义确认只要求必要维度匹配。辅助维度继续保存到证据面板，但不会因为没有被模型逐字写入答案而降低状态。

例如：

```text
九月卖得最好，销售额为 2374.5 元。
```

可以确认“月份=九月、指标=销售额”，不要求答案必须包含“排名=1”。

## 6. 值归一化

语义匹配增加受控归一化函数：

```text
normalize_number   2,374.50 → 2374.5
normalize_month    09月 / 九月 / 2024-09 → 统一月份表示
normalize_date     日期格式统一
normalize_unit     元、人民币、¥ 等单位别名
normalize_text     空白、大小写和受控别名
```

归一化只用于比较，不覆盖原始值。原始值和归一化值都要保留，便于审计。

## 7. Agent 与工具协议

### 7.1 兼容旧接口

保留：

```python
publish_metric(...)
```

并将其内部转换为通用 FactRecord。

### 7.2 增加通用接口

后续新增：

```python
publish_fact(
    fact_id="best_department",
    fact_type="category",
    subject="部门",
    predicate="员工数量最大",
    value=best_department,
    required_dimensions={"统计对象": "员工"},
    context_dimensions={"排名": 1},
    formula="按部门计数后取最大值",
    source_columns=["员工", "部门"],
)
```

工具描述要求模型：

1. 先实际计算；
2. 对答案主体和关键支持值分别发布事实；
3. 参数名使用固定英文；
4. 不确定列含义时标记为推断或在结论中说明；
5. 最终 Claim 引用对应 `fact_id`。

## 8. 数据集隔离

证据链必须满足：

```text
dataset_id
→ dataset_snapshot/file_hash
→ session_id
→ run_id
→ execution_id
→ fact_id
→ claim_id
```

同一个数字即使在两个 CSV 中相同，也不能跨数据集匹配。

当前系统要求“换 CSV 后创建新数据集、新会话”。后续若支持同一会话切换文件，必须先切换数据集版本并清空当前运行上下文，不能直接替换存储文件。

## 9. 以“哪个月卖得最好”为验收样板

模型应分别发布：

```python
publish_fact(
    fact_id="best_sales_month",
    fact_type="category",
    subject="月份",
    predicate="销售额最高",
    value="九月",
    required_dimensions={"指标": "销售额"},
    context_dimensions={"排名": 1},
    formula="按月份汇总金额后取最大值",
    source_columns=["月份", "金额"],
)

publish_fact(
    fact_id="best_sales_amount",
    fact_type="numeric",
    subject="销售额",
    predicate="最高月份对应值",
    value=2374.5,
    unit="元",
    required_dimensions={"月份": "九月", "指标": "销售额"},
    formula="max(月份销售额汇总)",
    source_columns=["月份", "金额"],
)
```

答案中的“九月”和“2374.5 元”分别绑定两个事实，前端分别展示：

```text
九月 · 计算且语义一致
2374.5 元 · 计算且语义一致
```

如果模型只发布金额事实，则月份应显示为“模型结论，需复核”，不能借用金额事实的相同数字或上下文推断月份已经被代码确认。

## 10. 分阶段实现

### 阶段 A：语义匹配通用化

- 增加非数字值的 Artifact 候选；
- 增加必要维度/辅助维度；
- 增加月份、数字、单位归一化；
- 修改 Claim 聚合状态；
- 不改变数据库主表命名。

### 阶段 B：通用事实发布

- 增加 `publish_fact()`；
- 旧 `publish_metric()` 转换为 FactRecord；
- 增加分类、日期、布尔和排名结果测试；
- 更新工具描述与系统提示词。

### 阶段 C：数据集画像与领域置信度

- 生成 DatasetProfile；
- 记录列角色推断和确认状态；
- 前端证据面板展示“列含义已确认/由模型推断/未知”；
- 领域含义不明确时给出降级说明。

### 阶段 D：端到端验证

- 销售 CSV；
- 人事 CSV；
- 库存 CSV；
- 设备监控 CSV；
- 至少一个列名完全不同的新场景；
- 验证不同数据集的相同数值不会互相复用。

## 11. 验收标准

- 非数字结论可以拥有独立的代码事实；
- “哪个月卖得最好”样板中月份和金额都能达到 `computed_exact`；
- 同一结论中出现 exact/coarse 时显示“部分语义已确认”；
- 新 CSV 的列名和领域变化不会导致旧 Artifact 被复用；
- 缺少必要字段或业务含义不明时，系统明确降级而不是编造单位和领域解释；
- 旧版 `publish_metric()`、旧数据库和旧事件仍可读取；
- 完整后端、前端测试和生产构建通过。

