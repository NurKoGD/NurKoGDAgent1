import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  buildChartOption,
  chartTableRows,
  isChartSpec,
  uniqueChartIds,
} from './chartSpec.ts'

const spec = {
  schema_version: 1,
  chart_type: 'bar',
  title: '金额',
  categories: ['甲', '乙'],
  series: [
    { name: '金额', data: [10, 20] },
    { name: '成本', data: [4, 8] },
  ],
  unit: '元',
}

test('isChartSpec accepts the normalized chart contract', () => {
  assert.equal(isChartSpec(spec), true)
})

test('isChartSpec rejects malformed series lengths', () => {
  assert.equal(isChartSpec({
    ...spec,
    series: [{ name: '金额', data: [10] }],
  }), false)
})

test('chartTableRows uses the same categories and series values', () => {
  assert.deepEqual(chartTableRows(spec), [
    { category: '甲', 金额: 10, 成本: 4 },
    { category: '乙', 金额: 20, 成本: 8 },
  ])
})

test('uniqueChartIds removes empty and repeated IDs while preserving order', () => {
  assert.deepEqual(uniqueChartIds(['a', '', 'a', null, 'b', 'b']), ['a', 'b'])
})

test('buildChartOption uses the same categories and series values', () => {
  const option = buildChartOption(spec, ['#111111', '#222222'])

  assert.deepEqual(option.xAxis.data, ['甲', '乙'])
  assert.deepEqual(option.series.map((series) => ({
    name: series.name,
    data: series.data,
  })), [
    { name: '金额', data: [10, 20] },
    { name: '成本', data: [4, 8] },
  ])
})

test('buildChartOption converts pie values to named slices', () => {
  const option = buildChartOption({
    ...spec,
    chart_type: 'pie',
    series: [{ name: '金额', data: [10, 20] }],
  }, ['#111111'])

  assert.deepEqual(option.series[0].data, [
    { name: '甲', value: 10 },
    { name: '乙', value: 20 },
  ])
})
