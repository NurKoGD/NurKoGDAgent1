import { FolderOpen, MessageSquarePlus } from 'lucide-react'

/**
 * "当前没有打开任何对话"的占位状态。
 *
 * 什么时候出现？—— 数据已加载，但还没选会话（或刚把当前会话删了）。
 *
 * 为什么要单独做这个，而不是自动新建一个会话？
 *   因为"你删了它却又偷偷建一个"会让用户以为删除没生效
 *   （新会话标题就是数据集名，和刚删的长得一样）。
 *   明确告诉他"现在没有打开的对话"，再给出下一步，比擅自行动清楚得多。
 */
export default function NoSession({
  onNew,
  onChangeData,
}: {
  onNew: () => void
  onChangeData: () => void
}) {
  return (
    <div className="flex h-full items-center justify-center p-8">
      <div className="max-w-sm text-center">
        <div className="mx-auto mb-3 grid size-11 place-items-center rounded-xl bg-slate-100">
          <MessageSquarePlus size={20} className="text-slate-400" aria-hidden />
        </div>
        <p className="text-sm text-slate-600">当前没有打开任何对话</p>
        <p className="mt-1 text-xs text-slate-400">
          左侧可以选一个历史会话，或者开一个新的
        </p>
        <div className="mt-5 flex justify-center gap-2">
          <button
            onClick={onNew}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3.5 py-2 text-sm text-white transition hover:bg-slate-700"
          >
            <MessageSquarePlus size={14} aria-hidden />
            新建对话
          </button>
          <button
            onClick={onChangeData}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-700 transition hover:border-slate-500 hover:bg-slate-50"
          >
            <FolderOpen size={14} aria-hidden />
            换数据
          </button>
        </div>
      </div>
    </div>
  )
}
