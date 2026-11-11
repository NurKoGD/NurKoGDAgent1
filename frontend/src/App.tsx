import { BarChart3, FolderOpen, PanelLeft, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import ChatPanel from './components/ChatPanel'
import DataPreview from './components/DataPreview'
import NoSession from './components/NoSession'
import ResizeHandle from './components/ResizeHandle'
import SessionList from './components/SessionList'
import SettingsPanel from './components/SettingsPanel'
import Uploader from './components/Uploader'
import {
  createSession,
  deleteSession,
  getDataset,
  listSessions,
  renameSession,
  type Schema,
  type Session,
} from './lib/api'

interface DatasetInfo {
  id: string
  name: string
  schema: Schema
}

export default function App() {
  const [dataset, setDataset] = useState<DatasetInfo | null>(null)
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [creating, setCreating] = useState(false)

  // ⚠️ 会话列表放在 App 里，不放 SessionList 里。
  //    因为"新建会话"是 App 做的，如果列表归 SessionList 管，
  //    App 建完之后只能让 SessionList 重新拉一遍才看得到 —— 慢半拍。
  //    列表归上层，任何一方改动都能立刻反映到界面上。
  const [sessions, setSessions] = useState<Session[]>([])

  // 侧栏宽度。记在 localStorage 里 —— 这是典型的"每个浏览器各存各的"，
  // 不该存后端（换个设备本来就该是默认宽度）。
  const [sidebarWidth, setSidebarWidth] = useState(() => {
    try {
      const v = Number(localStorage.getItem('sidebarWidth'))
      return Number.isFinite(v) && v >= 180 && v <= 420 ? v : 224
    } catch {
      return 224
    }
  })

  useEffect(() => {
    try {
      localStorage.setItem('sidebarWidth', String(sidebarWidth))
    } catch {
      /* 存不了就算了 */
    }
  }, [sidebarWidth])

  const refreshSessions = useCallback(async () => {
    try {
      setSessions(await listSessions())
    } catch {
      /* 拉不到就保持现状 */
    }
  }, [])

  useEffect(() => {
    void refreshSessions()
  }, [refreshSessions])

  // ── 刷新页面后恢复上次的会话 ──────────────────────────────
  //
  // 为什么需要：dataset 是纯前端状态，一刷新就没了（会话列表却能从服务端拉回来）。
  // 于是界面会出现错位 —— 列表里一堆历史会话，但「新建对话」按钮不见了，
  // 因为按钮的显示条件依赖 dataset。
  //
  // 恢复策略：优先回到上次那个会话（记在 localStorage），
  //          找不到就回到最近的一个。**刷新 = 回到原处**，符合直觉。
  const restoredRef = useRef(false)
  useEffect(() => {
    if (restoredRef.current || sessions.length === 0) return
    restoredRef.current = true

    let last: string | null = null
    try {
      last = localStorage.getItem('lastSessionId')
    } catch {
      // 隐私模式 / 禁用存储时会抛异常 —— 用不了就算了，退回最近一个
    }

    const target =
      (last && sessions.find((s) => s.id === last)) ??
      sessions.find((s) => s.id === sessionId) ??
      sessions[0]

    if (!target) return
    setSessionId(target.id)
    void (async () => {
      try {
        const d = await getDataset(target.dataset_id)
        setDataset({ id: d.dataset_id, name: d.name, schema: d.schema })
      } catch {
        /* 数据集没了 —— 会话还能看，只是没有数据预览 */
      }
    })()
  }, [sessions, sessionId])

  // 记住当前在哪个会话，供下次刷新恢复
  useEffect(() => {
    if (!sessionId) return
    try {
      localStorage.setItem('lastSessionId', sessionId)
    } catch {
      /* 存不了就算了 */
    }
  }, [sessionId])

  /** 新建一个会话并用它。同一份数据可以有多个会话，互不干扰。
   *
   *  ⚠️ 数据集 id 从参数传进来，而不是直接读 dataset 状态。
   *     因为刷新后 dataset 可能还在加载中 —— 那时按钮不该消失。
   */
  async function newSession(datasetId: string, title: string) {
    if (creating) return
    setCreating(true)
    try {
      const { session_id, session } = await createSession(datasetId, title)
      // 后端把整行都返回了，直接插进去，不用再拉列表
      if (session) setSessions((prev) => [session, ...prev])
      setSessionId(session_id)
      setSidebarOpen(false)
    } catch {
      /* 建不出来就算了，用户还能再点 */
    } finally {
      setCreating(false)
    }
  }

  /** 重命名。**先改界面，再发请求**，失败了回滚。 */
  async function handleRename(id: string, title: string) {
    const snapshot = sessions
    setSessions((prev) => prev.map((s) => (s.id === id ? { ...s, title } : s)))
    try {
      const r = await renameSession(id, title)
      if (r.session) {
        setSessions((prev) => prev.map((s) => (s.id === id ? r.session : s)))
      }
    } catch {
      setSessions(snapshot) // 回滚，别让界面撒谎
    }
  }

  /** 删除。同样是乐观的：先从列表拿掉，失败了再放回来。 */
  async function handleDelete(id: string) {
    const snapshot = sessions
    setSessions((prev) => prev.filter((s) => s.id !== id))

    try {
      await deleteSession(id)
    } catch {
      setSessions(snapshot)
      return
    }

    // 删掉的正好是当前会话 —— 只清空，**不自动新建**。
    //
    // ⚠️ 原来这里是"用同一份数据再建一个"。结果很糟：
    //    新会话的标题就是数据集名，和刚删的那个长得一样，
    //    用户会以为"删了根本没生效"。
    //    而且用户明确删了，系统偷偷又建一个，本身就不对。
    //    现在改成显示一个明确的空状态，让他自己决定下一步。
    if (id === sessionId) setSessionId(null)
  }

  async function handleLoaded(id: string, name: string, schema: Schema) {
    setDataset({ id, name, schema })
    const { session_id, session } = await createSession(id, name)
    if (session) setSessions((prev) => [session, ...prev])
    setSessionId(session_id)
  }

  /** 切换会话。
   *
   * ⚠️ 这里**不重新拉列表** —— 切换会话不改变列表内容。
   *    原来每次点击都多一次网络往返，那正是"慢半拍"的来源之一。
   */
  async function pickSession(s: Session) {
    setSessionId(s.id)
    setSidebarOpen(false)
    if (dataset?.id !== s.dataset_id) {
      try {
        const d = await getDataset(s.dataset_id)
        setDataset({ id: d.dataset_id, name: d.name, schema: d.schema })
      } catch {
        /* 数据集没了也不影响看对话 */
      }
    }
  }

  function changeData() {
    setDataset(null)
    setSessionId(null)
    setSidebarOpen(false)
  }

  // 「新建对话」要基于哪份数据？
  // 依次尝试：当前加载的数据 → 当前会话用的 → 列表里最新的一个。
  // 这样即使刷新后 dataset 还没拉回来（甚至拉失败了），按钮也不会凭空消失。
  const currentSession = sessions.find((s) => s.id === sessionId)
  const newBase =
    (dataset ? { id: dataset.id, title: dataset.name } : null) ??
    (currentSession ? { id: currentSession.dataset_id, title: currentSession.title } : null) ??
    (sessions[0] ? { id: sessions[0].dataset_id, title: sessions[0].title } : null)

  const listProps = {
    sessions,
    currentId: sessionId,
    onPick: (s: Session) => void pickSession(s),
    onNew: newBase ? () => void newSession(newBase.id, newBase.title) : undefined,
    onRename: (id: string, title: string) => void handleRename(id, title),
    onDelete: (id: string) => void handleDelete(id),
    creating,
  }

  return (
    <div className="flex h-screen flex-col bg-surface-sunken text-fg-strong">
      <header className="flex h-14 shrink-0 items-center gap-2.5 border-b border-line bg-surface px-3 sm:px-5">
        <button
          onClick={() => setSidebarOpen((v) => !v)}
          aria-label={sidebarOpen ? '收起侧栏' : '展开侧栏'}
          aria-expanded={sidebarOpen}
          className="grid size-8 place-items-center rounded-md text-fg-muted transition hover:bg-surface-raised lg:hidden"
        >
          {sidebarOpen ? <X size={17} aria-hidden /> : <PanelLeft size={17} aria-hidden />}
        </button>

        <BarChart3 size={17} className="shrink-0 text-fg" aria-hidden />
        <span className="text-sm font-medium whitespace-nowrap">数据分析助手</span>

        {dataset && (
          <span className="hidden min-w-0 truncate text-xs text-fg-muted sm:inline">
            <span className="mx-1.5 text-fg-faint">·</span>
            {dataset.name}
            <span className="ml-1.5 tabular-nums">{dataset.schema.row_count} 行</span>
          </span>
        )}

        <div className="ml-auto flex items-center gap-2">
          <span className="hidden text-xs text-fg-subtle xl:inline">
            手写 ReAct Agent · 思考过程全程可见
          </span>
          {dataset && (
            <button
              onClick={changeData}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line-strong px-2.5 py-1.5 text-xs text-fg transition hover:border-line-hover hover:bg-surface-sunken"
            >
              <FolderOpen size={13} aria-hidden />
              换数据
            </button>
          )}
        </div>
      </header>

      <main className="flex min-h-0 flex-1">
        {/* 宽屏侧栏：宽度可拖拽，记在 localStorage 里（下次打开还是你调好的宽度）
            overflow-hidden 防止内容被压窄时溢出到主区域 */}
        <aside
          className="hidden shrink-0 overflow-hidden bg-surface lg:block"
          style={{ width: sidebarWidth }}
        >
          <SessionList {...listProps} />
        </aside>

        {/* ⚠️ 拖拽手柄必须是 main 的**直接子元素** —— 见 ResizeHandle 里的说明。
            外面套一层 div 会让它的高度退化成 0。 */}
        <ResizeHandle width={sidebarWidth} onWidth={setSidebarWidth} />

        {sidebarOpen && (
          <>
            <div
              className="fixed inset-0 top-14 z-20 bg-scrim lg:hidden"
              onClick={() => setSidebarOpen(false)}
              aria-hidden
            />
            <aside className="fixed top-14 bottom-0 left-0 z-30 w-64 border-r border-line bg-surface shadow-xl lg:hidden">
              <SessionList {...listProps} />
            </aside>
          </>
        )}

        <div className="flex min-w-0 flex-1 flex-col bg-surface">
          {sessionId ? (
            <ChatPanel
              key={sessionId}
              sessionId={sessionId}
              schema={dataset && currentSession?.dataset_id === dataset.id ? dataset.schema : undefined}
            />
          ) : dataset ? (
            /* 数据在，但没打开对话 —— 比如刚把当前会话删了 */
            <NoSession
              onNew={() => void newSession(dataset.id, dataset.name)}
              onChangeData={changeData}
            />
          ) : (
            <Uploader onLoaded={handleLoaded} />
          )}
          {dataset && <DataPreview name={dataset.name} schema={dataset.schema} />}
        </div>
      </main>
      {/* 左下角悬浮设置入口。放在最外层，不随主区域滚动。

          ⚠️ 移动端抽屉（fixed z-30）从左边滑出时会盖住这个齿轮，
             而且齿轮 z-40 反而会浮在抽屉上面 —— 两个浮层打架。
             所以在"窄屏 + 抽屉打开"时把它藏起来。

             为什么用 hidden lg:block 而不是直接条件渲染：
             桌面端 sidebarOpen 也可能是 true，但桌面端侧栏是**静态**的
             （不是抽屉），没有冲突，齿轮不该跟着消失。
             lg:block 正好表达"只有窄屏才受这个条件影响"。 */}
      <div className={sidebarOpen ? 'hidden lg:block' : ''}>
        <SettingsPanel />
      </div>

    </div>
  )
}
