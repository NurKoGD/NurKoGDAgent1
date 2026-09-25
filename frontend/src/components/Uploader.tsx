import { useState } from 'react'
import { uploadDataset, type Schema } from '../lib/api'

interface Props {
  onLoaded: (datasetId: string, name: string, schema: Schema) => void
}

/** 空状态：还没上传数据时显示这个。 */
export default function Uploader({ onLoaded }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)

  async function handle(file: File) {
    setBusy(true)
    setError('')
    try {
      const res = await uploadDataset(file)
      onLoaded(res.dataset_id, res.name, res.schema)
    } catch (e) {
      setError(e instanceof Error ? e.message : '上传失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex h-full items-center justify-center p-8">
      <label
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragging(false)
          const f = e.dataTransfer.files?.[0]
          if (f) handle(f)
        }}
        className={`flex w-full max-w-lg cursor-pointer flex-col items-center gap-3 rounded-2xl border-2 border-dashed px-8 py-16 transition ${
          dragging
            ? 'border-slate-900 bg-slate-100'
            : 'border-slate-300 bg-white hover:border-slate-400'
        }`}
      >
        <div className="text-3xl">📊</div>
        <p className="text-lg text-slate-700">
          {busy ? '正在解析…' : '拖入文件，或点击选择'}
        </p>
        <p className="text-sm text-slate-400">支持 CSV / Excel</p>
        <input
          type="file"
          accept=".csv,.xlsx,.xls"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0]
            if (f) handle(f)
          }}
        />
      </label>
      {error && <p className="mt-4 text-sm text-red-600">{error}</p>}
    </div>
  )
}
