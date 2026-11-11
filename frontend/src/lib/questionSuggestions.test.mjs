import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildQuestionSuggestions } from './questionSuggestions.ts'

function schema(columns, dtypes) {
  return {
    columns,
    dtypes,
    row_count: 120,
    missing: Object.fromEntries(columns.map((column) => [column, 0])),
    head: [],
  }
}

test('订单数据的推荐问题引用真实列名，不假设月份门店销售额', () => {
  const suggestions = buildQuestionSuggestions(schema(
    ['交易日期', '商品类别', '实收金额', '订单号'],
    {
      交易日期: 'object',
      商品类别: 'object',
      实收金额: 'float64',
      订单号: 'int64',
    },
  ))

  assert.equal(suggestions.length, 4)
  assert.equal(new Set(suggestions).size, suggestions.length)
  assert.ok(suggestions.some((question) => question.includes('交易日期')))
  assert.ok(suggestions.some((question) => question.includes('商品类别')))
  assert.ok(suggestions.some((question) => question.includes('实收金额')))
  assert.ok(suggestions.some((question) => question.includes('折线图')))
  assert.ok(suggestions.some((question) => question.includes('柱状图')))
  assert.ok(!suggestions.join('\n').includes('门店'))
  assert.ok(!suggestions.join('\n').includes('销售额'))
  assert.ok(!suggestions.join('\n').includes('月份'))
})

test('成绩数据会随 schema 改变推荐问题，而不是复用订单字段', () => {
  const suggestions = buildQuestionSuggestions(schema(
    ['班级', '学生姓名', '数学成绩', '英语成绩'],
    {
      班级: 'object',
      学生姓名: 'object',
      数学成绩: 'float64',
      英语成绩: 'float64',
    },
  ))

  assert.ok(suggestions.some((question) => question.includes('班级')))
  assert.ok(suggestions.some((question) => question.includes('数学成绩')))
  assert.ok(suggestions.some((question) => question.includes('英语成绩')))
  assert.ok(!suggestions.join('\n').includes('实收金额'))
  assert.ok(!suggestions.join('\n').includes('商品类别'))
})

test('有日期和数值列时，推荐问题包含贴合字段的折线图请求', () => {
  const suggestions = buildQuestionSuggestions(schema(
    ['采样日期', '温度', '湿度'],
    {
      采样日期: 'object',
      温度: 'float64',
      湿度: 'float64',
    },
  ))

  assert.ok(
    suggestions.some((question) =>
      question.includes('折线图') && question.includes('采样日期') && question.includes('温度'),
    ),
  )
})

test('没有日期但有分类和数值列时，推荐问题包含贴合字段的柱状图请求', () => {
  const suggestions = buildQuestionSuggestions(schema(
    ['区域', '用电量'],
    {
      区域: 'object',
      用电量: 'float64',
    },
  ))

  assert.ok(
    suggestions.some((question) =>
      question.includes('柱状图') && question.includes('区域') && question.includes('用电量'),
    ),
  )
})

test('只有文本列或缺少 schema 时也能生成有限且不重复的通用问题', () => {
  for (const input of [
    schema(['姓名', '部门', '状态'], {
      姓名: 'object',
      部门: 'object',
      状态: 'object',
    }),
    undefined,
  ]) {
    const suggestions = buildQuestionSuggestions(input)
    assert.ok(suggestions.length > 0)
    assert.ok(suggestions.length <= 4)
    assert.equal(new Set(suggestions).size, suggestions.length)
    assert.ok(suggestions.every((question) => question.trim().length > 0))
  }
})
