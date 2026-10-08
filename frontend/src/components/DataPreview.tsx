import {
  AlertTriangle,
  CheckCircle2,
  ChevronRight,
  Columns3,
  Database,
  X,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { Schema } from '../lib/api'
import {
  buildColumnOverviewRows,
  classifyColumnType,
  formatPreviewValue,
  summarizeSchema,
} from '../lib/dataPreview'
import type { PreviewColumnType } from '../lib/dataPreview'

function isNumericColumn(type: PreviewColumnType) {
  return type === 'numeric'
}

function QualityStatus({ missingCells }: { missingCells: number }) {
  if (missingCells === 0) {
    return (
      <span className="inline-flex items-center gap-1 text-ok">
        <CheckCircle2 size={13} aria-hidden />
        可以开始分析
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 text-warn-strong">
      <AlertTriangle size={13} aria-hidden />
      有 {missingCells} 个缺失值，分析时可能需要处理
    </span>
  )
}

function DataDialog({
  name,
  schema,
  onClose,
}: {
  name: string
  schema: Schema
  onClose: () => void
}) {
  const summary = summarizeSchema(schema)
  const columns = schema.columns?.length
    ? schema.columns
    : Object.keys(schema.head?.[0] ?? {})

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKeyDown)
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.body.style.overflow = previousOverflow
    }
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-scrim p-0 sm:items-center sm:p-6"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="data-preview-title"
        className="flex max-h-[92vh] w-full max-w-6xl flex-col overflow-hidden rounded-t-2xl border border-line bg-surface shadow-2xl sm:max-h-[86vh] sm:rounded-2xl"
      >
        <header className="flex shrink-0 items-start gap-3 border-b border-line px-4 py-3.5 sm:px-5">
          <div className="grid size-9 shrink-0 place-items-center rounded-lg bg-info-soft text-info">
            <Database size={17} aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <h2 id="data-preview-title" className="truncate text-sm font-semibold text-fg-strong">
              数据检查
            </h2>
            <p className="mt-0.5 truncate text-xs text-fg-muted">
              {name} · {summary.rowCount} 行 × {summary.columnCount} 列
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭数据检查"
            className="grid size-8 shrink-0 place-items-center rounded-md text-fg-muted transition hover:bg-surface-raised hover:text-fg"
          >
            <X size={17} aria-hidden />
          </button>
        </header>

        <div className="thin-scroll flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4 sm:px-5">
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="rounded-lg border border-line bg-surface-sunken px-3 py-2.5">
              <p className="text-[0.6875rem] text-fg-muted">数据规模</p>
              <p className="mt-1 text-sm font-medium tabular-nums text-fg-strong">
                {summary.rowCount} 行 × {summary.columnCount} 列
              </p>
            </div>
            <div className="rounded-lg border border-line bg-surface-sunken px-3 py-2.5">
              <p className="text-[0.6875rem] text-fg-muted">缺失单元格</p>
              <p className={`mt-1 text-sm font-medium tabular-nums ${summary.missingCells ? 'text-warn-strong' : 'text-ok'}`}>
                {summary.missingCells}
              </p>
            </div>
            <div className="rounded-lg border border-line bg-surface-sunken px-3 py-2.5 sm:col-span-2">
              <p className="text-[0.6875rem] text-fg-muted">数据状态</p>
              <p className="mt-1 text-sm font-medium">
                <QualityStatus missingCells={summary.missingCells} />
              </p>
            </div>
          </div>

          <section className="mt-5" aria-labelledby="column-overview-title">
            <div className="mb-2 flex items-center gap-2">
              <Columns3 size={15} className="text-fg-muted" aria-hidden />
              <h3 id="column-overview-title" className="text-xs font-semibold text-fg-strong">
                列概览
              </h3>
            </div>
            <div className="thin-scroll overflow-x-auto rounded-lg border border-line">
              <table className="w-full min-w-[760px] border-collapse text-xs">
                <thead>
                  <tr className="bg-surface-raised">
                    <th scope="col" className="sticky left-0 z-10 border-b border-r border-line bg-surface-raised px-3 py-2 text-left font-medium text-fg-muted">属性</th>
                    {columns.map((column) => (
                      <th key={column} scope="col" className="max-w-40 border-b border-line px-3 py-2 text-left font-medium text-fg" title={`${column} · ${schema.dtypes?.[column] ?? '未知'}`}>
                        <span className="block max-w-40 truncate">{column}</span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {buildColumnOverviewRows(schema).map((row) => {
                    return (
                      <tr key={row.label} className="border-b border-line-subtle last:border-0 hover:bg-surface-sunken">
                        <th scope="row" className="sticky left-0 z-[1] border-r border-line-subtle bg-surface px-3 py-2 text-left font-medium text-fg-muted">{row.label}</th>
                        {row.values.map((value, index) => (
                          <td key={`${row.label}-${columns[index]}`} className={`max-w-40 truncate px-3 py-2 ${row.label === '缺失' && value !== '0' ? 'font-medium text-warn-strong' : 'text-fg-muted'}`} title={value}>{value}</td>
                        ))}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="mt-5 flex min-h-[20rem] flex-1 flex-col" aria-labelledby="sample-data-title">
            <div className="mb-2 flex items-center gap-2">
              <Database size={15} className="text-fg-muted" aria-hidden />
              <h3 id="sample-data-title" className="text-xs font-semibold text-fg-strong">
                数据样例
              </h3>
              <span className="text-[0.6875rem] text-fg-subtle">前 {schema.head?.length ?? 0} 行 / 共 {summary.rowCount} 行</span>
            </div>
            <div className="thin-scroll min-h-[16rem] flex-1 overflow-auto rounded-lg border border-line">
              <table className="min-w-full border-collapse text-xs">
                <thead>
                  <tr>
                    <th scope="col" className="sticky left-0 top-0 z-20 border-b border-r border-line bg-surface-raised px-2.5 py-2 text-right font-medium text-fg-subtle">#</th>
                    {columns.map((column) => (
                      <th
                        key={column}
                        scope="col"
                        className="sticky top-0 z-10 whitespace-nowrap border-b border-line bg-surface-raised px-2.5 py-2 text-left font-medium text-fg"
                        title={`类型：${schema.dtypes?.[column] ?? '未知'}，缺失 ${schema.missing?.[column] ?? 0} 个`}
                      >
                        {column}
                        {schema.missing?.[column] ? <span className="ml-1 text-warn" aria-label={`缺失 ${schema.missing[column]} 个`}>•</span> : null}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(schema.head ?? []).map((row, index) => (
                    <tr key={index} className="border-b border-line-subtle last:border-0 hover:bg-surface-sunken">
                      <td className="sticky left-0 border-r border-line-subtle bg-surface px-2.5 py-2 text-right tabular-nums text-fg-subtle">{index + 1}</td>
                      {columns.map((column) => {
                        const value = formatPreviewValue(row[column])
                        const type = classifyColumnType(schema.dtypes?.[column])
                        const empty = value === '空值'
                        return (
                          <td
                            key={column}
                            className={`max-w-64 whitespace-nowrap px-2.5 py-2 ${isNumericColumn(type) ? 'text-right tabular-nums' : 'text-left'} ${empty ? 'italic text-fg-subtle' : 'text-fg'}`}
                            title={value}
                          >
                            {value}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-[0.6875rem] text-fg-subtle">
              带 <span className="text-warn">•</span> 的列存在缺失值；当前展示前 {schema.head?.length ?? 0} 行，完整数据仍用于 Agent 分析。
            </p>
          </section>
        </div>
      </section>
    </div>
  )
}

/**
 * 数据预览：底部只显示摘要，详细检查在弹窗中完成，避免挤占对话区。
 */
export default function DataPreview({
  name = '当前数据',
  schema,
}: {
  name?: string
  schema: Schema
}) {
  const [dialogOpen, setDialogOpen] = useState(false)
  const summary = useMemo(() => summarizeSchema(schema), [schema])

  if (!schema.head?.length && !schema.columns?.length) return null

  return (
    <>
      <section className="shrink-0 border-t border-line bg-surface" aria-label="数据摘要">
        <div className="flex min-h-12 items-center gap-3 px-4 py-2.5 sm:px-5">
          <div className="grid size-7 shrink-0 place-items-center rounded-md bg-surface-raised text-fg-muted">
            <Database size={14} aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
              <span className="max-w-40 truncate font-medium text-fg-strong" title={name}>{name}</span>
              <span className="text-fg-subtle">·</span>
              <span className="tabular-nums text-fg-muted">{summary.rowCount} 行 × {summary.columnCount} 列</span>
              <span className="hidden text-fg-subtle sm:inline">·</span>
              <span className={summary.missingCells ? 'text-warn-strong' : 'text-ok'}>
                {summary.missingCells ? `${summary.missingCells} 个缺失值` : '数据完整'}
              </span>
            </div>
            <div className="mt-0.5 hidden items-center gap-1.5 text-[0.6875rem] text-fg-subtle sm:flex">
              <span>数值 {summary.typeCounts.numeric}</span>
              <span>·</span>
              <span>文本 {summary.typeCounts.text}</span>
              <span>·</span>
              <span>日期 {summary.typeCounts.date}</span>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setDialogOpen(true)}
            className="inline-flex min-h-8 shrink-0 items-center gap-1 rounded-md border border-line-strong px-2.5 text-xs text-fg transition hover:border-line-hover hover:bg-surface-sunken"
          >
            查看数据详情
            <ChevronRight size={13} aria-hidden />
          </button>
        </div>
      </section>
      {dialogOpen && <DataDialog name={name} schema={schema} onClose={() => setDialogOpen(false)} />}
    </>
  )
}
