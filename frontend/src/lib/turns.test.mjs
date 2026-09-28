// deriveTurns 的单元测试 —— 纯函数，零浏览器。
//
// 为什么值得单独测：字段映射（`unverified_minor` → `unverifiedMinor` 这类）
// 是**最容易静默写错**的地方 —— 写错了类型检查不会报，界面上只是少显示一块，
// 而没人会立刻发现。

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { deriveTurns } from './turns.ts'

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

test('老数据没有这些字段时退化成空，不崩', () => {
  const turns = deriveTurns([
    { seq: 1, type: 'question', text: 'q' },
    answerEvent({}),
  ])
  assert.equal(turns[0].substitutedCount, 0)
  assert.deepEqual(turns[0].bareNumbers, [])
  assert.deepEqual(turns[0].placeholderErrors, [])
})
