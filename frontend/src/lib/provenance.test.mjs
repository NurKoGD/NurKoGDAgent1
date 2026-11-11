import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  artifactsForEvidence,
  claimStatusLabel,
  evidenceDisplayStatus,
  evidenceStatusLabel,
  mergeEvidence,
  selectProvenanceClaims,
} from './provenance.ts'

test('当前轮有 claim ID 时只返回当前轮结论', () => {
  const claims = [
    { id: 'claim-a', text: '第一轮结论', evidence: ['artifact-a'] },
    { id: 'claim-b', text: '第二轮结论', evidence: ['artifact-b'] },
  ]

  assert.deepEqual(
    selectProvenanceClaims(claims, ['claim-b'], ['artifact-b']),
    [claims[1]],
  )
})

test('旧事件没有 claim ID 时按当前轮 artifact 兜底筛选', () => {
  const claims = [
    { id: 'claim-a', text: '第一轮结论', evidence: ['artifact-a'] },
    { id: 'claim-b', text: '第二轮结论', fact_evidence: [
      { text: '第二轮事实', artifact_ids: ['artifact-b'] },
    ] },
  ]

  assert.deepEqual(
    selectProvenanceClaims(claims, [], ['artifact-b']),
    [claims[1]],
  )
})

test('旧会话通过 claim_evidence 关系表按 artifact 兜底筛选', () => {
  const claims = [
    { id: 'claim-a', text: '第一轮结论' },
    { id: 'claim-b', text: '第二轮结论' },
  ]

  assert.deepEqual(
    selectProvenanceClaims(
      claims,
      [],
      ['artifact-b'],
      [{ claim_id: 'claim-b', artifact_id: 'artifact-b' }],
    ),
    [claims[1]],
  )
})

test('没有任何定位信息时不返回全会话 claims', () => {
  const claims = [{ id: 'claim-a', text: '结论' }]
  assert.deepEqual(selectProvenanceClaims(claims), [])
})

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
  assert.equal(evidenceStatusLabel('computed_exact'), '代码算出，且含义与这条事实对应')
  assert.equal(evidenceStatusLabel('computed_partial'), '只有部分内容已确认，建议检查其余事实')
  assert.equal(
    evidenceStatusLabel('computed_coarse'),
    '找到代码结果，但它与这条结论的对应关系待核对',
  )
  assert.equal(evidenceStatusLabel('computed'), '找到代码结果，但它与这条结论的对应关系待核对')
  assert.equal(evidenceDisplayStatus('computed'), 'computed_coarse')
  assert.equal(evidenceDisplayStatus('computed_exact'), 'computed_exact')
  assert.equal(evidenceStatusLabel('model_stated'), '未找到对应代码结果，建议核对')
  assert.equal(evidenceStatusLabel('unverified'), '未找到对应代码结果，建议核对')
  assert.equal(evidenceStatusLabel('semantic_mismatch'), '与代码记录的事实不一致，建议核对')
  assert.equal(evidenceStatusLabel('future_status'), '状态待确认')
})

test('结论整体状态与单项证据状态分别说明覆盖情况和下一步', () => {
  assert.equal(
    claimStatusLabel('computed_exact'),
    '本条结论中的关键事实都找到了对应的代码结果',
  )
  assert.equal(
    claimStatusLabel('computed_partial'),
    '本条结论只有部分关键事实找到代码结果，建议检查其余内容',
  )
  assert.equal(
    claimStatusLabel('computed_coarse'),
    '找到代码结果，但它与本条结论的对应关系待核对',
  )
  assert.equal(
    claimStatusLabel('semantic_mismatch'),
    '代码记录与本条结论不一致，建议核对',
  )
  assert.equal(
    claimStatusLabel('unverified'),
    '未找到本条结论对应的代码结果，建议复核',
  )
})
