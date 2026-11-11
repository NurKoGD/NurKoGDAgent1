// 事件流 → 对话轮次。**纯函数，不依赖 React。**
//
// 为什么从 useAnalysis.ts 里抽出来？
//   这段逻辑本来是埋在 Hook 里的，因为依赖 React 所以测不了。
//   而字段映射（`unverified_minor` → `unverifiedMinor` 这类）
//   是**最容易静默写错**的地方 —— 写错了类型检查不会报，
//   界面上只是少显示一块，没人会立刻发现。
//   抽成独立模块后 `node --test` 直接就能测。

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
  // 历史兼容字段；新运行使用 claims/evidence_artifact_ids。
  unverified?: string[]
  unverified_minor?: string[]
  verified_count?: number
  // 结论是被步数上限截断的（只是部分结论）。
  // ⚠️ 这个信号必须走 answer 事件，不能靠后面那个 stopped 事件 ——
  //    服务端在第一个终态事件就结束 SSE 流，answer 在前，stopped 到不了这里。
  truncated?: boolean
  recovery_limited?: boolean
  // ── 变量代入（只出现在 answer 事件上）──
  // 历史兼容字段；新运行不再在答案出口做变量代入。
  substituted_count?: number
  placeholder_errors?: string[]
  bare_numbers?: string[]
  revisions?: number
  claims?: Array<Record<string, unknown>>
  evidence_artifact_ids?: string[]
  numeric_evidence?: Array<{ text: string; status: 'computed' | 'computed_exact' | 'computed_coarse' | 'semantic_mismatch' | 'model_stated' | 'unverified'; artifact_ids: string[]; metric_id?: string; metric_ids?: string[] }>
  fact_evidence?: FactEvidence[]
}

export interface FactEvidence {
  text: string
  status: string
  artifact_ids: string[]
  fact_id?: string
  fact_type?: string
  label?: string
  unit?: string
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
  recoveryLimited: boolean
  /** 由代码变量代入的数字有几个 —— 全部合格时显示绿条 */
  substitutedCount: number
  /** 代入失败的占位符 */
  placeholderErrors: string[]
  /** 模型自己直接写出来的阿拉伯数字 */
  bareNumbers: string[]
  /** 本轮按生成顺序去重后的图表 ID */
  chartIds: string[]
  /** 本轮 answer 事件生成的结构化结论 ID */
  claimIds: string[]
  claims: Array<Record<string, unknown>>
  evidenceArtifactIds: string[]
  numericEvidence: Array<{ text: string; status: 'computed' | 'computed_exact' | 'computed_coarse' | 'semantic_mismatch' | 'model_stated' | 'unverified'; artifact_ids: string[]; metric_id?: string; metric_ids?: string[] }>
  factEvidence: FactEvidence[]
}

/** 空的一轮（问题事件刚到时还没答案）。 */
export function emptyTurn(question: string, pending = false): Turn {
  return {
    question,
    steps: [],
    unverified: [],
    unverifiedMinor: [],
    verifiedCount: 0,
    truncated: false,
    recoveryLimited: false,
    substitutedCount: 0,
    placeholderErrors: [],
    bareNumbers: [],
    chartIds: [],
    claimIds: [],
    claims: [],
    evidenceArtifactIds: [],
    numericEvidence: [],
    factEvidence: [],
    pending,
  }
}

/** 这三种事件意味着"这一轮结束了"。 */
export const TERMINAL = new Set(['answer', 'stopped', 'error'])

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
export function deriveTurns(events: AgentEvent[]): Turn[] {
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
      cur.recoveryLimited = e.recovery_limited ?? false
      cur.substitutedCount = e.substituted_count ?? 0
      cur.placeholderErrors = e.placeholder_errors ?? []
      cur.bareNumbers = e.bare_numbers ?? []
      cur.claimIds = (e.claims ?? [])
        .map((claim) => claim.id)
        .filter((id): id is string => typeof id === 'string')
      cur.claims = e.claims ?? []
      cur.evidenceArtifactIds = e.evidence_artifact_ids ?? []
      cur.numericEvidence = e.numeric_evidence ?? []
      cur.factEvidence = e.fact_evidence ?? []
    } else {
      if (typeof e.chart_id === 'string' && !cur.chartIds.includes(e.chart_id)) {
        cur.chartIds.push(e.chart_id)
      }
      cur.steps.push(e)
    }
  }

  return turns
}

/** 结论下方那条状态条该显示什么。 */
export type AnswerStatus =
  | 'substituted' // 全部由代码变量代入 —— 绿条
  | 'degraded'    // 未完全代入（有裸数字或取值失败）—— 警告 + 老核验
  | 'legacy'      // 老数据：没有代入信息，但老核验有话说 —— 老核验条
  | 'none'        // 没什么可显示的

/**
 * 判断该显示哪种状态条。
 *
 * **为什么抽成纯函数**：判断原本写在 ChatPanel 的 JSX 里，根本测不了 ——
 * 而下面 `legacy` 那条分支就是这么漏出去的（终审 I-2）。
 *
 * ⚠️ `legacy` 这条**不能省**：本功能上线前落库的 answer 事件
 * 没有 substituted_count / bare_numbers / placeholder_errors，
 * 但 unverified 是有值的。少了它，「这条结论有几个数字要复核」
 * 会在**存量数据上静默消失** —— 而那正是本产品的核心信号。
 */
export function answerStatus(t: Turn): AnswerStatus {
  if (t.placeholderErrors.length > 0 || t.bareNumbers.length > 0) return 'degraded'
  if (t.substitutedCount > 0) return 'substituted'
  if (t.unverified.length > 0) return 'legacy'
  return 'none'
}

export function semanticStatusLabel(status: unknown): string {
  if (status === 'computed_exact') return '代码算出，且含义与结论对应'
  if (status === 'computed_partial') return '部分关键事实已确认，建议检查其余内容'
  if (status === 'computed_coarse' || status === 'computed') {
    return '找到代码结果，但与结论的对应关系待核对'
  }
  if (status === 'semantic_mismatch') return '代码记录与结论不一致，建议核对'
  if (status === 'model_stated' || status === 'unverified') {
    return '未找到对应代码结果，建议复核'
  }
  return String(status ?? '证据状态待确认')
}
