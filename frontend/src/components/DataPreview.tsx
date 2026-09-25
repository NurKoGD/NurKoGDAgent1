import type { Schema } from '../lib/api'

/** 数据预览：让用户确认"传上来的确实是这份数据"。 */
export default function DataPreview({ schema }: { schema: Schema }) {
  if (!schema.head?.length) return null
  const cols = Object.keys(schema.head[0])

  return (
    <div className="max-h-52 overflow-auto border-t bg-white px-4 py-3">
      <div className="mb-2 text-xs text-slate-500">
        数据预览 · {schema.row_count} 行 × {cols.length} 列
      </div>
      <table className="border-collapse text-xs">
        <thead>
          <tr>
            {cols.map((c) => (
              <th
                key={c}
                className="whitespace-nowrap border bg-slate-100 px-2 py-1 text-left font-medium"
                title={`类型 ${schema.dtypes[c] ?? ''}`}
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {schema.head.map((row, i) => (
            <tr key={i}>
              {cols.map((c) => (
                <td key={c} className="whitespace-nowrap border px-2 py-1">
                  {String(row[c] ?? '')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
