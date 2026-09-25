import { useEffect, useRef, useState } from 'react'
import { useAnalysis } from '../hooks/useAnalysis'
import ThoughtTrail from './ThoughtTrail'

const EXAMPLES = [
  '这份数据有多少行多少列？',
  '哪个月卖得最好？',
  '各门店的销售额占比是多少？',
  '把各门店销售额画成柱状图',
]

/** 对话区：提问、看思考链、收结论。 */
export default function ChatPanel({ sessionId }: { sessionId: string }) {
  const { turns, events, running, connected, loadingHistory, send } =
    useAnalysis(sessionId)
  const [input, setInput] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)

  // 有新事件就滚到底，让用户看到最新的一步
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [events.length, turns.length])

  function submit(text: string) {
    if (!text.trim() || running) return
    setInput('')
    void send(text)
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 overflow-y-auto px-6 py-5">
        {turns.length === 0 && !loadingHistory && (
          <div className="text-slate-500">
            <p className="mb-3">试试这些问题：</p>
            <div className="flex flex-wrap gap-2">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  onClick={() => submit(ex)}
                  className="rounded-full border border-slate-300 px-3 py-1.5 text-sm transition hover:bg-slate-100"
                >
                  {ex}
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((t, i) => (
          <div key={i} className="mb-4 space-y-2">
            <div className="flex justify-end">
              <div className="max-w-[70%] rounded-2xl bg-slate-900 px-4 py-2 text-white">
                {t.question}
              </div>
            </div>

            <div className="max-w-[88%]">
              {/* 只有最后轮次才显示实时思考链；历史轮次已经折叠掉了 */}
              {i === turns.length - 1 && (
                <ThoughtTrail events={events} defaultOpen={running} />
              )}
              {t.answer && (
                <div className="whitespace-pre-wrap rounded-2xl border bg-white px-4 py-3 leading-relaxed">
                  {t.answer}
                </div>
              )}
            </div>
          </div>
        ))}

        {/* 历史会话的事件回放 */}
        {turns.length === 0 && events.length > 0 && (
          <div className="mb-4">
            <p className="mb-2 text-sm text-slate-400">这次会话的历史记录</p>
            <ThoughtTrail events={events} />
          </div>
        )}

        {running && (
          <p className="mb-2 text-xs text-slate-400">
            {connected ? '● Agent 正在思考…' : '○ 连接中…'}
          </p>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="flex shrink-0 gap-2 border-t bg-white p-4">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              submit(input)
            }
          }}
          placeholder="输入你的问题…"
          disabled={running}
          className="flex-1 rounded-lg border px-3 py-2 outline-none focus:border-slate-400 disabled:bg-slate-100"
        />
        <button
          onClick={() => submit(input)}
          disabled={running || !input.trim()}
          className="rounded-lg bg-slate-900 px-5 text-white transition hover:bg-slate-700 disabled:opacity-40"
        >
          发送
        </button>
      </div>
    </div>
  )
}
