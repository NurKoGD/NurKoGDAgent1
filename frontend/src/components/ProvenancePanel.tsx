import { ClipboardList, Code2, Database, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getProvenance, type ProvenanceData } from '../lib/api'
import {
  artifactsForEvidence,
  claimStatusLabel,
  evidenceDisplayStatus,
  evidenceStatusLabel,
  mergeEvidence,
  selectProvenanceClaims,
  type EvidenceItem,
} from '../lib/provenance'

function formatDimensions(dimensions: unknown) {
  if (!dimensions || typeof dimensions !== 'object' || Array.isArray(dimensions)) return ''
  return Object.entries(dimensions as Record<string, unknown>)
    .map(([key, value]) => `${key}=${String(value)}`)
    .join('，')
}

function evidenceStatusClass(status: unknown) {
  const displayStatus = evidenceDisplayStatus(status)
  if (displayStatus === 'computed_exact') return 'text-xs text-ok'
  if (displayStatus === 'computed_partial' || displayStatus === 'computed_coarse') return 'text-xs text-info'
  return 'text-xs text-warn-strong'
}

function evidenceTitle(evidence: EvidenceItem) {
  const value = `${evidence.text}${evidence.unit ? ` ${String(evidence.unit)}` : ''}`
  return evidence.label ? `${String(evidence.label)}：${value}` : value
}

function EvidenceDetails({
  evidence,
  data,
}: {
  evidence: EvidenceItem[]
  data: ProvenanceData
}) {
  const artifactIds = [...new Set(evidence.flatMap((item) => item.artifact_ids))]
  const artifacts = artifactsForEvidence(
    { text: '', status: 'unverified', artifact_ids: artifactIds },
    data.artifacts,
  )
  if (artifacts.length === 0) return null

  const executionIds = new Set(artifacts.map((artifact) => String(artifact.execution_id)))
  const executions = data.executions.filter((execution) => executionIds.has(String(execution.id)))

  return (
    <details className="mt-3 rounded-md border border-line bg-surface px-3 py-2">
      <summary className="flex cursor-pointer items-center gap-2 text-xs font-medium text-fg">
        <Code2 size={14} />
        查看计算过程和来源
      </summary>
      <div className="mt-3 space-y-3">
        {executions.map((execution) => {
          const executionArtifacts = artifacts.filter(
            (artifact) => artifact.execution_id === execution.id,
          )
          return (
            <div key={String(execution.id)} className="rounded-md border border-line p-2">
              <p className="text-xs font-medium text-fg">
                {String(execution.tool_name ?? '工具执行')} · {String(execution.status ?? '状态未知')}
              </p>
              <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words text-xs text-fg-muted">
                {String(execution.code ?? '未记录执行代码')}
              </pre>
              {executionArtifacts.map((artifact) => {
                const dimensions = formatDimensions(artifact.dimensions)
                const requiredDimensions = formatDimensions(artifact.required_dimensions)
                const contextDimensions = formatDimensions(artifact.context_dimensions)
                return (
                  <div
                    key={String(artifact.id)}
                    className="mt-2 rounded-md bg-surface-sunken p-2 text-xs text-fg-muted"
                  >
                    <p className="font-medium text-fg">
                      {String(artifact.label || artifact.name || '计算产物')}
                    </p>
                    <p className="mt-1">
                      值：{String(artifact.value_preview ?? '未记录')}
                      {artifact.unit ? ` ${artifact.unit}` : ''}
                      {' · '}溯源质量：{String(artifact.lineage_quality ?? '未记录')}
                    </p>
                    {artifact.fact_id && (
                      <p className="mt-1">
                        事实 ID：{artifact.fact_id}
                        {artifact.fact_type ? ` · 类型：${artifact.fact_type}` : ''}
                      </p>
                    )}
                    {dimensions && <p className="mt-1">维度：{dimensions}</p>}
                    {requiredDimensions && (
                      <p className="mt-1">必要维度：{requiredDimensions}</p>
                    )}
                    {contextDimensions && (
                      <p className="mt-1">上下文维度：{contextDimensions}</p>
                    )}
                    {artifact.formula && (
                      <p className="mt-1 break-words">公式：{artifact.formula}</p>
                    )}
                    {artifact.source_columns && artifact.source_columns.length > 0 && (
                      <p className="mt-1">来源列：{artifact.source_columns.join('、')}</p>
                    )}
                  </div>
                )
              })}
            </div>
          )
        })}
      </div>
    </details>
  )
}

export default function ProvenancePanel({
  sessionId,
  claimIds,
  artifactIds,
  onClose,
}: {
  sessionId: string
  claimIds: string[]
  artifactIds: string[]
  onClose: () => void
}) {
  const [data, setData] = useState<ProvenanceData | null>(null)
  useEffect(() => {
    void getProvenance(sessionId).then(setData).catch(() => setData(null))
  }, [sessionId])

  const selectedClaims = data
    ? selectProvenanceClaims(data.claims, claimIds, artifactIds, data.claim_evidence)
    : []

  return (
    <aside
      className="fixed inset-y-0 right-0 z-30 w-full max-w-xl overflow-y-auto border-l border-line bg-surface px-5 py-5 shadow-xl"
      aria-label="结论证据"
    >
      <div className="flex items-center justify-between border-b border-line pb-3">
        <div className="flex items-center gap-2 text-sm font-medium text-fg-strong">
          <ClipboardList size={16} />
          结论证据
        </div>
        <button
          onClick={onClose}
          className="rounded-md p-1.5 text-fg-muted hover:bg-surface-sunken"
          title="关闭证据面板"
          aria-label="关闭证据面板"
        >
          <X size={16} />
        </button>
      </div>
      {!data ? (
        <p className="py-6 text-sm text-fg-muted">正在载入证据…</p>
      ) : (
        <div className="space-y-5 py-4">
          <section>
            <h3 className="flex items-center gap-2 text-xs font-medium text-fg-muted">
              <Database size={14} />
              数据集版本
            </h3>
            <p className="mt-2 break-all font-mono text-xs text-fg">
              {String(data.dataset_snapshots[0]?.file_hash ?? '未记录')}
            </p>
          </section>
          <p className="rounded-md bg-surface-sunken p-3 text-xs text-fg-muted">
            当前仅展示你点击的这一轮结论对应的证据。结论状态概括整条结论的证据覆盖情况；
            每条关键事实的状态说明它是否找到对应代码结果、含义是否匹配。
            看到“待核对”时，请展开下方计算依据，重点检查执行代码、事实标签、维度、单位和来源列。
            这些记录不独立证明公式或业务口径一定正确。
          </p>
          <section>
            <h3 className="text-xs font-medium text-fg-muted">结论与关键事实</h3>
            {selectedClaims.length === 0 ? (
              <p className="mt-2 text-sm text-fg-muted">
                本轮没有可定位的结构化证据；不会显示其他轮次的结论。
              </p>
            ) : (
              selectedClaims.map((claim) => {
                const evidence = mergeEvidence(
                  Array.isArray(claim.fact_evidence)
                    ? claim.fact_evidence as Array<Record<string, unknown>>
                    : [],
                  Array.isArray(claim.numeric_evidence)
                    ? claim.numeric_evidence as Array<Record<string, unknown>>
                    : [],
                )
                return (
                  <div
                    key={String(claim.id)}
                    className="mt-2 rounded-lg border border-line bg-surface-sunken p-3 text-sm text-fg"
                  >
                    <p>{String(claim.text ?? '')}</p>
                    <p className="mt-1 text-xs text-fg-muted">
                      结论状态：{claimStatusLabel(claim.semantic_status)}
                    </p>
                    {evidence.length === 0 ? (
                      <p className="mt-2 text-xs text-fg-muted">
                        暂无可关联的关键事实；这不等于结论一定错误。
                      </p>
                    ) : (
                      <>
                        <div className="mt-2 space-y-1 border-t border-line pt-2">
                          <p className="text-xs font-medium text-fg-muted">关键事实</p>
                          {evidence.map((item, index) => (
                            <p
                              key={`${item.fact_id ?? item.text}-${index}`}
                              className={evidenceStatusClass(item.status)}
                            >
                              {evidenceTitle(item)} · {evidenceStatusLabel(item.status)}
                            </p>
                          ))}
                        </div>
                        <EvidenceDetails evidence={evidence} data={data} />
                      </>
                    )}
                  </div>
                )
              })
            )}
          </section>
        </div>
      )}
    </aside>
  )
}
