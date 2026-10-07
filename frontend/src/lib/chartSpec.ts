import type { ChartSpec } from './api'
import type { EChartsOption } from 'echarts'

export interface ChartTheme {
  surface: string
  fg: string
  fgStrong: string
  fgMuted: string
  line: string
  lineStrong: string
}

const CHART_TYPES = new Set(['bar', 'line', 'scatter', 'pie'])

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

function isSeriesValue(value: unknown, chartType: ChartSpec['chart_type']): boolean {
  if (chartType === 'scatter') {
    return (
      Array.isArray(value)
      && value.length === 2
      && isFiniteNumber(value[0])
      && isFiniteNumber(value[1])
    )
  }
  return isFiniteNumber(value)
}

export function isChartSpec(value: unknown): value is ChartSpec {
  if (!value || typeof value !== 'object') return false
  const candidate = value as Record<string, unknown>
  if (candidate.schema_version !== 1) return false
  if (typeof candidate.title !== 'string') return false
  if (typeof candidate.chart_type !== 'string' || !CHART_TYPES.has(candidate.chart_type)) {
    return false
  }
  const categories = candidate.categories
  if (!Array.isArray(categories) || categories.length === 0) return false
  if (!categories.every((item) => (
    item === null || typeof item === 'string' || isFiniteNumber(item)
  ))) return false
  const seriesList = candidate.series
  if (!Array.isArray(seriesList) || seriesList.length === 0) return false

  return seriesList.every((item) => {
    if (!item || typeof item !== 'object') return false
    const series = item as Record<string, unknown>
    if (typeof series.name !== 'string' || !series.name.trim()) return false
    if (!Array.isArray(series.data) || series.data.length !== categories.length) {
      return false
    }
    return series.data.every((point) => isSeriesValue(point, candidate.chart_type as ChartSpec['chart_type']))
  })
}

export function chartTableRows(spec: ChartSpec): Array<Record<string, unknown>> {
  return spec.categories.map((category, index) => {
    const row: Record<string, unknown> = { category }
    for (const series of spec.series) {
      row[series.name] = series.data[index]
    }
    return row
  })
}

export function uniqueChartIds(ids: unknown[]): string[] {
  const result: string[] = []
  for (const id of ids) {
    if (typeof id === 'string' && id && !result.includes(id)) result.push(id)
  }
  return result
}

/**
 * 把后端规格转换成 ECharts option。
 *
 * 这是一个纯适配层：图表和数据表都只能使用同一份 `ChartSpec`，
 * 避免出现“图画的是一组数字、表展示的是另一组数字”的分叉。
 */
export function buildChartOption(
  spec: ChartSpec,
  colors: string[] = [],
  theme: Partial<ChartTheme> = {},
): EChartsOption {
  const palette = colors.filter(Boolean)
  const resolvedTheme: ChartTheme = {
    surface: theme.surface ?? 'var(--surface)',
    fg: theme.fg ?? 'var(--fg)',
    fgStrong: theme.fgStrong ?? 'var(--fg-strong)',
    fgMuted: theme.fgMuted ?? 'var(--fg-muted)',
    line: theme.line ?? 'var(--line)',
    lineStrong: theme.lineStrong ?? 'var(--line-strong)',
  }
  const axisBase = {
    axisLine: { lineStyle: { color: resolvedTheme.lineStrong } },
    axisLabel: { color: resolvedTheme.fgMuted },
    splitLine: { lineStyle: { color: resolvedTheme.line } },
  }

  if (spec.chart_type === 'pie') {
    return {
      color: palette,
      title: { text: spec.title, left: 'center', textStyle: { color: resolvedTheme.fgStrong } },
      tooltip: {
        trigger: 'item',
        valueFormatter: (value) => `${value}${spec.unit ? ` ${spec.unit}` : ''}`,
      },
      legend: { type: 'scroll', bottom: 0, textStyle: { color: resolvedTheme.fgMuted } },
      series: spec.series.map((series) => ({
        type: 'pie',
        name: series.name,
        radius: ['35%', '68%'],
        avoidLabelOverlap: true,
        itemStyle: { borderColor: resolvedTheme.surface, borderWidth: 2 },
        label: { color: resolvedTheme.fg },
        data: spec.categories.map((category, index) => ({
          name: category == null ? '' : String(category),
          value: series.data[index],
        })),
      })),
    }
  }

  if (spec.chart_type === 'scatter') {
    return {
      color: palette,
      title: { text: spec.title, left: 'center', textStyle: { color: resolvedTheme.fgStrong } },
      tooltip: {
        trigger: 'item',
        valueFormatter: (value) => `${Array.isArray(value) ? value.join(', ') : value}${spec.unit ? ` ${spec.unit}` : ''}`,
      },
      legend: spec.series.length > 1
        ? { type: 'scroll', bottom: 0, textStyle: { color: resolvedTheme.fgMuted } }
        : undefined,
      xAxis: {
        type: 'value',
        name: spec.x_axis?.name ?? '',
        nameTextStyle: { color: resolvedTheme.fgMuted },
        ...axisBase,
      },
      yAxis: {
        type: 'value',
        name: spec.y_axis?.name ?? '',
        nameTextStyle: { color: resolvedTheme.fgMuted },
        ...axisBase,
      },
      series: spec.series.map((series) => ({
        type: 'scatter',
        name: series.name,
        data: series.data,
        symbolSize: 10,
      })),
    }
  }

  return {
    color: palette,
    title: { text: spec.title, left: 'center', textStyle: { color: resolvedTheme.fgStrong } },
    tooltip: {
      trigger: 'axis',
      valueFormatter: (value) => `${value}${spec.unit ? ` ${spec.unit}` : ''}`,
    },
    legend: spec.series.length > 1
      ? { type: 'scroll', bottom: 0, textStyle: { color: resolvedTheme.fgMuted } }
      : undefined,
    grid: { top: 56, left: 48, right: 24, bottom: spec.series.length > 1 ? 56 : 32, containLabel: true },
    xAxis: {
      type: 'category',
      data: spec.categories.map((category) => category == null ? '' : String(category)),
      name: spec.x_axis?.name ?? '',
      nameTextStyle: { color: resolvedTheme.fgMuted },
      ...axisBase,
    },
    yAxis: {
      type: 'value',
      name: spec.y_axis?.name ?? '',
      nameTextStyle: { color: resolvedTheme.fgMuted },
      ...axisBase,
    },
    dataZoom: spec.categories.length > 12
      ? [
          { type: 'inside', xAxisIndex: 0 },
          { type: 'slider', xAxisIndex: 0, height: 16, bottom: spec.series.length > 1 ? 30 : 8 },
        ]
      : undefined,
    series: spec.series.map((series) => ({
      type: spec.chart_type,
      name: series.name,
      data: series.data,
      emphasis: { focus: 'series' },
    })),
  }
}
