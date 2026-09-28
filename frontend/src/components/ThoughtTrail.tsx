import {
  ChevronDown,
  CircleAlert,
  CircleCheck,
  CircleStop,
  FileText,
  Lightbulb,
  Wrench,
  XCircle,
} from 'lucide-react'
import { useState } from 'react'
import type { AgentEvent } from '../hooks/useAnalysis'
import { chartUrl } from '../lib/api'

/** 每种事件长什么样：图标 + 颜色 + 标签。 */
const STYLES = {
  think: { Icon: Lightbulb, label: '思考', cls: 'text-think', dot: 'bg-surface-raised text-fg-muted' },
  tool_call: { Icon: Wrench, label: '调用工具', cls: 'text-tool', dot: 'bg-info-soft text-info' },
  observation: { Icon: FileText, label: '执行结果', cls: 'text-fg', dot: 'bg-surface-raised text-fg-muted' },
  error: { Icon: CircleAlert, label: '错误', cls: 'text-danger', dot: 'bg-danger-soft text-danger' },
  stopped: { Icon: CircleStop, label: '已停止', cls: 'text-warn', dot: 'bg-warn-soft text-warn-strong' },
  answer: { Icon: CircleCheck, label: '结论', cls: 'text-ok', dot: 'bg-ok-soft text-ok' },
} as const

/** 长文本默认折叠 —— 否则一次搜索结果就把页面撑爆了。 */
function Collapsible({
  text,
  limit = 420,
  tone = 'neutral',
}: {
  text: string
  limit?: number
  tone?: 'neutral' | 'error'
}) {
  const [expanded, setExpanded] = useState(false)
  const needCollapse = text.length > limit
  const shown = expanded || !needCollapse ? text : text.slice(0, limit) + '…'

  return (
    <div>
      <pre
        className={`thin-scroll mt-1.5 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded-lg border px-3 py-2 font-mono text-[0.78125rem] leading-relaxed ${
          tone === 'error'
            ? 'border-danger-line bg-danger-soft/70 text-danger-strong'
            : 'border-line bg-surface-sunken text-fg'
        }`}
      >
        {shown}
      </pre>
      {needCollapse && (
        <button
          onClick={() => setExpanded((v) => !v)}
          className="mt-1 text-xs text-fg-muted transition hover:text-fg"
        >
          {expanded ? '收起' : `展开全部（${text.length} 字符）`}
        </button>
      )}
    </div>
  )
}

function Step({ ev, last }: { ev: AgentEvent; last: boolean }) {
  const style = STYLES[ev.type as keyof typeof STYLES] ?? STYLES.think
  const { Icon } = style

  // 执行失败时换成红色图标，一眼能看出哪一步错了
  const Failed = ev.type === 'observation' && ev.ok === false

  return (
    <li className="relative pl-9">
      {/* 时间线的竖线 —— 最后一条不画，避免悬空 */}
      {!last && (
        <span className="absolute left-[11px] top-7 bottom-[-14px] w-px bg-surface-muted" aria-hidden />
      )}

      {/* 节点圆点 */}
      <span
        className={`absolute left-0 top-0.5 grid size-[23px] place-items-center rounded-full ring-1 ring-inset ${
          Failed ? 'bg-danger-soft text-danger ring-danger-line' : `${style.dot} ring-line-subtle`
        }`}
        aria-hidden
      >
        {Failed ? <XCircle size={13} /> : <Icon size={13} />}
      </span>

      <div className="min-w-0 pb-1">
        <div className="flex flex-wrap items-baseline gap-x-2">
          <span className={`text-xs font-medium ${Failed ? 'text-danger' : style.cls}`}>
            {Failed ? '执行失败' : style.label}
          </span>
          {ev.type === 'tool_call' && (
            <code className="font-mono text-[0.78125rem] text-fg">{ev.tool}</code>
          )}
        </div>

        {/* 各类型的正文 */}
        {ev.type === 'think' && (
          <p className={`mt-0.5 text-sm leading-relaxed ${style.cls}`}>{ev.text}</p>
        )}

        {ev.type === 'tool_call' && ev.args && Object.keys(ev.args).length > 0 && (
          <Collapsible
            text={
              typeof ev.args.code === 'string'
                ? String(ev.args.code)
                : JSON.stringify(ev.args, null, 2)
            }
          />
        )}

        {ev.type === 'observation' && ev.result && (
          <>
            <Collapsible text={ev.result} tone={Failed ? 'error' : 'neutral'} />
            {ev.chart_id && (
              <a
                href={chartUrl(ev.chart_id)}
                target="_blank"
                rel="noreferrer"
                className="group mt-2 inline-block"
                title="点击查看原图"
              >
                <img
                  src={chartUrl(ev.chart_id)}
                  alt="分析图表"
                  className="max-w-sm rounded-lg border border-line bg-paper p-1.5 transition group-hover:border-line-hover group-hover:shadow-sm"
                />
                <span className="mt-1 block text-xs text-fg-muted group-hover:text-fg">
                  点击查看原图 ↗
                </span>
              </a>
            )}
          </>
        )}

        {ev.type === 'error' && <p className="mt-0.5 text-sm">{ev.message}</p>}
        {ev.type === 'stopped' && <p className="mt-0.5 text-sm">原因：{ev.reason}</p>}
      </div>
    </li>
  )
}

/** 从事件时间戳算总耗时。有 start/end 才显示。 */
function duration(events: AgentEvent[]): string | null {
  const ts = events.map((e) => e.ts).filter(Boolean) as string[]
  if (ts.length < 2) return null
  const ms = new Date(ts[ts.length - 1]).getTime() - new Date(ts[0]).getTime()
  if (!Number.isFinite(ms) || ms < 0) return null
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`
}

/**
 * 思考链 —— 本项目的招牌界面。
 *
 * 用户能看见 Agent 每一步在想什么、写了什么代码、报了什么错、怎么改的。
 * 产品意义：别的工具只给结论，这个工具给"结论是怎么来的"。
 */
export default function ThoughtTrail({
  events,
  defaultOpen = true,
}: {
  events: AgentEvent[]
  defaultOpen?: boolean
}) {
  // ⚠️ 用内部 state 而不是受控的 open 属性。
  //    之前写成 <details open={running}>，run 一结束就被强制折叠 ——
  //    用户正看着，它啪一下收起来了。
  const [open, setOpen] = useState(defaultOpen)
  const steps = events.filter((e) => e.type !== 'answer')
  if (steps.length === 0) return null

  const took = duration(steps)

  return (
    <section
      className="my-2.5 overflow-hidden rounded-xl border border-line bg-surface"
      aria-label="Agent 思考过程"
    >
      <button
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center gap-2 px-3.5 py-2.5 text-left transition hover:bg-surface-sunken"
      >
        <span className="text-xs font-medium text-fg-muted">思考过程</span>
        <span className="text-xs text-fg-subtle">·</span>
        <span className="text-xs text-fg-muted">{steps.length} 步</span>
        {took && (
          <>
            <span className="text-xs text-fg-subtle">·</span>
            <span className="text-xs text-fg-muted">{took}</span>
          </>
        )}
        <ChevronDown
          size={15}
          className={`ml-auto text-fg-subtle transition-transform ${open ? '' : '-rotate-90'}`}
          aria-hidden
        />
      </button>

      {open && (
        /* aria-live：新事件出现时屏幕阅读器会播报，而不是默默变化 */
        <ol className="thin-scroll max-h-[32rem] space-y-3.5 overflow-y-auto px-3.5 pb-3.5" aria-live="polite">
          {steps.map((ev, i) => (
            <Step key={ev.seq} ev={ev} last={i === steps.length - 1} />
          ))}
        </ol>
      )}
    </section>
  )
}
