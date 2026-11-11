// deriveTurns 的单元测试 —— 纯函数，零浏览器。
//
// 为什么值得单独测：字段映射（`unverified_minor` → `unverifiedMinor` 这类）
// 是**最容易静默写错**的地方 —— 写错了类型检查不会报，界面上只是少显示一块，
// 而没人会立刻发现。

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { answerStatus, deriveTurns, emptyTurn, semanticStatusLabel } from './turns.ts'

const answerEvent = (extra) => ({
  seq: 1,
  type: 'answer',
  text: '占比 10.11%',
  ...extra,
})

test('answer 事件上的代入字段映射到轮次', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '哪个月最好' },
    answerEvent({
      substituted_count: 3,
      bare_numbers: ['9.7'],
      placeholder_errors: ['{{x}} → NameError'],
    }),
  ])
  assert.equal(turns[0].substitutedCount, 3)
  assert.deepEqual(turns[0].bareNumbers, ['9.7'])
  assert.deepEqual(turns[0].placeholderErrors, ['{{x}} → NameError'])
})

test('answer 事件上的数字级证据映射到轮次', () => {
  const turns = deriveTurns([{ seq: 1, type: 'question', text: '问题' }, {
    seq: 2,
    type: 'answer',
    text: '总额 30 元，增长 8.3%。',
    numeric_evidence: [
      { text: '30', status: 'computed', artifact_ids: ['artifact_1'] },
      { text: '8.3%', status: 'model_stated', artifact_ids: [] },
    ],
  }])
  assert.deepEqual(turns[0].numericEvidence, [
    { text: '30', status: 'computed', artifact_ids: ['artifact_1'] },
    { text: '8.3%', status: 'model_stated', artifact_ids: [] },
  ])
})

test('answer 事件上的非数字事实证据映射到轮次', () => {
  const factEvidence = [
    {
      text: 'R&D',
      status: 'computed_exact',
      artifact_ids: ['artifact_department'],
      fact_id: 'largest_department',
      fact_type: 'category',
      label: 'Department with most employees',
    },
  ]
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: 'Which department has the most employees?' },
    answerEvent({ fact_evidence: factEvidence }),
  ])

  assert.deepEqual(turns[0].factEvidence, factEvidence)
})

test('answer 事件上的 claim ID 映射到对应轮次', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '第一轮' },
    answerEvent({ claims: [{ id: 'claim-a' }] }),
    { seq: 3, type: 'question', text: '第二轮' },
    answerEvent({ claims: [{ id: 'claim-b' }, { id: 42 }, { text: '无 ID' }] }),
  ])

  assert.deepEqual(turns.map((turn) => turn.claimIds), [['claim-a'], ['claim-b']])
})

test('本轮按事件顺序收集并去重图表 ID', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '画图' },
    { seq: 2, type: 'observation', chart_id: 'chart-a' },
    { seq: 3, type: 'observation', chart_id: 'chart-a' },
    { seq: 4, type: 'observation', chart_id: 'chart-b' },
    { seq: 5, type: 'answer', text: '完成' },
  ])

  assert.deepEqual(turns[0].chartIds, ['chart-a', 'chart-b'])
})

test('旧事件没有 chart_id 时图表 ID 为空', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '回答' },
    { seq: 2, type: 'answer', text: '完成' },
  ])

  assert.deepEqual(turns[0].chartIds, [])
})

test('老数据没有这些字段时退化成空，不崩', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: 'q' },
    answerEvent({}),
  ])
  assert.equal(turns[0].substitutedCount, 0)
  assert.deepEqual(turns[0].bareNumbers, [])
  assert.deepEqual(turns[0].placeholderErrors, [])
  assert.equal(turns[0].recoveryLimited, false)
  assert.deepEqual(turns[0].factEvidence, [])
})

test('连续工具错误提前收尾字段映射到轮次', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: '哪个月最好' },
    answerEvent({ recovery_limited: true }),
  ])
  assert.equal(turns[0].recoveryLimited, true)
})

// ── 显示状态判定 ──────────────────────────────────────────
//
// 抽成纯函数就是为了这几条能测 —— 判断写在 JSX 里时根本测不了，
// 而 I-2 那个回归（老会话的琥珀警告整条消失）正是这么漏出去的。

test('完全代入 → substituted', () => {
  assert.equal(answerStatus({ ...emptyTurn('q'), substitutedCount: 3 }), 'substituted')
})

test('有裸数字或取值失败 → degraded', () => {
  assert.equal(
    answerStatus({ ...emptyTurn('q'), substitutedCount: 3, bareNumbers: ['9.7'] }),
    'degraded',
  )
  assert.equal(
    answerStatus({ ...emptyTurn('q'), placeholderErrors: ['{{x}} → NameError'] }),
    'degraded',
  )
})

test('★ 老数据：没有代入字段但 unverified 非空 → legacy，琥珀条不能消失', () => {
  // 本功能上线前落库的 answer 事件没有 substituted_count / bare_numbers /
  // placeholder_errors，但 unverified 是有值的。「这条结论有几个数字要复核」
  // 是产品的核心信号，不能在存量数据上静默消失。
  const t = { ...emptyTurn('q'), unverified: ['114.5', '0.2', '7.3'], verifiedCount: 32 }
  assert.equal(answerStatus(t), 'legacy')
})

test('老数据且 unverified 为空 → none（不显示任何状态条）', () => {
  assert.equal(answerStatus({ ...emptyTurn('q'), verifiedCount: 32 }), 'none')
})

test('语义聚合状态展示“部分语义已确认”', () => {
  assert.equal(
    semanticStatusLabel('computed_partial'),
    '部分关键事实已确认，建议检查其余内容',
  )
})

test('什么都没有 → none', () => {
  assert.equal(answerStatus(emptyTurn('q')), 'none')
})
