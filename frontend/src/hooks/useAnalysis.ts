import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ask, stopAnalysis, streamUrl } from '../lib/api'

/** 后端产出的事件。字段和后端 backend/events.py 里的一一对应。 */
export interface AgentEvent {
  seq: number
  type: 'question' | 'think' | 'tool_call' | 'observation' | 'answer' | 'error' | 'stopped'
  ts?: string
  text?: string
  tool?: string
  args?: Record<string, unknown>
  ok?: boolean
  result?: string
  chart_id?: string | null
  reason?: string
  message?: string
  // ── 数字核验（只出现在 answer 事件上）──
  // 结论里的数字，哪些算过、哪些是模型自己推的。见 backend/audit.py
  unverified?: string[]
  unverified_minor?: string[]
  verified_count?: number
  // 结论是被步数上限截断的（只是部分结论）。
  // ⚠️ 这个信号必须走 answer 事件，不能靠后面那个 stopped 事件 ——
  //    服务端在第一个终态事件就结束 SSE 流，answer 在前，stopped 到不了这里。
  truncated?: boolean
}

/** 一轮问答：问什么、Agent 怎么做的、答什么。 */
export interface Turn {
  question: string
  answer?: string
  steps: AgentEvent[]
  /** 乐观添加、还没被事件流确认的那一轮 */
  pending?: boolean
  /** 没有出处的数字 —— 需要用户留意 */
  unverified: string[]
  /** 没有出处的小整数（通常只是计数，不影响结论） */
  unverifiedMinor: string[]
  /** 找到出处的数字有几个 */
  verifiedCount: number
  /** 结论被步数上限截断，只是部分结论 */
  truncated: boolean
}

/** 空的一轮（问题事件刚到时还没答案）。 */
function emptyTurn(question: string, pending = false): Turn {
  return {
    question,
    steps: [],
    unverified: [],
    unverifiedMinor: [],
    verifiedCount: 0,
    truncated: false,
    pending,
  }
}

/** 这三种事件意味着"这一轮结束了"。 */
const TERMINAL = new Set(['answer', 'stopped', 'error'])

const EVENT_TYPES = [
  'question',
  'think',
  'tool_call',
  'observation',
  'answer',
  'error',
  'stopped',
] as const

/**
 * 从事件流还原出对话轮次。
 *
 * **为什么这么做，而不是在前端单独维护一份 turns 数组？**
 *   因为那样会有两个真相来源：本地数组和事件流。切回历史会话时，
 *   本地数组是空的，你就只看到一堆没有问题的思考步骤
 *   —— 用户问过什么全丢了。
 *
 * 现在事件流是自描述的（QuestionEvent 开头，AnswerEvent 结尾），
 * 前端只要按 question 切分就能还原出完整历史。**实时和历史走同一条代码路径。**
 */
function deriveTurns(events: AgentEvent[]): Turn[] {
  const turns: Turn[] = []

  for (const e of events) {
    if (e.type === 'question') {
      turns.push(emptyTurn(e.text ?? ''))
      continue
    }

    // 兜底：老数据（加 QuestionEvent 之前存的）没有 question 事件
    if (turns.length === 0) turns.push(emptyTurn(''))

    const cur = turns[turns.length - 1]
    if (e.type === 'answer') {
      cur.answer = e.text
      cur.unverified = e.unverified ?? []
      cur.unverifiedMinor = e.unverified_minor ?? []
      cur.verifiedCount = e.verified_count ?? 0
      cur.truncated = e.truncated ?? false
    } else {
      cur.steps.push(e)
    }
  }

  return turns
}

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
