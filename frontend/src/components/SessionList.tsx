import { useEffect, useState } from 'react'
import { listSessions, type Session } from '../lib/api'

interface Props {
  currentId: string | null
  refreshKey: number
  onPick: (s: Session) => void
}

/** 左侧历史会话列表。 */
export default function SessionList({ currentId, refreshKey, onPick }: Props) {
  const [sessions, setSessions] = useState<Session[]>([])

  // refreshKey 变化时重新拉取 —— 新建会话后要立刻出现在列表里
  useEffect(() => {
    listSessions()
      .then(setSessions)
      .catch(() => setSessions([]))
  }, [refreshKey])

  return (
    <aside className="flex w-56 shrink-0 flex-col overflow-y-auto border-r bg-white">
      <div className="border-b px-4 py-3 text-xs text-slate-500">历史会话</div>
      {sessions.length === 0 && (
        <p className="px-4 py-3 text-sm text-slate-400">暂无记录</p>
      )}
      {sessions.map((s) => (
        <button
          key={s.id}
          onClick={() => onPick(s)}
          title={s.title}
          className={`block w-full truncate px-4 py-2.5 text-left text-sm transition hover:bg-slate-50 ${
            s.id === currentId ? 'bg-slate-100 font-medium' : ''
          }`}
        >
          {s.title}
        </button>
      ))}
    </aside>
  )
}
