import type { Schema } from './api'

export type PreviewColumnType = 'numeric' | 'text' | 'date' | 'other'

export interface PreviewSummary {
  rowCount: number
  columnCount: number
  missingCells: number
  missingColumns: number
  typeCounts: Record<PreviewColumnType, number>
  quality: 'ready' | 'warning'
}

export interface ColumnOverviewRow {
  label: string
  values: string[]
}

export function classifyColumnType(dtype: string | undefined): PreviewColumnType {
  const value = String(dtype ?? '').toLowerCase()
  if (
    value.includes('int')
    || value.includes('float')
    || value.includes('double')
    || value.includes('decimal')
    || value.includes('number')
  ) return 'numeric'
  if (value.includes('datetime') || value.includes('date') || value.includes('time')) return 'date'
  if (value.includes('object') || value.includes('string') || value.includes('category')) return 'text'
  return 'other'
}

export function formatPreviewValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '空值'
  return String(value)
}

export function buildColumnOverviewRows(schema: Schema): ColumnOverviewRow[] {
  const columns = schema.columns ?? Object.keys(schema.head?.[0] ?? {})
  const rowCount = Number(schema.row_count ?? 0)
  const examples = columns.map((column) => (
    schema.head?.find((row) => row[column] !== null && row[column] !== undefined)?.[column]
  ))
  return [
    {
      label: '类型',
      values: columns.map((column) => {
        const type = classifyColumnType(schema.dtypes?.[column])
        return TYPE_LABELS[type]
      }),
    },
    {
      label: '非空',
      values: columns.map((column) => String(rowCount - Number(schema.missing?.[column] ?? 0))),
    },
    {
      label: '缺失',
      values: columns.map((column) => String(Number(schema.missing?.[column] ?? 0))),
    },
    {
      label: '示例值',
      values: examples.map(formatPreviewValue),
    },
  ]
}

const TYPE_LABELS: Record<PreviewColumnType, string> = {
  numeric: '数值',
  text: '文本',
  date: '日期',
  other: '其他',
}

export function summarizeSchema(schema: Schema): PreviewSummary {
  const columns = schema.columns ?? Object.keys(schema.head?.[0] ?? {})
  const typeCounts: Record<PreviewColumnType, number> = {
    numeric: 0,
    text: 0,
    date: 0,
    other: 0,
  }
  for (const column of columns) {
    typeCounts[classifyColumnType(schema.dtypes?.[column])] += 1
  }

  const missingValues = columns.map((column) => Number(schema.missing?.[column] ?? 0))
  const missingCells = missingValues.reduce((sum, count) => sum + (Number.isFinite(count) ? count : 0), 0)

  return {
    rowCount: schema.row_count,
    columnCount: columns.length,
    missingCells,
    missingColumns: missingValues.filter((count) => count > 0).length,
    typeCounts,
    quality: missingCells > 0 ? 'warning' : 'ready',
  }
}
