import { Check, History, MessageSquare, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { deleteSession, listSessions, renameSession, type Session } from '../lib/api'

interface Props {
  currentId: string | null
  refreshKey: number
  onPick: (s: Session) => void
  /** 用当前这份数据再开一个对话。没传就说明还不能新建。 */
  onNew?: () => void
  /** 删掉的正好是当前会话时，上层需要切走（比如回到上传页） */
  onDeleted?: (id: string) => void
  creating?: boolean
}

/** 把时间变成"刚刚 / 3 分钟前 / 昨天"这种人话。 */
function ago(iso: string): string {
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
  onDeleted,
  creating,
}: Props) {
  const [sessions, setSessions] = useState<Session[]>([])
  // 正在改名的那个；值是输入框里的草稿文本
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  // 正在等二次确认删除的那个
  const [confirmId, setConfirmId] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const refresh = () =>
    listSessions()
      .then(setSessions)
      .catch(() => setSessions([]))

  useEffect(() => {
    void refresh()
  }, [refreshKey, currentId])

  useEffect(() => {
    if (editingId) inputRef.current?.select()
  }, [editingId])

  function startRename(s: Session) {
    setConfirmId(null)
    setEditingId(s.id)
    setDraft(s.title)
  }

  async function commitRename(id: string) {
    const title = draft.trim()
    setEditingId(null)
    if (!title) return
    try {
      await renameSession(id, title)
      await refresh()
    } catch {
      // 改名失败不算大事，列表保持原样即可
    }
  }

  async function doDelete(id: string) {
    setConfirmId(null)
    try {
      await deleteSession(id)
      if (id === currentId) onDeleted?.(id)
      await refresh()
    } catch {
      /* 删不掉就保持原样 */
    }
  }

  return (
    <div className="flex h-full flex-col">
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

            // ── 改名字模式 ──
            if (editingId === s.id) {
              return (
                <li key={s.id} className="px-2 py-1">
                  <div className="flex items-center gap-1">
                    <input
                      ref={inputRef}
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') void commitRename(s.id)
                        if (e.key === 'Escape') setEditingId(null)
                      }}
                      aria-label="会话标题"
                      className="min-w-0 flex-1 rounded-md border border-slate-400 px-2 py-1 text-[13px]"
                    />
                    <button
                      onClick={() => void commitRename(s.id)}
                      aria-label="保存标题"
                      className="grid size-7 shrink-0 place-items-center rounded-md text-teal-700 transition hover:bg-teal-50"
                    >
                      <Check size={14} aria-hidden />
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      aria-label="取消"
                      className="grid size-7 shrink-0 place-items-center rounded-md text-slate-500 transition hover:bg-slate-100"
                    >
                      <X size={14} aria-hidden />
                    </button>
                  </div>
                </li>
              )
            }

            // ── 删除二次确认 ──
            // 用行内确认而不是弹窗：弹窗要处理焦点陷阱、ESC、遮罩层级，
            // 而这里只是一个"你确定吗"，行内足够且更轻。
            if (confirmId === s.id) {
              return (
                <li key={s.id} className="px-2 py-1">
                  <div className="rounded-lg border border-red-200 bg-red-50 px-2 py-1.5">
                    <p className="mb-1.5 text-[12px] text-red-800">删除这个对话？不可恢复</p>
                    <div className="flex gap-1">
                      <button
                        onClick={() => void doDelete(s.id)}
                        className="rounded-md bg-red-600 px-2 py-1 text-[12px] text-white transition hover:bg-red-700"
                      >
                        删除
                      </button>
                      <button
                        onClick={() => setConfirmId(null)}
                        className="rounded-md border border-red-200 bg-white px-2 py-1 text-[12px] text-red-700 transition hover:bg-red-100"
                      >
                        取消
                      </button>
                    </div>
                  </div>
                </li>
              )
            }

            // ── 正常显示 ──
            return (
              <li key={s.id} className="group relative">
                <button
                  onClick={() => onPick(s)}
                  aria-current={active ? 'true' : undefined}
                  className={`flex w-full flex-col gap-0.5 py-2 pr-14 pl-3.5 text-left transition ${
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

                {/* 操作按钮：不做成"悬停才出现"—— 触屏没有悬停，
                    键盘用户也不知道这里有东西。常驻但低调。 */}
                <div className="absolute top-1.5 right-1.5 flex gap-0.5 opacity-60 transition group-hover:opacity-100 group-focus-within:opacity-100">
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      startRename(s)
                    }}
                    aria-label={`重命名「${s.title}」`}
                    title="重命名"
                    className="grid size-6 place-items-center rounded-md text-slate-400 transition hover:bg-slate-200 hover:text-slate-700"
                  >
                    <Pencil size={12} aria-hidden />
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      setEditingId(null)
                      setConfirmId(s.id)
                    }}
                    aria-label={`删除「${s.title}」`}
                    title="删除"
                    className="grid size-6 place-items-center rounded-md text-slate-400 transition hover:bg-red-100 hover:text-red-700"
                  >
                    <Trash2 size={12} aria-hidden />
                  </button>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
