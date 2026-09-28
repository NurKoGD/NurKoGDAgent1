import { Check, History, MessageSquare, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { Session } from '../lib/api'

interface Props {
  sessions: Session[]
  currentId: string | null
  onPick: (s: Session) => void
  /** 用当前这份数据再开一个对话。没传就说明还不能新建。 */
  onNew?: () => void
  onRename: (id: string, title: string) => void
  onDelete: (id: string) => void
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

/**
 * 历史会话列表。
 *
 * ⚠️ 这个组件**不自己拉数据、也不自己发请求** —— 纯粹展示 + 回调。
 *
 * 为什么？—— 因为"新建会话"是 App 做的。如果列表数据归这里管，
 * App 建完之后只能让这里重新拉一遍才显示得出来，用户就会感觉慢半拍。
 * 数据归上层，任何一方改动都能立刻反映到界面。
 */
export default function SessionList({
  sessions,
  currentId,
  onPick,
  onNew,
  onRename,
  onDelete,
  creating,
}: Props) {
  // 这两个是纯界面状态（正在改名的是谁、正在确认删除的是谁），留在组件内合理
  const [editingId, setEditingId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [confirmId, setConfirmId] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (editingId) inputRef.current?.select()
  }, [editingId])

  // 正在编辑的那个会话被删掉了（或被切走了）—— 把编辑态收掉，避免悬空
  useEffect(() => {
    if (editingId && !sessions.some((s) => s.id === editingId)) setEditingId(null)
    if (confirmId && !sessions.some((s) => s.id === confirmId)) setConfirmId(null)
  }, [sessions, editingId, confirmId])

  function commitRename(id: string) {
    const title = draft.trim()
    setEditingId(null)
    if (title) onRename(id, title) // 立刻生效 —— 上层是乐观更新
  }

  return (
    // w-full + min-w-0：侧栏被拖窄时，内容跟着收缩而不是把父容器撑开
    <div className="flex h-full w-full min-w-0 flex-col">
      {onNew && (
        <div className="shrink-0 border-b border-line p-2.5">
          <button
            onClick={onNew}
            disabled={creating}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-line-strong bg-surface px-3 py-2 text-[0.8125rem] text-fg transition hover:border-line-hover hover:bg-surface-sunken disabled:opacity-50"
          >
            <Plus size={14} aria-hidden />
            {creating ? '创建中…' : '新建对话'}
          </button>
        </div>
      )}

      <div className="flex shrink-0 items-center gap-1.5 border-b border-line px-3.5 py-2.5">
        <History size={13} className="text-fg-subtle" aria-hidden />
        <span className="text-xs font-medium text-fg-muted">历史会话</span>
        {sessions.length > 0 && (
          <span className="ml-auto text-xs tabular-nums text-fg-subtle">{sessions.length}</span>
        )}
      </div>

      {sessions.length === 0 ? (
        <div className="px-3.5 py-6 text-center">
          <MessageSquare size={18} className="mx-auto mb-2 text-fg-faint" aria-hidden />
          <p className="text-xs text-fg-subtle">还没有记录</p>
        </div>
      ) : (
        // overflow-x-hidden：只让列表竖向滚，不要出现横向滚动条
        // （注意这里要用 JS 注释 —— 三元分支必须是单个表达式，塞不了 {/* */}）
        // pb-14 = 56px：给左下角那个悬浮齿轮让位，
        // 否则最后一条会话会被它压住点不到（同样是 JS 注释，理由见上）
        <ul className="thin-scroll flex-1 overflow-x-hidden overflow-y-auto pt-1 pb-14">
          {sessions.map((s) => {
            const active = s.id === currentId

            if (editingId === s.id) {
              return (
                <li key={s.id} className="px-2 py-1">
                  <div className="flex items-center gap-1">
                    <input
                      ref={inputRef}
                      value={draft}
                      onChange={(e) => setDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') commitRename(s.id)
                        if (e.key === 'Escape') setEditingId(null)
                      }}
                      onBlur={() => commitRename(s.id)}
                      aria-label="会话标题"
                      className="min-w-0 flex-1 rounded-md border border-line-hover px-2 py-1 text-[0.8125rem]"
                    />
                    <button
                      onClick={() => commitRename(s.id)}
                      aria-label="保存标题"
                      className="grid size-7 shrink-0 place-items-center rounded-md text-ok transition hover:bg-ok-soft"
                    >
                      <Check size={14} aria-hidden />
                    </button>
                    <button
                      onClick={() => setEditingId(null)}
                      aria-label="取消"
                      className="grid size-7 shrink-0 place-items-center rounded-md text-fg-muted transition hover:bg-surface-raised"
                    >
                      <X size={14} aria-hidden />
                    </button>
                  </div>
                </li>
              )
            }

            // 行内二次确认，不用弹窗 —— 弹窗要处理焦点陷阱、ESC、遮罩层级，
            // 而这里只是一个"你确定吗"，行内更轻也更快
            if (confirmId === s.id) {
              return (
                <li key={s.id} className="px-2 py-1">
                  <div className="rounded-lg border border-danger-line bg-danger-soft px-2 py-1.5">
                    <p className="mb-1.5 text-[0.75rem] text-danger-strong">删除这个对话？不可恢复</p>
                    <div className="flex gap-1">
                      <button
                        onClick={() => {
                          setConfirmId(null)
                          onDelete(s.id)
                        }}
                        className="rounded-md bg-danger-emphasis px-2 py-1 text-[0.75rem] text-on-danger-emphasis transition hover:bg-danger-emphasis-hover"
                      >
                        删除
                      </button>
                      <button
                        onClick={() => setConfirmId(null)}
                        className="rounded-md border border-danger-line bg-surface px-2 py-1 text-[0.75rem] text-danger transition hover:bg-danger-soft-strong"
                      >
                        取消
                      </button>
                    </div>
                  </div>
                </li>
              )
            }

            return (
              <li key={s.id} className="group relative">
                <button
                  onClick={() => onPick(s)}
                  aria-current={active ? 'true' : undefined}
                  className={`flex w-full flex-col gap-0.5 py-2 pr-14 pl-3.5 text-left transition ${
                    active ? 'bg-surface-raised' : 'hover:bg-surface-sunken'
                  }`}
                >
                  <span
                    className={`truncate text-[0.8125rem] leading-snug ${
                      active ? 'font-medium text-fg-strong' : 'text-fg'
                    }`}
                    title={s.title}
                  >
                    {s.title}
                  </span>
                  <span className="text-[0.6875rem] text-fg-subtle">{ago(s.created_at)}</span>
                </button>

                {/* 按钮常驻、低调 —— 不做成"悬停才出现"：
                    触屏没有悬停，键盘用户也不知道那里有东西 */}
                <div className="absolute top-1.5 right-1.5 flex gap-0.5 opacity-60 transition group-hover:opacity-100 group-focus-within:opacity-100">
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      setConfirmId(null)
                      setDraft(s.title)
                      setEditingId(s.id)
                    }}
                    aria-label={`重命名「${s.title}」`}
                    title="重命名"
                    className="grid size-6 place-items-center rounded-md text-fg-subtle transition hover:bg-surface-muted hover:text-fg"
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
                    className="grid size-6 place-items-center rounded-md text-fg-subtle transition hover:bg-danger-soft-strong hover:text-danger"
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
