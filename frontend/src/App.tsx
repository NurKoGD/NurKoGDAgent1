import { useState } from 'react'
import ChatPanel from './components/ChatPanel'
import DataPreview from './components/DataPreview'
import SessionList from './components/SessionList'
import Uploader from './components/Uploader'
import { createSession, type Schema } from './lib/api'

interface DatasetInfo {
  id: string
  name: string
  schema: Schema
}

export default function App() {
  const [dataset, setDataset] = useState<DatasetInfo | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  // 每新建一个会话就 +1，用来触发左侧列表刷新
  const [refreshKey, setRefreshKey] = useState(0)

  async function handleLoaded(id: string, name: string, schema: Schema) {
    setDataset({ id, name, schema })
    const { session_id } = await createSession(id, name)
    setSessionId(session_id)
    setRefreshKey((k) => k + 1)
  }

  return (
    <div className="flex h-screen flex-col bg-slate-50 text-slate-800">
      <header className="flex h-14 shrink-0 items-center gap-3 border-b bg-white px-5">
        <span className="font-medium">数据分析助手</span>
        {dataset && (
          <span className="text-sm text-slate-500">
            {dataset.name} · {dataset.schema.row_count} 行
          </span>
        )}
        <span className="ml-auto text-xs text-slate-400">
          手写 ReAct Agent · 思考过程全程可见
        </span>
      </header>

      <main className="flex min-h-0 flex-1">
        <SessionList
          currentId={sessionId}
          refreshKey={refreshKey}
          onPick={(s) => setSessionId(s.id)}
        />

        <div className="flex min-w-0 flex-1 flex-col">
          {sessionId ? (
            <ChatPanel key={sessionId} sessionId={sessionId} />
          ) : (
            <Uploader onLoaded={handleLoaded} />
          )}
          {dataset && <DataPreview schema={dataset.schema} />}
        </div>
      </main>
    </div>
  )
}
