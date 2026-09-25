import { ChevronDown, Table } from 'lucide-react'
import { useState } from 'react'
import type { Schema } from '../lib/api'

/**
 * 数据预览：让用户确认"传上来的确实是这份数据"。
 *
 * 默认收起 —— 它只是确认用的，不该占掉对话区一大块地方。
 * 需要时点开看一眼。
 */
export default function DataPreview({ schema }: { schema: Schema }) {
  const [open, setOpen] = useState(false)

  if (!schema.head?.length) return null
  const cols = Object.keys(schema.head[0])

  return (
    <section className="shrink-0 border-t border-slate-200 bg-white">
      <button
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-4 py-2 text-left transition hover:bg-slate-50"
      >
        <Table size={13} className="text-slate-400" aria-hidden />
        <span className="text-xs text-slate-600">数据预览</span>
        <span className="text-xs text-slate-400">
          {schema.row_count} 行 × {cols.length} 列
        </span>
        <ChevronDown
          size={14}
          className={`ml-auto text-slate-400 transition-transform ${open ? '' : '-rotate-90'}`}
          aria-hidden
        />
      </button>

      {open && (
        <div className="thin-scroll max-h-60 overflow-auto border-t border-slate-100 px-4 py-3">
          <table className="border-collapse text-xs">
            <thead>
              <tr>
                {cols.map((c) => (
                  <th
                    key={c}
                    scope="col"
                    title={`类型：${schema.dtypes[c] ?? '未知'}${
                      schema.missing[c] ? `，缺失 ${schema.missing[c]} 个` : ''
                    }`}
                    className="sticky top-0 whitespace-nowrap border border-slate-200 bg-slate-100 px-2 py-1.5 text-left font-medium text-slate-700"
                  >
                    {c}
                    {schema.missing[c] ? (
                      <span className="ml-1 text-amber-600" title={`缺失 ${schema.missing[c]} 个`}>
                        •
                      </span>
                    ) : null}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {schema.head.map((row, i) => (
                <tr key={i} className="hover:bg-slate-50">
                  {cols.map((c) => (
                    <td key={c} className="whitespace-nowrap border border-slate-200 px-2 py-1 text-slate-700">
                      {String(row[c] ?? '')}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-[11px] text-slate-400">
            带 <span className="text-amber-600">•</span> 的列有缺失值，鼠标悬停列名可看详情
          </p>
        </div>
      )}
    </section>
  )
}
