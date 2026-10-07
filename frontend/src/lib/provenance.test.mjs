import { test } from 'node:test'
import assert from 'node:assert/strict'
import { artifactsForEvidence, evidenceStatusLabel, mergeEvidence } from './provenance.ts'

test('事实证据和数字证据引用同一 Artifact 时合并为一条', () => {
  const merged = mergeEvidence(
    [{
      text: '59,731.5',
      status: 'computed_exact',
      artifact_ids: ['artifact_sales'],
      fact_id: 'best_month_amount',
      fact_type: 'numeric',
      unit: '元',
      label: '最高月份销售额',
    }],
    [{
      text: '59731.5',
      status: 'computed_coarse',
      artifact_ids: ['artifact_sales'],
      metric_id: 'best_month_amount',
    }],
  )

  assert.equal(merged.length, 1)
  assert.equal(merged[0].status, 'computed_exact')
  assert.equal(merged[0].fact_id, 'best_month_amount')
  assert.equal(merged[0].label, '最高月份销售额')
  assert.equal(merged[0].unit, '元')
  assert.deepEqual(merged[0].artifact_ids, ['artifact_sales'])
})

test('相同数字但 fact ID 不同的事实不会合并', () => {
  const merged = mergeEvidence(
    [
      {
        text: '100',
        status: 'computed_exact',
        artifact_ids: ['artifact_sales'],
        fact_id: 'sales_total',
        fact_type: 'numeric',
        unit: '元',
        label: '销售额',
      },
      {
        text: '100',
        status: 'computed_exact',
        artifact_ids: ['artifact_cost'],
        fact_id: 'cost_total',
        fact_type: 'numeric',
        unit: '元',
        label: '成本',
      },
    ],
    [
      {
        text: '100',
        status: 'computed',
        artifact_ids: ['artifact_sales'],
        metric_id: 'sales_total',
        unit: '元',
      },
      {
        text: '100',
        status: 'computed',
        artifact_ids: ['artifact_cost'],
        metric_id: 'cost_total',
        unit: '元',
      },
    ],
  )

  assert.equal(merged.length, 2)
  assert.deepEqual(merged.map((item) => item.fact_id), ['sales_total', 'cost_total'])
  assert.deepEqual(merged.map((item) => item.artifact_ids), [
    ['artifact_sales'],
    ['artifact_cost'],
  ])
})

test('旧 Claim 缺少证据字段时返回空列表', () => {
  assert.deepEqual(mergeEvidence(), [])
  assert.deepEqual(mergeEvidence(undefined, undefined), [])
})

test('证据保留的 Artifact ID 只关联对应的计算依据', () => {
  const [evidence] = mergeEvidence(
    [{
      text: '2月',
      status: 'computed_exact',
      artifact_ids: ['artifact_month'],
      fact_id: 'best_month',
      fact_type: 'category',
    }],
  )
  const artifacts = [
    { id: 'artifact_month', execution_id: 'execution_1', name: 'best_month' },
    { id: 'artifact_other', execution_id: 'execution_2', name: 'other_result' },
  ]

  assert.deepEqual(artifactsForEvidence(evidence, artifacts), [artifacts[0]])
})

test('内部证据状态转换为用户能看懂的中文', () => {
  assert.equal(evidenceStatusLabel('computed_exact'), '已由代码计算，且与结论对应')
  assert.equal(evidenceStatusLabel('computed_partial'), '部分关键事实已确认')
  assert.equal(
    evidenceStatusLabel('computed_coarse'),
    '已找到代码计算结果，但对应关系尚不明确',
  )
  assert.equal(evidenceStatusLabel('computed'), '代码执行产生了这个值，业务含义未单独确认')
  assert.equal(evidenceStatusLabel('model_stated'), '未找到对应的代码计算证据')
  assert.equal(evidenceStatusLabel('unverified'), '未找到对应的代码计算证据')
  assert.equal(evidenceStatusLabel('semantic_mismatch'), '与已记录的代码事实不一致')
  assert.equal(evidenceStatusLabel('future_status'), '状态待确认')
})
