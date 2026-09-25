import { BarChart3, FolderOpen, PanelLeft, X } from 'lucide-react'
import { useState } from 'react'
import ChatPanel from './components/ChatPanel'
import DataPreview from './components/DataPreview'
import SessionList from './components/SessionList'
import Uploader from './components/Uploader'
import { createSession, getDataset, type Schema } from './lib/api'

interface DatasetInfo {
  id: string
  name: string
  schema: Schema
}

export default function App() {
  const [dataset, setDataset] = useState<DatasetInfo | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [creating, setCreating] = useState(false)

  async function handleLoaded(id: string, name: string, schema: Schema) {
    setDataset({ id, name, schema })
    const { session_id } = await createSession(id, name)
    setSessionId(session_id)
    setRefreshKey((k) => k + 1)
  }

  /** 用**当前这份数据**再开一个对话。原对话保留在历史里，互不干扰。 */
  async function newSession() {
    if (!dataset || creating) return
    setCreating(true)
    try {
      const { session_id } = await createSession(dataset.id, dataset.name)
      setSessionId(session_id)
      setRefreshKey((k) => k + 1)
      setSidebarOpen(false)
    } finally {
      setCreating(false)
    }
  }

  /** 切换到历史会话。
   *
   * ⚠️ 必须把数据集也换过来 —— 那个会话可能是用**另一份数据**建的，
   *    不换的话顶部和预览区显示的就是当前这份，对不上。
   */
  async function pickSession(id: string, datasetId: string) {
    setSessionId(id)
    setSidebarOpen(false)
    if (dataset?.id !== datasetId) {
      try {
        const d = await getDataset(datasetId)
        setDataset({ id: d.dataset_id, name: d.name, schema: d.schema })
      } catch {
        // 数据集找不到了（比如被删了）—— 不换也行，对话本身还能看
      }
    }
  }

  /** 换一份数据：回到上传页。历史会话还在，随时能切回去。 */
  function changeData() {
    setDataset(null)
    setSessionId(null)
    setSidebarOpen(false)
  }

  /** 删掉的正好是当前会话时 —— 用同一份数据开一个新的，
   *  别让用户面对一个空白页面不知道发生了什么。 */
  async function handleDeleted(id: string) {
    if (id !== sessionId) return
    setSessionId(null)
    if (dataset) {
      try {
        const { session_id } = await createSession(dataset.id, dataset.name)
        setSessionId(session_id)
      } catch {
        /* 建不出来就停在空状态，用户还能手动点「新建对话」 */
      }
    }
    setRefreshKey((k) => k + 1)
  }

  const listProps = {
    currentId: sessionId,
    refreshKey,
    onPick: (s: { id: string; dataset_id: string }) => void pickSession(s.id, s.dataset_id),
    onNew: dataset ? () => void newSession() : undefined,
    onDeleted: (id: string) => void handleDeleted(id),
    creating,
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
          <span className="hidden min-w-0 truncate text-xs text-slate-500 sm:inline">
            <span className="mx-1.5 text-slate-300">·</span>
            {dataset.name}
            <span className="ml-1.5 tabular-nums">{dataset.schema.row_count} 行</span>
          </span>
        )}

        <div className="ml-auto flex items-center gap-2">
          <span className="hidden text-xs text-slate-400 xl:inline">
            手写 ReAct Agent · 思考过程全程可见
          </span>
          {dataset && (
            <button
              onClick={changeData}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-2.5 py-1.5 text-xs text-slate-700 transition hover:border-slate-500 hover:bg-slate-50"
            >
              <FolderOpen size={13} aria-hidden />
              换数据
            </button>
          )}
        </div>
      </header>

      <main className="flex min-h-0 flex-1">
        <aside className="hidden w-56 shrink-0 border-r border-slate-200 bg-white lg:block">
          <SessionList {...listProps} />
        </aside>

        {sidebarOpen && (
          <>
            <div
              className="fixed inset-0 top-14 z-20 bg-black/20 lg:hidden"
              onClick={() => setSidebarOpen(false)}
              aria-hidden
            />
            <aside className="fixed top-14 bottom-0 left-0 z-30 w-64 border-r border-slate-200 bg-white shadow-xl lg:hidden">
              <SessionList {...listProps} />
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
