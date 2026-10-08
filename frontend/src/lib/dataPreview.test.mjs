import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  buildColumnOverviewRows,
  classifyColumnType,
  formatPreviewValue,
  summarizeSchema,
} from './dataPreview.ts'

const schema = {
  columns: ['月份', '销售额', '日期', '备注', '状态'],
  dtypes: {
    月份: 'object',
    销售额: 'float64',
    日期: 'datetime64[ns]',
    备注: 'string',
    状态: 'bool',
  },
  row_count: 10,
  missing: {
    月份: 0,
    销售额: 2,
    日期: 0,
    备注: 1,
    状态: 0,
  },
  head: [
    { 月份: '1月', 销售额: 10.5, 日期: '2026-01-01', 备注: null, 状态: true },
  ],
}

test('列类型归类为数值、日期、文本和其他', () => {
  assert.equal(classifyColumnType('float64'), 'numeric')
  assert.equal(classifyColumnType('int64'), 'numeric')
  assert.equal(classifyColumnType('datetime64[ns]'), 'date')
  assert.equal(classifyColumnType('object'), 'text')
  assert.equal(classifyColumnType('string'), 'text')
  assert.equal(classifyColumnType('bool'), 'other')
})

test('摘要统计行列数、缺失单元格和列类型', () => {
  assert.deepEqual(summarizeSchema(schema), {
    rowCount: 10,
    columnCount: 5,
    missingCells: 3,
    missingColumns: 2,
    typeCounts: { numeric: 1, text: 2, date: 1, other: 1 },
    quality: 'warning',
  })
})

test('没有缺失值时摘要状态为 ready', () => {
  assert.equal(
    summarizeSchema({ ...schema, missing: Object.fromEntries(schema.columns.map((c) => [c, 0])) }).quality,
    'ready',
  )
})

test('预览表把空值显示成明确文本，但保留 0 和 false', () => {
  assert.equal(formatPreviewValue(null), '空值')
  assert.equal(formatPreviewValue(undefined), '空值')
  assert.equal(formatPreviewValue(''), '空值')
  assert.equal(formatPreviewValue(0), '0')
  assert.equal(formatPreviewValue(false), 'false')
  assert.equal(formatPreviewValue('很长的文本'), '很长的文本')
})

test('列概览以属性为行、数据列为列，避免逐列纵向占空间', () => {
  const rows = buildColumnOverviewRows(schema)
  assert.deepEqual(rows.map((row) => row.label), ['类型', '非空', '缺失', '示例值'])
  assert.deepEqual(rows[0].values.slice(0, 3), ['文本', '数值', '日期'])
  assert.deepEqual(rows[1].values.slice(0, 3), ['10', '8', '10'])
  assert.deepEqual(rows[2].values.slice(0, 3), ['0', '2', '0'])
})
