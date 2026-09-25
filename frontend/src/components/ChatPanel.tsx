import {
  ArrowDown,
  Clock,
  LoaderCircle,
  RotateCcw,
  Send,
  Sparkles,
  SquareStop,
  TriangleAlert,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useAnalysis } from '../hooks/useAnalysis'
import ThoughtTrail from './ThoughtTrail'

const EXAMPLES = [
  '这份数据有多少行多少列？',
  '哪个月卖得最好？',
  '各门店的销售额占比是多少？',
  '把各门店销售额画成柱状图',
]

/** 点击就能用的示例问题。空状态时给用户一个起点，而不是一片空白。 */
function Examples({ onPick }: { onPick: (q: string) => void }) {
  return (
    <div className="mx-auto max-w-md py-10 text-center">
      <div className="mx-auto mb-3 grid size-11 place-items-center rounded-xl bg-slate-100">
        <Sparkles size={20} className="text-slate-500" aria-hidden />
      </div>
      <p className="text-sm text-slate-600">数据已就绪，问点什么吧</p>
      <p className="mt-1 text-xs text-slate-400">Agent 会自己写代码去算，过程全程可见</p>
      <div className="mt-5 flex flex-col gap-2">
        {EXAMPLES.map((ex) => (
          <button
            key={ex}
            onClick={() => onPick(ex)}
            className="rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-700 transition hover:border-slate-400 hover:bg-slate-50"
          >
            {ex}
          </button>
        ))}
      </div>
    </div>
  )
}

/** 运行中的状态条：转圈 + 耗时 + 停止按钮。 */
function RunningBar({
  startedAt,
  onStop,
}: {
  startedAt: number
  onStop: () => void
}) {
  const [secs, setSecs] = useState(0)

  useEffect(() => {
    const t = setInterval(() => setSecs(Math.floor((Date.now() - startedAt) / 1000)), 1000)
    return () => clearInterval(t)
  }, [startedAt])

  return (
    <div className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-white px-3 py-2">
      <LoaderCircle size={15} className="animate-spin text-slate-500" aria-hidden />
      <span className="text-xs text-slate-600">Agent 正在分析…</span>
      <span className="ml-auto inline-flex items-center gap-1 text-xs tabular-nums text-slate-400">
        <Clock size={12} aria-hidden />
        {secs}s
      </span>
      <button
        onClick={onStop}
        className="inline-flex items-center gap-1 rounded-md border border-slate-300 px-2 py-1 text-xs text-slate-700 transition hover:border-slate-500 hover:bg-slate-50"
      >
        <SquareStop size={12} aria-hidden />
        停止
      </button>
    </div>
  )
}

export default function ChatPanel({ sessionId }: { sessionId: string }) {
  const { turns, events, running, loadingHistory, send, stop, retry } =
    useAnalysis(sessionId)
  const [input, setInput] = useState('')
  const [startedAt, setStartedAt] = useState(0)

  // 滚动容器 + "用户是否在底部"的追踪。
  //
  // ⚠️ 为什么要追踪：原来每来一条事件就强制滚到底。
  //    用户想往上翻看前面的步骤时，会被一直拽回来 —— 非常烦。
  //    正确做法：只在用户本来就贴着底部时才自动滚。
  const scrollRef = useRef<HTMLDivElement>(null)
  const [atBottom, setAtBottom] = useState(true)

  const scrollToBottom = useCallback((smooth = true) => {
    const el = scrollRef.current
    if (!el) return
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }, [])

  const handleScroll = useCallback(() => {
    const el = scrollRef.current
    if (!el) return
    setAtBottom(el.scrollHeight - el.scrollTop - el.clientHeight < 80)
  }, [])

  useEffect(() => {
    if (atBottom) scrollToBottom()
  }, [events.length, turns.length, atBottom, scrollToBottom])

  function submit(text: string) {
    if (!text.trim() || running) return
    setInput('')
    setStartedAt(Date.now())
    void send(text)
  }

  // 出错时给"重试"，而不是只显示一行红字让用户自己猜怎么办
  const failed = !running && events.some((e) => e.type === 'error')

  return (
    <div className="relative flex h-full flex-col">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="thin-scroll flex-1 overflow-y-auto px-4 py-5 sm:px-6"
      >
        {loadingHistory && (
          <div className="space-y-3" aria-busy="true" aria-label="正在载入历史">
            <div className="skeleton h-9 w-40 rounded-lg" />
            <div className="skeleton h-24 w-full rounded-xl" />
          </div>
        )}

        {!loadingHistory && turns.length === 0 && events.length === 0 && (
          <Examples onPick={submit} />
        )}

        {turns.map((t, i) => {
          const isLast = i === turns.length - 1
          return (
            <div key={i} className="mb-5 space-y-2">
              <div className="flex justify-end">
                <div className="max-w-[75%] rounded-2xl rounded-br-md bg-slate-900 px-3.5 py-2 text-sm leading-relaxed text-white">
                  {t.question}
                </div>
              </div>

              <div className="max-w-[92%]">
                {isLast && <ThoughtTrail events={events} />}
                {t.answer && (
                  <div className="whitespace-pre-wrap rounded-2xl rounded-bl-md border border-slate-200 bg-white px-4 py-3 text-sm leading-relaxed text-slate-800">
                    {t.answer}
                  </div>
                )}
              </div>
            </div>
          )
        })}

        {/* 刷新页面后回看这次会话的完整记录 */}
        {!loadingHistory && turns.length === 0 && events.length > 0 && (
          <ThoughtTrail events={events} />
        )}

        {failed && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3"
          >
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-red-600" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="text-sm text-red-800">这一轮分析出错了</p>
              <p className="mt-0.5 text-xs break-words text-red-700">
                {events.find((e) => e.type === 'error')?.message}
              </p>
              <button
                onClick={() => {
                  const q = turns[turns.length - 1]?.question
                  if (q) retry(q)
                }}
                className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-red-300 bg-white px-2.5 py-1 text-xs text-red-700 transition hover:bg-red-100"
              >
                <RotateCcw size={12} aria-hidden />
                重试这个问题
              </button>
            </div>
          </div>
        )}

        <div className="h-1" />
      </div>

      {/* 用户翻到上面去了 —— 给个"回到底部"，而不是硬把他拽回去 */}
      {!atBottom && (
        <button
          onClick={() => scrollToBottom()}
          className="absolute bottom-24 left-1/2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-700 shadow-md transition hover:bg-slate-50"
        >
          <ArrowDown size={13} aria-hidden />
          回到底部
        </button>
      )}

      <div className="shrink-0 border-t border-slate-200 bg-white p-3 sm:p-4">
        {running && (
          <div className="mb-2.5">
            <RunningBar startedAt={startedAt || Date.now()} onStop={() => void stop()} />
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault()
            submit(input)
          }}
          className="flex gap-2"
        >
          <label className="sr-only" htmlFor="ask-input">
            输入你的问题
          </label>
          <input
            id="ask-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={running ? 'Agent 正在分析…' : '输入你的问题，回车发送'}
            disabled={running}
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2.5 text-sm transition placeholder:text-slate-400 focus:border-slate-500 disabled:bg-slate-50 disabled:text-slate-400"
          />
          <button
            type="submit"
            disabled={running || !input.trim()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2.5 text-sm text-white transition hover:bg-slate-700 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Send size={14} aria-hidden />
            <span className="hidden sm:inline">发送</span>
          </button>
        </form>
      </div>
    </div>
  )
}
