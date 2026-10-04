# Findings

## 2026-10-04

- 当前 `annotate_answer_numbers()` 只扫描数字，因此“九月”“研发部”“设备03”没有独立事实证据。
- `ArtifactRecord` 只有 `dimensions`，`_metric_is_semantically_exact()` 要求所有维度值出现在句子中，辅助维度如 `排名=1` 会导致不必要的 `computed_coarse`。
- 当前 `publish_metric()` 可以保存字符串 value，但没有通用事实证据出口。
- 新 CSV 通过新 dataset/session/run 隔离；本轮不改变该边界。
- 旧 `numeric_evidence`、`metric_id`、`dimensions` 字段必须继续可读取。
