import { History, MessageSquare, Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import { listSessions, type Session } from '../lib/api'

interface Props {
  currentId: string | null
  refreshKey: number
  onPick: (s: Session) => void
  /** 用当前这份数据再开一个对话。没传就说明还不能新建（比如还没上传数据）。 */
  onNew?: () => void
  creating?: boolean
}

/** 把 ISO 时间变成"刚刚 / 3 分钟前 / 昨天"这种人话。 */
function ago(iso: string): string {
  // 后端存的是 UTC 的 "YYYY-MM-DD HH:MM:SS"，补上 Z 才能被正确解析
  const t = new Date(iso.replace(' ', 'T') + 'Z').getTime()
  if (!Number.isFinite(t)) return ''
  const mins = Math.floor((Date.now() - t) / 60000)
  if (mins < 1) return '刚刚'
  if (mins < 60) return `${mins} 分钟前`
  const hours = Math.floor(mins / 60)
  if (hours < 24) return `${hours} 小时前`
  const days = Math.floor(hours / 24)
  return days === 1 ? '昨天' : `${days} 天前`
}

export default function SessionList({
  currentId,
  refreshKey,
  onPick,
  onNew,
  creating,
}: Props) {
  const [sessions, setSessions] = useState<Session[]>([])

  useEffect(() => {
    listSessions()
      .then(setSessions)
      .catch(() => setSessions([]))
  }, [refreshKey, currentId])

  return (
    <div className="flex h-full flex-col">
      {/* 新建会话 —— 用同一份数据再开一个对话，互不干扰 */}
      {onNew && (
        <div className="shrink-0 border-b border-slate-200 p-2.5">
          <button
            onClick={onNew}
            disabled={creating}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-[13px] text-slate-700 transition hover:border-slate-500 hover:bg-slate-50 disabled:opacity-50"
          >
            <Plus size={14} aria-hidden />
            {creating ? '创建中…' : '新建对话'}
          </button>
        </div>
      )}

      <div className="flex shrink-0 items-center gap-1.5 border-b border-slate-200 px-3.5 py-2.5">
        <History size={13} className="text-slate-400" aria-hidden />
        <span className="text-xs font-medium text-slate-500">历史会话</span>
        {sessions.length > 0 && (
          <span className="ml-auto text-xs tabular-nums text-slate-400">{sessions.length}</span>
        )}
      </div>

      {sessions.length === 0 ? (
        <div className="px-3.5 py-6 text-center">
          <MessageSquare size={18} className="mx-auto mb-2 text-slate-300" aria-hidden />
          <p className="text-xs text-slate-400">还没有记录</p>
        </div>
      ) : (
        <ul className="thin-scroll flex-1 overflow-y-auto py-1">
          {sessions.map((s) => {
            const active = s.id === currentId
            return (
              <li key={s.id}>
                <button
                  onClick={() => onPick(s)}
                  aria-current={active ? 'true' : undefined}
                  className={`group flex w-full flex-col gap-0.5 px-3.5 py-2 text-left transition ${
                    active ? 'bg-slate-100' : 'hover:bg-slate-50'
                  }`}
                >
                  <span
                    className={`truncate text-[13px] leading-snug ${
                      active ? 'font-medium text-slate-900' : 'text-slate-700'
                    }`}
                    title={s.title}
                  >
                    {s.title}
                  </span>
                  <span className="text-[11px] text-slate-400">{ago(s.created_at)}</span>
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
