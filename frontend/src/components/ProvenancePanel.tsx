import { ClipboardList, Code2, Database, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { getProvenance, type ProvenanceData } from '../lib/api'

function formatDimensions(dimensions: Record<string, unknown> | undefined) {
  if (!dimensions || Object.keys(dimensions).length === 0) return ''
  return Object.entries(dimensions).map(([key, value]) => `${key}=${String(value)}`).join('，')
}

function numericStatusLabel(status: unknown) {
  if (status === 'computed_exact') return '计算且语义一致'
  if (status === 'computed_coarse') return '计算得到，语义待确认'
  if (status === 'semantic_mismatch') return '计算存在，但语义不一致'
  if (status === 'computed') return '代码计算'
  return '模型给出，需复核'
}

function semanticStatusLabel(status: unknown) {
  if (status === 'computed_exact') return '计算且语义一致'
  if (status === 'computed_coarse') return '计算得到，语义待确认'
  if (status === 'semantic_mismatch') return '计算存在，但语义不一致'
  if (status === 'computed') return '代码计算'
  if (status === 'model_stated') return '模型给出，需复核'
  return String(status ?? '未验证')
}

function metricClaimLabel(claim: Record<string, unknown>) {
  const claims = claim.metric_claims
  if (!Array.isArray(claims) || claims.length === 0) return ''
  return claims.map((item) => `${String(item.metric_id ?? '未知指标')}：${String(item.status ?? '未验证')}`).join('；')
}

export default function ProvenancePanel({ sessionId, onClose }: { sessionId: string; onClose: () => void }) {
  const [data, setData] = useState<ProvenanceData | null>(null)
  useEffect(() => { void getProvenance(sessionId).then(setData).catch(() => setData(null)) }, [sessionId])
  const evidenceCountByClaim = new Map<string, number>()
  for (const evidence of data?.claim_evidence ?? []) {
    const claimId = String(evidence.claim_id ?? '')
    evidenceCountByClaim.set(claimId, (evidenceCountByClaim.get(claimId) ?? 0) + 1)
  }
  return (
    <aside className="fixed inset-y-0 right-0 z-30 w-full max-w-xl overflow-y-auto border-l border-line bg-surface px-5 py-5 shadow-xl" aria-label="结论证据">
      <div className="flex items-center justify-between border-b border-line pb-3"><div className="flex items-center gap-2 text-sm font-medium text-fg-strong"><ClipboardList size={16} /> 结论证据</div><button onClick={onClose} className="rounded-md p-1.5 text-fg-muted hover:bg-surface-sunken" title="关闭证据面板" aria-label="关闭证据面板"><X size={16} /></button></div>
      {!data ? <p className="py-6 text-sm text-fg-muted">正在载入证据…</p> : <div className="space-y-5 py-4">
        <section><h3 className="flex items-center gap-2 text-xs font-medium text-fg-muted"><Database size={14} /> 数据集版本</h3><p className="mt-2 break-all font-mono text-xs text-fg">{String(data.dataset_snapshots[0]?.file_hash ?? '未记录')}</p></section>
        <section><h3 className="text-xs font-medium text-fg-muted">结论</h3>{data.claims.length === 0 ? <p className="mt-2 text-sm text-fg-muted">暂无结构化结论</p> : data.claims.map((claim) => <div key={String(claim.id)} className="mt-2 rounded-lg border border-line bg-surface-sunken p-3 text-sm text-fg"><p>{String(claim.text)}</p><p className="mt-1 text-xs text-fg-muted">状态：{String(claim.status)} · 语义：{semanticStatusLabel(claim.semantic_status)} · 证据：{String(evidenceCountByClaim.get(String(claim.id)) ?? 0)} 个产物</p>{Array.isArray(claim.metric_ids) && claim.metric_ids.length > 0 && <p className="mt-1 text-xs text-fg-muted">指标：{(claim.metric_ids as unknown[]).map(String).join('、')}</p>}{metricClaimLabel(claim) && <p className="mt-1 text-xs text-fg-muted">指标校验：{metricClaimLabel(claim)}</p>}{Array.isArray(claim.numeric_evidence) && <div className="mt-2 space-y-1 border-t border-line pt-2">{(claim.numeric_evidence as Array<Record<string, unknown>>).map((item, index) => <p key={`${String(item.text)}-${index}`} className={item.status === 'computed' || item.status === 'computed_exact' ? 'text-xs text-ok' : item.status === 'computed_coarse' ? 'text-xs text-info' : 'text-xs text-warn-strong'}>{String(item.text)} · {numericStatusLabel(item.status)}</p>)}</div>}</div>)}</section>
        <section><h3 className="flex items-center gap-2 text-xs font-medium text-fg-muted"><Code2 size={14} /> 执行与产物</h3>{data.executions.map((execution) => <div key={String(execution.id)} className="mt-2 rounded-lg border border-line p-3"><p className="text-xs font-medium text-fg">{String(execution.tool_name)} · {String(execution.status)}</p><pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-xs text-fg-muted">{String(execution.code)}</pre>{data.artifacts.filter((artifact) => artifact.execution_id === execution.id).map((artifact) => {
          const dimensions = formatDimensions(artifact.dimensions)
          const isMetric = artifact.kind === 'metric' || artifact.metric_id
          return <div key={String(artifact.id)} className="mt-2 rounded-md border border-line bg-surface-sunken p-2 text-xs text-fg-muted">
            <p className="font-medium text-fg">{isMetric ? (artifact.label || artifact.name) : `产物 ${artifact.name}`}</p>
            <p className="mt-1">值：{String(artifact.value_preview ?? '未记录')}{artifact.unit ? ` ${artifact.unit}` : ''} · 溯源质量：{String(artifact.lineage_quality ?? '未记录')}</p>
            {artifact.metric_id && <p className="mt-1">指标 ID：{artifact.metric_id}</p>}
            {dimensions && <p className="mt-1">维度：{dimensions}</p>}
            {artifact.formula && <p className="mt-1 break-words">公式：{artifact.formula}</p>}
            {artifact.source_columns && artifact.source_columns.length > 0 && <p className="mt-1">来源列：{artifact.source_columns.join('、')}</p>}
          </div>
        })}</div>)}</section>
      </div>}
    </aside>
  )
}
