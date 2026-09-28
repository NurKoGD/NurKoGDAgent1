import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ask, stopAnalysis, streamUrl } from '../lib/api'
import { deriveTurns, emptyTurn, TERMINAL } from '../lib/turns'
import type { AgentEvent, Turn } from '../lib/turns'

// 类型和轮次推导都搬去了 lib/turns.ts（那里是纯函数，能单测）。
// 这里**重新导出**，免得下游（ChatPanel / ThoughtTrail）的 import 路径断掉。
export type { AgentEvent, Turn }

/** 订阅哪几种事件。只被下面的 addEventListener 用，所以不跟着搬走。 */
const EVENT_TYPES = [
  'question',
  'think',
  'tool_call',
  'observation',
  'answer',
  'error',
  'stopped',
] as const

export function useAnalysis(sessionId: string | null) {
  const [events, setEvents] = useState<AgentEvent[]>([])
  const [running, setRunning] = useState(false)
  const [connected, setConnected] = useState(false)
  const [loadingHistory, setLoadingHistory] = useState(false)
  // 刚发出、还没在事件流里出现的问题 —— 让界面立刻有反馈，不用等一个来回
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null)

  const esRef = useRef<EventSource | null>(null)
  const lastSeqRef = useRef(0)

  const closeStream = useCallback(() => {
    esRef.current?.close()
    esRef.current = null
    setConnected(false)
  }, [])

  // 切换会话：关连接、清状态、拉历史事件
  useEffect(() => {
    closeStream()
    setEvents([])
    setRunning(false)
    setPendingQuestion(null)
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

  useEffect(() => closeStream, [closeStream])

  const send = useCallback(
    async (question: string) => {
      if (!sessionId || running || !question.trim()) return

      const from = lastSeqRef.current

      // ⚠️ 这里**不清空 events**。
      //    清空的话，前面几轮的对话和思考链就都没了。
      //    新事件会追加在后面，每一轮各自带自己的过程。
      setPendingQuestion(question)
      setRunning(true)

      try {
        await ask(sessionId, question)
      } catch {
        setRunning(false)
        setPendingQuestion(null)
        return
      }

      const es = new EventSource(streamUrl(sessionId, from))
      esRef.current = es
      es.onopen = () => setConnected(true)
      es.onerror = () => setConnected(false)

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

        // 问题事件到了，乐观显示的那条可以撤了（事件流里已经有了）
        if (ev.type === 'question') setPendingQuestion(null)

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

  const stop = useCallback(async () => {
    if (!sessionId || !running) return
    try {
      await stopAnalysis(sessionId)
    } catch {
      setRunning(false)
      closeStream()
    }
  }, [sessionId, running, closeStream])

  const retry = useCallback(
    (question: string) => {
      void send(question)
    },
    [send],
  )

  // 轮次从事件流推导 —— 单一真相来源
  const turns = useMemo(() => {
    const derived = deriveTurns(events)
    if (pendingQuestion) derived.push(emptyTurn(pendingQuestion, true))
    return derived
  }, [events, pendingQuestion])

  return { turns, events, running, connected, loadingHistory, send, stop, retry }
}
