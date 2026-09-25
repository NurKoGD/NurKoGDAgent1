import { BarChart3, PanelLeft, X } from 'lucide-react'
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
  const [refreshKey, setRefreshKey] = useState(0)
  // 窄屏时侧栏收起来，不占地方
  const [sidebarOpen, setSidebarOpen] = useState(false)

  async function handleLoaded(id: string, name: string, schema: Schema) {
    setDataset({ id, name, schema })
    const { session_id } = await createSession(id, name)
    setSessionId(session_id)
    setRefreshKey((k) => k + 1)
  }

  function pickSession(id: string) {
    setSessionId(id)
    setSidebarOpen(false) // 窄屏选完就收起，别挡着对话
  }

  return (
    <div className="flex h-screen flex-col bg-slate-50 text-slate-900">
      <header className="flex h-14 shrink-0 items-center gap-2.5 border-b border-slate-200 bg-white px-3 sm:px-5">
        <button
          onClick={() => setSidebarOpen((v) => !v)}
          aria-label={sidebarOpen ? '收起侧栏' : '展开侧栏'}
          aria-expanded={sidebarOpen}
          className="grid size-8 place-items-center rounded-md text-slate-500 transition hover:bg-slate-100 lg:hidden"
        >
          {sidebarOpen ? <X size={17} aria-hidden /> : <PanelLeft size={17} aria-hidden />}
        </button>

        <BarChart3 size={17} className="shrink-0 text-slate-700" aria-hidden />
        <span className="text-sm font-medium whitespace-nowrap">数据分析助手</span>

        {dataset && (
          <span className="min-w-0 truncate text-xs text-slate-500">
            <span className="mx-1.5 text-slate-300">·</span>
            {dataset.name}
            <span className="ml-1.5 tabular-nums">{dataset.schema.row_count} 行</span>
          </span>
        )}

        <span className="ml-auto hidden text-xs text-slate-400 xl:inline">
          手写 ReAct Agent · 思考过程全程可见
        </span>
      </header>

      <main className="flex min-h-0 flex-1">
        {/* 宽屏：常驻侧栏 */}
        <aside className="hidden w-56 shrink-0 border-r border-slate-200 bg-white lg:block">
          <SessionList currentId={sessionId} refreshKey={refreshKey} onPick={(s) => pickSession(s.id)} />
        </aside>

        {/* 窄屏：抽屉式侧栏 */}
        {sidebarOpen && (
          <>
            <div
              className="fixed inset-0 top-14 z-20 bg-black/20 lg:hidden"
              onClick={() => setSidebarOpen(false)}
              aria-hidden
            />
            <aside className="fixed top-14 bottom-0 left-0 z-30 w-64 border-r border-slate-200 bg-white shadow-xl lg:hidden">
              <SessionList
                currentId={sessionId}
                refreshKey={refreshKey}
                onPick={(s) => pickSession(s.id)}
              />
            </aside>
          </>
        )}

        <div className="flex min-w-0 flex-1 flex-col bg-white">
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
