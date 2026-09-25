import type { AgentEvent } from '../hooks/useAnalysis'
import { chartUrl } from '../lib/api'

/** 单条事件怎么显示。每种事件类型长得不一样。 */
function EventRow({ ev }: { ev: AgentEvent }) {
  switch (ev.type) {
    case 'think':
      return (
        <div className="text-slate-600">
          <span className="mr-1">💭</span>
          {ev.text}
        </div>
      )

    case 'tool_call':
      return (
        <div className="text-blue-700">
          <span className="mr-1">🔧</span>
          <span className="font-mono text-[13px]">{ev.tool}</span>
          {ev.args && Object.keys(ev.args).length > 0 && (
            <pre className="mt-1 ml-5 text-xs bg-slate-100 rounded p-2 overflow-x-auto whitespace-pre-wrap">
              {JSON.stringify(ev.args, null, 2)}
            </pre>
          )}
        </div>
      )

    case 'observation':
      return (
        <div className={ev.ok ? 'text-slate-600' : 'text-red-700'}>
          <span className="mr-1">📄</span>
          <span className="text-xs">{ev.ok ? '执行成功' : '执行报错'}</span>
          <pre
            className={`mt-1 ml-5 text-xs rounded p-2 max-h-56 overflow-auto whitespace-pre-wrap ${
              ev.ok ? 'bg-slate-100' : 'bg-red-50'
            }`}
          >
            {ev.result}
          </pre>
          {ev.chart_id && (
            <img
              src={chartUrl(ev.chart_id)}
              alt="分析图表"
              className="mt-2 ml-5 max-w-sm rounded border bg-white"
            />
          )}
        </div>
      )

    case 'error':
      return <div className="text-red-700">⚠️ {ev.message}</div>

    case 'stopped':
      return <div className="text-amber-700">🛑 已停止：{ev.reason}</div>

    default:
      return null // answer 单独渲染成结论气泡，不在这里显示
  }
}

/**
 * 思考链。
 *
 * 这是本项目的**招牌界面** —— 用户能看见 Agent 每一步在想什么、
 * 写了什么代码、报了什么错、怎么改的。
 *
 * 产品上的意义：别的工具只给你结论，这个工具给你"结论是怎么来的"。
 */
export default function ThoughtTrail({
  events,
  defaultOpen = true,
}: {
  events: AgentEvent[]
  defaultOpen?: boolean
}) {
  const trail = events.filter((e) => e.type !== 'answer')
  if (trail.length === 0) return null

  return (
    <details
      open={defaultOpen}
      className="my-2 rounded-lg border border-slate-200 bg-slate-50/80"
    >
      <summary className="cursor-pointer select-none px-3 py-2 text-sm text-slate-500">
        思考过程（{trail.length} 步）
      </summary>
      <div className="space-y-2 px-3 pb-3 text-sm">
        {trail.map((e) => (
          <div key={e.seq} className="event-row">
            <EventRow ev={e} />
          </div>
        ))}
      </div>
    </details>
  )
}
