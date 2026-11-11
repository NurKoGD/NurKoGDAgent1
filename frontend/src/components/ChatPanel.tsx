import {
  ArrowDown,
  Calculator,
  Clock,
  Info,
  LoaderCircle,
  RotateCcw,
  Send,
  Sparkles,
  SquareStop,
  TriangleAlert,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useAnalysis, type Turn } from '../hooks/useAnalysis'
import { buildQuestionSuggestions } from '../lib/questionSuggestions'
import { answerStatus } from '../lib/turns'
import type { Schema } from '../lib/api'
import { evidenceDisplayStatus } from '../lib/provenance'
import Markdown from './Markdown'
import ThoughtTrail from './ThoughtTrail'
import ProvenancePanel from './ProvenancePanel'
import ChartResultCard from './ChartResultCard'

/** 空状态：给几个能直接点的例子，而不是一片空白。 */
function Examples({
  onPick,
  suggestions,
}: {
  onPick: (q: string) => void
  suggestions: string[]
}) {
  return (
    <div className="mx-auto max-w-md py-10 text-center">
      <div className="mx-auto mb-3 grid size-11 place-items-center rounded-xl bg-surface-raised">
        <Sparkles size={20} className="text-fg-muted" aria-hidden />
      </div>
      <p className="text-sm text-fg-muted">数据已就绪，问点什么吧</p>
      <p className="mt-1 text-xs text-fg-subtle">Agent 会自己写代码去算，过程全程可见</p>
      <div className="mt-5 flex flex-col gap-2">
        {suggestions.map((ex) => (
          <button
            key={ex}
            onClick={() => onPick(ex)}
            className="rounded-lg border border-line bg-surface px-3.5 py-2.5 text-sm text-fg transition hover:border-line-hover hover:bg-surface-sunken"
          >
            {ex}
          </button>
        ))}
      </div>
    </div>
  )
}

/** 运行中状态条：转圈 + 耗时 + 停止按钮。 */
function RunningBar({ startedAt, onStop }: { startedAt: number; onStop: () => void }) {
  const [secs, setSecs] = useState(0)

  useEffect(() => {
    const t = setInterval(() => setSecs(Math.floor((Date.now() - startedAt) / 1000)), 1000)
    return () => clearInterval(t)
  }, [startedAt])

  return (
    <div className="flex items-center gap-2.5 rounded-lg border border-line bg-surface px-3 py-2">
      <LoaderCircle size={15} className="animate-spin text-fg-muted" aria-hidden />
      <span className="text-xs text-fg-muted">Agent 正在分析…</span>
      <span className="ml-auto inline-flex items-center gap-1 text-xs tabular-nums text-fg-subtle">
        <Clock size={12} aria-hidden />
        {secs}s
      </span>
      <button
        onClick={onStop}
        className="inline-flex items-center gap-1 rounded-md border border-line-strong px-2 py-1 text-xs text-fg transition hover:border-line-hover hover:bg-surface-sunken"
      >
        <SquareStop size={12} aria-hidden />
        停止
      </button>
    </div>
  )
}

/** 一轮问答。 */
function TurnView({
  turn,
  isLast,
  running,
  onRetry,
  onEvidence,
}: {
  turn: Turn
  isLast: boolean
  running: boolean
  onRetry: (q: string) => void
  onEvidence: () => void
}) {
  const errored = !running && turn.steps.some((s) => s.type === 'error')
  const errMsg = turn.steps.find((s) => s.type === 'error')?.message

  return (
    <div className="mb-6 space-y-2">
      {turn.question && (
        <div className="flex justify-end">
          <div className="max-w-[75%] rounded-2xl rounded-br-md bg-emphasis px-3.5 py-2 text-sm leading-relaxed text-on-emphasis">
            {turn.question}
          </div>
        </div>
      )}

      <div className="max-w-[92%]">
        {/* 每一轮都带自己的思考链 —— 现在往回翻也能看到当时的过程 */}
        <ThoughtTrail events={turn.steps} defaultOpen={isLast && running} />

        {turn.pending && (
          <p className="py-2 text-xs text-fg-subtle">已发送，等待 Agent 响应…</p>
        )}

        {turn.answer && (
          <div className="rounded-2xl rounded-bl-md border border-line bg-surface px-4 py-3">
            {/* ── 被步数上限截断的提示 ──
                ⚠️ 必须放在**正文前面**：放后面的话用户已经读完、
                已经信了，再看到提示就晚了。
                这个信号来自 answer 事件自己的 truncated 字段，
                不是靠后面的 stopped 事件 —— 服务端在第一个终态事件
                就结束流，stopped 根本到不了网页端。 */}
            {turn.truncated && (
              <div className="mb-3 flex items-start gap-2 rounded-lg border border-warn-line bg-warn-soft px-2.5 py-2">
                <Info size={13} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                <p className="text-xs leading-relaxed text-warn-strong">
                  <span className="font-medium">已达步数上限。</span>
                  这是 Agent 用已掌握的信息给出的结论，可能不完整。
                </p>
              </div>
            )}
            {turn.recoveryLimited && (
              <div className="mb-3 flex items-start gap-2 rounded-lg border border-warn-line bg-warn-soft px-2.5 py-2">
                <Info size={13} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                <p className="text-xs leading-relaxed text-warn-strong">
                  <span className="font-medium">分析提前收尾。</span>
                  工具连续执行失败，系统停止重复尝试；请检查数据列名或重新提问。
                </p>
              </div>
            )}

            {/* ⚠️ 这里原来用 whitespace-pre-wrap 当纯文本渲染，
                但模型输出的是 Markdown（## 标题 / **粗体** / | 表格 |），
                结果那些符号全成了字面量。交给 Markdown 组件渲染。
                样式在 index.css 的 .md-body 里，全走 token、跟着主题走。 */}
            <div className="text-sm text-fg">
              <Markdown>{turn.answer}</Markdown>
            </div>
            {turn.chartIds.length > 0 && <ChartResultCard chartIds={turn.chartIds} />}
            {turn.evidenceArtifactIds.length > 0 && (
              <button onClick={onEvidence} className="mt-3 inline-flex items-center gap-1.5 border-t border-line pt-2 text-xs text-info hover:underline">
                查看计算证据
              </button>
            )}
            {turn.numericEvidence.length > 0 && (
              <div className="mt-3 border-t border-line pt-2 text-xs">
                <p className="text-fg-muted">数字来源</p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {turn.numericEvidence.map((item, index) => (
                    (() => {
                      const displayStatus = evidenceDisplayStatus(item.status)
                      return (
                    <span
                      key={`${item.text}-${index}`}
                      className={
                        displayStatus === 'computed_exact'
                          ? 'rounded-md border border-ok-line bg-ok-soft px-1.5 py-0.5 text-ok'
                          : displayStatus === 'computed_coarse'
                            ? 'rounded-md border border-line bg-info-soft px-1.5 py-0.5 text-info'
                            : 'rounded-md border border-warn-line bg-warn-soft px-1.5 py-0.5 text-warn-strong'
                      }
                      title={
                        displayStatus === 'computed_exact'
                          ? '数字与已发布指标的业务标签或维度一致'
                          : displayStatus === 'computed_coarse'
                            ? '数字与代码计算产物匹配，但缺少明确的业务语义对齐'
                            : displayStatus === 'semantic_mismatch'
                                ? '数字有计算产物，但业务语义与结论中的描述不一致'
                                : '没有找到对应的代码计算产物，需复核'
                      }
                    >
                      {item.text} · {
                        displayStatus === 'computed_exact'
                          ? '计算且语义一致'
                          : displayStatus === 'computed_coarse'
                            ? '计算得到，语义待确认'
                            : displayStatus === 'semantic_mismatch'
                                ? '计算存在，但语义不一致'
                                : '模型给出，需复核'
                      }
                    </span>
                      )
                    })()
                  ))}
                </div>
              </div>
            )}
            {turn.factEvidence.length > 0 && (
              <div className="mt-3 border-t border-line pt-2 text-xs">
                <p className="text-fg-muted">事实来源</p>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {turn.factEvidence.map((item, index) => (
                    <span
                      key={`${item.fact_id ?? item.text}-${index}`}
                      className={
                        item.status === 'computed_exact'
                          ? 'rounded-md border border-ok-line bg-ok-soft px-1.5 py-0.5 text-ok'
                          : item.status === 'computed_coarse'
                            ? 'rounded-md border border-line bg-info-soft px-1.5 py-0.5 text-info'
                            : 'rounded-md border border-warn-line bg-warn-soft px-1.5 py-0.5 text-warn-strong'
                      }
                      title={item.label ?? item.fact_id ?? '事实证据'}
                    >
                      {item.text}{item.unit ? ` ${item.unit}` : ''} · {
                        item.status === 'computed_exact'
                          ? '计算且语义一致'
                          : item.status === 'computed_coarse'
                            ? '计算得到，语义待确认'
                            : item.status === 'semantic_mismatch'
                              ? '计算存在，但语义不一致'
                              : '模型给出，需复核'
                      }
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* ── 变量代入 ★ 本项目的核心主张 ──
                结论里的数字由代码变量代入，而不是模型自己写。
                状态判定在 lib/turns.ts 的 answerStatus()（纯函数，可测）。
                旧字段仅用于历史事件兼容；新运行使用独立证据面板。 */}

            {answerStatus(turn) === 'substituted' ? (
              /* 完全代入态 */
              <div className="mt-3 flex items-center gap-1.5 border-t border-ok-line pt-2 text-xs text-ok">
                {/* ⚠️ 这里原本是 ShieldCheck（盾牌）—— 拿掉了。
                    盾牌暗示"认证通过"，而这条只断言"数字由代码变量代入"。 */}
                <Calculator size={13} aria-hidden />
                结论正文中 {turn.substitutedCount} 个数字均由代码变量代入（模型未直接书写数字）
              </div>
            ) : answerStatus(turn) === 'none' ? null : (
              <div className="mt-3 border-t border-warn-line pt-2.5 text-xs">
                {/* 降级说明：只有 degraded 才有（legacy 是"没有代入信息"，不是"没代入"）*/}
                {answerStatus(turn) === 'degraded' && (
                  <div className="flex items-start gap-2">
                    <TriangleAlert size={14} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                    <div className="min-w-0 text-warn-strong">
                      <p className="font-medium">这条结论未完全由代码代入</p>
                      {turn.bareNumbers.length > 0 && (
                        <p className="mt-0.5 leading-relaxed">
                          · {turn.bareNumbers.length} 处数字由模型直接写出：
                          <span className="font-mono">{turn.bareNumbers.join('、')}</span>
                        </p>
                      )}
                      {turn.placeholderErrors.length > 0 && (
                        <p className="mt-0.5 leading-relaxed">
                          · {turn.placeholderErrors.length} 个变量取值失败（见正文标注）
                        </p>
                      )}
                    </div>
                  </div>
                )}

                {/* 老核验：degraded 与 legacy 共用。
                    ⚠️ 只在确有未溯源数字时才出现 —— 否则会变成
                    「⚠️ 未完全代入」+「✅ 都可溯源」自相矛盾。 */}
                {turn.unverified.length > 0 && (
                  <div
                    className={
                      answerStatus(turn) === 'degraded'
                        ? 'mt-2 flex items-start gap-2 border-t border-warn-line pt-2'
                        : 'flex items-start gap-2'
                    }
                  >
                    <TriangleAlert size={14} className="mt-0.5 shrink-0 text-warn" aria-hidden />
                    <div className="min-w-0 text-warn-strong">
                      <p className="font-medium">
                        {turn.unverified.length} 个数字未经计算验证：
                        <span className="font-mono">{turn.unverified.join('、')}</span>
                      </p>
                      <p className="mt-0.5 leading-relaxed">
                        这些数字没有出现在任何代码执行输出中，可能由模型推算得出，建议复核。
                      </p>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {errored && (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-danger-line bg-danger-soft px-3.5 py-3"
          >
            <TriangleAlert size={16} className="mt-0.5 shrink-0 text-danger" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="text-sm text-danger-strong">这一轮分析出错了</p>
              {errMsg && (
                <p className="mt-0.5 text-xs break-words text-danger">{errMsg}</p>
              )}
              {turn.question && (
                <button
                  onClick={() => onRetry(turn.question)}
                  className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-danger-line-strong bg-surface px-2.5 py-1 text-xs text-danger transition hover:bg-danger-soft-strong"
                >
                  <RotateCcw size={12} aria-hidden />
                  重试这个问题
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

export default function ChatPanel({
  sessionId,
  schema,
}: {
  sessionId: string
  schema?: Schema | null
}) {
  const { turns, running, loadingHistory, send, stop, retry } = useAnalysis(sessionId)
  const [input, setInput] = useState('')
  const [startedAt, setStartedAt] = useState(0)
  const [evidenceTurn, setEvidenceTurn] = useState<Turn | null>(null)
  const suggestions = buildQuestionSuggestions(schema)

  // 只追踪"用户是否贴着底部"。原来每来一条事件就强制滚到底，
  // 用户想往上翻的时候会被一直拽回来 —— 很烦。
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
  }, [turns.length, atBottom, scrollToBottom])

  // 新一轮开始时直接跳到底，别慢慢滚
  useEffect(() => {
    if (running) {
      setAtBottom(true)
      scrollToBottom(false)
    }
  }, [running, scrollToBottom])

  function submit(text: string) {
    if (!text.trim() || running) return
    setInput('')
    setStartedAt(Date.now())
    void send(text)
  }

  return (
    <div className="relative flex h-full flex-col">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="thin-scroll flex-1 overflow-y-auto px-4 py-5 sm:px-6"
      >
        {/* ⚠️ 限制阅读宽度并居中。
            不限制的话，宽屏上一行文字能拉到 1300px+ ——
            眼睛扫完一行要横跨整个屏幕，读起来非常累。
            人眼舒适的行长大约 60-75 个字符，对应 768px 左右。 */}
        <div className="mx-auto w-full max-w-[var(--reading-width)]">
          {loadingHistory && (
            <div className="space-y-3" aria-busy="true" aria-label="正在载入历史">
              <div className="skeleton h-9 w-40 rounded-lg" />
              <div className="skeleton h-24 w-full rounded-xl" />
            </div>
          )}

          {!loadingHistory && turns.length === 0 && (
            <Examples onPick={submit} suggestions={suggestions} />
          )}

          {!loadingHistory &&
            turns.map((t, i) => (
              <TurnView
                key={i}
                turn={t}
                isLast={i === turns.length - 1}
                running={running}
                onRetry={retry}
                onEvidence={() => setEvidenceTurn(t)}
              />
            ))}

          <div className="h-1" />
        </div>
      </div>

      {evidenceTurn && (
        <ProvenancePanel
          sessionId={sessionId}
          claimIds={evidenceTurn.claimIds}
          artifactIds={evidenceTurn.evidenceArtifactIds}
          onClose={() => setEvidenceTurn(null)}
        />
      )}

      {!atBottom && (
        <button
          onClick={() => scrollToBottom()}
          className="absolute bottom-24 left-1/2 z-10 inline-flex -translate-x-1/2 items-center gap-1.5 rounded-full border border-line-strong bg-surface px-3 py-1.5 text-xs text-fg shadow-md transition hover:bg-surface-sunken"
        >
          <ArrowDown size={13} aria-hidden />
          回到底部
        </button>
      )}

      <div className="shrink-0 border-t border-line bg-surface px-4 py-3 sm:px-6 sm:py-4">
        {/* 输入框和上面的对话列对齐 —— 宽度不一致会显得散 */}
        <div className="mx-auto w-full max-w-[var(--reading-width)]">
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
            className="min-w-0 flex-1 rounded-lg border border-line-strong px-3 py-2.5 text-sm transition placeholder:text-fg-subtle focus:border-line-hover disabled:bg-surface-sunken disabled:text-fg-subtle"
          />
          <button
            type="submit"
            disabled={running || !input.trim()}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-emphasis px-4 py-2.5 text-sm text-on-emphasis transition hover:bg-emphasis-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Send size={14} aria-hidden />
            <span className="hidden sm:inline">发送</span>
          </button>
        </form>
        </div>
      </div>
    </div>
  )
}
