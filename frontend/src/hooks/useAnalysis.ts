import { useCallback, useEffect, useRef, useState } from 'react'
import { ask, stopAnalysis, streamUrl } from '../lib/api'

/** 后端产出的事件。字段和后端 backend/events.py 里的一一对应。 */
export interface AgentEvent {
  seq: number
  type: 'think' | 'tool_call' | 'observation' | 'answer' | 'error' | 'stopped'
  ts?: string // 后端给的时间戳，用来算耗时
  text?: string
  tool?: string
  args?: Record<string, unknown>
  ok?: boolean
  result?: string
  chart_id?: string | null
  reason?: string
  message?: string
}

/** 一轮问答。 */
export interface Turn {
  question: string
  answer?: string
}

/** 这三种事件意味着"这一轮结束了"。 */
const TERMINAL = new Set(['answer', 'stopped', 'error'])

const EVENT_TYPES = [
  'think',
  'tool_call',
  'observation',
  'answer',
  'error',
  'stopped',
] as const

/**
 * 管理一次会话的完整流程：提问 → 订阅事件流 → 收结论。
 *
 * 为什么把状态都收在这个 hook 里，而不是拆到各组件？
 *   因为"当前跑到第几步""结论是什么"这些状态在组件之间是共享的，
 *   拆开会出现两处状态不同步的问题。收在一处，只有一个真相。
 */
export function useAnalysis(sessionId: string | null) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [running, setRunning] = useState(false)
  const [connected, setConnected] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)

  const esRef = useRef<EventSource | null>(null)

  // 已经收到的最大 seq。提问时要告诉服务端"我只要这之后的"，
  // 否则服务端会重放整个会话历史，遇到历史里的 answer 就直接关流了。
  const lastSeqRef = useRef(0)

  const closeStream = useCallback(() => {
    esRef.current?.close()
    esRef.current = null
    setConnected(false)
  }, [])

  // 切换会话时：关掉旧连接，清空状态，拉一次历史事件
  useEffect(() => {
    closeStream()
    setTurns([])
    setEvents([])
    setRunning(false)
    lastSeqRef.current = 0

    if (!sessionId) return

    let cancelled = false
    setLoadingHistory(true)
    fetch(`/api/sessions/${sessionId}/events`)
      .then((r) => (r.ok ? r.json() : []))
      .then((rows: { payload: AgentEvent }[]) => {
        if (cancelled) return
        const evs = rows.map((r) => r.payload)
        setEvents(evs)
        // 历史也参与序号推进，这样下一次提问才知道该从哪继续
        lastSeqRef.current = evs.reduce((m, e) => Math.max(m, e.seq), 0)
      })
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) setLoadingHistory(false)
      })

    return () => {
      cancelled = true
    }
  }, [sessionId, closeStream])

  // 组件卸载时一定要关连接，否则 SSE 会一直挂着
  useEffect(() => closeStream, [closeStream])

  const send = useCallback(
    async (question: string) => {
      if (!sessionId || running || !question.trim()) return

      // 先记下"我现在收到哪了"，清空显示之后再订阅时用它当起点。
      // ⚠️ 顺序很重要：必须在 setEvents([]) 之前读。
      const from = lastSeqRef.current

      setEvents([])
      setTurns((prev) => [...prev, { question }])
      setRunning(true)

      try {
        await ask(sessionId, question)
      } catch {
        setRunning(false)
        return
      }

      const es = new EventSource(streamUrl(sessionId, from))
      esRef.current = es
      es.onopen = () => setConnected(true)
      es.onerror = () => setConnected(false)

      // 去重：SSE 重连时可能重复推送同一条事件
      const seen = new Set<number>()

      const handle = (e: MessageEvent) => {
        let ev: AgentEvent
        try {
          ev = JSON.parse(e.data) as AgentEvent
        } catch {
          return
        }
        if (seen.has(ev.seq)) return
        seen.add(ev.seq)
        lastSeqRef.current = Math.max(lastSeqRef.current, ev.seq)

        setEvents((prev) => [...prev, ev])

        // 结论到达时，贴到当前这一轮上
        if (ev.type === 'answer' && ev.text) {
          setTurns((prev) => {
            const next = [...prev]
            const last = next[next.length - 1]
            if (last) next[next.length - 1] = { ...last, answer: ev.text }
            return next
          })
        }

        if (TERMINAL.has(ev.type)) {
          setRunning(false)
          closeStream()
        }
      }

      for (const t of EVENT_TYPES) {
        es.addEventListener(t, handle as EventListener)
      }
      es.addEventListener('done', () => {
        setRunning(false)
        closeStream()
      })
    },
    [sessionId, running, closeStream],
  )

  /** 请求停止。不立刻关流 —— 等服务端把 stopped 事件推过来再关，
   *  这样前端能看到"已停止"这一步，而不是界面突然静默。 */
  const stop = useCallback(async () => {
    if (!sessionId || !running) return
    try {
      await stopAnalysis(sessionId)
    } catch {
      // 停止请求失败也要关掉连接，否则界面会一直转圈
      setRunning(false)
      closeStream()
    }
  }, [sessionId, running, closeStream])

  /** 把上一轮的错误清掉，好让用户重试 */
  const retry = useCallback(
    (question: string) => {
      setTurns((prev) => prev.slice(0, -1)) // 去掉失败的那一轮
      void send(question)
    },
    [send],
  )

  return { turns, events, running, connected, loadingHistory, send, stop, retry }
}
