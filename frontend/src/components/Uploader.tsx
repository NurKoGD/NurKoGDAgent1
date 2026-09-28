import { FileSpreadsheet, LoaderCircle, TriangleAlert, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { uploadDataset, type Schema } from '../lib/api'

interface Props {
  onLoaded: (datasetId: string, name: string, schema: Schema) => void
}

/** 空状态：还没上传数据。 */
export default function Uploader({ onLoaded }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [fileName, setFileName] = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  async function handle(file: File) {
    setBusy(true)
    setError('')
    setFileName(file.name)
    try {
      const res = await uploadDataset(file)
      onLoaded(res.dataset_id, res.name, res.schema)
    } catch (e) {
      setError(e instanceof Error ? e.message : '上传失败')
      setBusy(false)
    }
    // 成功时不重置 busy —— 组件马上会被卸载，重置反而会闪一下
  }

  // ── 解析中：显示骨架屏，而不是一片空白 ──
  // 规范要求："用稳定的骨架屏 + aria-busy"，不要"白屏等加载"
  if (busy) {
    return (
      <div className="flex h-full items-center justify-center p-8">
        <div className="w-full max-w-md" aria-busy="true" aria-live="polite">
          <div className="mb-4 flex items-center gap-2.5 rounded-lg border border-line bg-surface px-3.5 py-3">
            <LoaderCircle size={16} className="animate-spin text-fg-muted" aria-hidden />
            <span className="min-w-0 flex-1 truncate text-sm text-fg">{fileName}</span>
            <span className="shrink-0 text-xs text-fg-muted">正在解析…</span>
          </div>
          <div className="space-y-2">
            <div className="skeleton h-4 w-1/3 rounded" />
            <div className="skeleton h-24 w-full rounded-lg" />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full items-center justify-center p-6 sm:p-8">
      <div className="w-full max-w-lg">
        <div
          onDragOver={(e) => {
            e.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault()
            setDragging(false)
            const f = e.dataTransfer.files?.[0]
            if (f) void handle(f)
          }}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault()
              inputRef.current?.click()
            }
          }}
          role="button"
          tabIndex={0}
          aria-label="选择或拖入数据文件"
          className={`flex flex-col items-center gap-3 rounded-2xl border-2 border-dashed px-6 py-14 text-center transition ${
            dragging
              ? 'border-emphasis bg-surface-raised'
              : 'border-line-strong bg-surface hover:border-line-hover hover:bg-surface-sunken'
          }`}
        >
          <div className="grid size-12 place-items-center rounded-xl bg-surface-raised">
            <Upload size={22} className="text-fg-muted" aria-hidden />
          </div>
          <div>
            <p className="text-base font-medium text-fg">拖入文件，或点击选择</p>
            <p className="mt-1 text-xs text-fg-muted">支持 CSV、Excel（.xlsx / .xls）</p>
          </div>
          <div className="mt-1 inline-flex items-center gap-1.5 text-xs text-fg-subtle">
            <FileSpreadsheet size={13} aria-hidden />
            数据只在本机处理，不会上传到第三方
          </div>
        </div>

        <input
          ref={inputRef}
          type="file"
          accept=".csv,.xlsx,.xls"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) void handle(f)
            e.target.value = '' // 允许重复选同一个文件
          }}
        />

        {/* 错误要给恢复路径，不能只甩一行红字 */}
        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-xl border border-danger-line bg-danger-soft px-3.5 py-3"
          >
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-danger" aria-hidden />
            <div className="min-w-0">
              <p className="text-sm text-danger-strong">这个文件没能读进来</p>
              <p className="mt-0.5 text-xs break-words text-danger">{error}</p>
              <p className="mt-1.5 text-xs text-danger">
                请确认是 CSV 或 Excel 格式、且第一行是列名，然后重新选择。
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
