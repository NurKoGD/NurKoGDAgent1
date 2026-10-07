export type EvidenceItem = Record<string, unknown> & {
  text: string
  status: string
  artifact_ids: string[]
  fact_id?: string
  unit?: string
  label?: string
}

function asEvidenceItems(value: unknown): EvidenceItem[] {
  if (!Array.isArray(value)) return []
  return value
    .filter((item): item is Record<string, unknown> => (
      typeof item === 'object' && item !== null && !Array.isArray(item)
    ))
    .map((item) => {
      const factId = item.fact_id ?? item.metric_id
      const artifactIds = Array.isArray(item.artifact_ids)
        ? item.artifact_ids.filter((id): id is string => typeof id === 'string')
        : []
      return {
        ...item,
        text: String(item.text ?? item.value ?? ''),
        status: String(item.status ?? 'unverified'),
        artifact_ids: artifactIds,
        ...(typeof factId === 'string' ? { fact_id: factId } : {}),
      }
    })
}

function normalizedValue(value: unknown): string {
  const text = String(value ?? '').normalize('NFKC').trim().replace(/\s+/g, ' ')
  const numberPattern = /^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?%?$/
  return numberPattern.test(text) ? text.replace(/,/g, '') : text
}

function factId(item: EvidenceItem): string | undefined {
  const value = item.fact_id ?? item.metric_id
  return typeof value === 'string' ? value : undefined
}

function sameEvidence(left: EvidenceItem, right: EvidenceItem): boolean {
  const leftFactId = factId(left)
  const rightFactId = factId(right)
  if (leftFactId && rightFactId && leftFactId !== rightFactId) return false

  const sharedArtifact = left.artifact_ids.some((id) => right.artifact_ids.includes(id))
  if (sharedArtifact) return true

  return Boolean(
    leftFactId
    && leftFactId === rightFactId
    && normalizedValue(left.text) === normalizedValue(right.text)
    && String(left.unit ?? '') === String(right.unit ?? ''),
  )
}

function mergeSameEvidence(primary: EvidenceItem, supplementary: EvidenceItem): EvidenceItem {
  return {
    ...supplementary,
    ...primary,
    artifact_ids: [...new Set([...primary.artifact_ids, ...supplementary.artifact_ids])],
    // The general fact record has semantic status; do not let a numeric-only
    // compatibility record downgrade it.
    status: primary.status,
    fact_id: factId(primary) ?? factId(supplementary),
    unit: primary.unit ?? supplementary.unit,
    label: primary.label ?? supplementary.label,
  }
}

export function mergeEvidence(
  factEvidence: Array<Record<string, unknown>> = [],
  numericEvidence: Array<Record<string, unknown>> = [],
): EvidenceItem[] {
  const result: EvidenceItem[] = []
  for (const item of [...asEvidenceItems(factEvidence), ...asEvidenceItems(numericEvidence)]) {
    const duplicateIndex = result.findIndex((existing) => sameEvidence(existing, item))
    if (duplicateIndex < 0) {
      result.push(item)
    } else {
      result[duplicateIndex] = mergeSameEvidence(result[duplicateIndex], item)
    }
  }
  return result
}

export function evidenceStatusLabel(status: unknown): string {
  switch (status) {
    case 'computed_exact':
      return '已由代码计算，且与结论对应'
    case 'computed_partial':
      return '部分关键事实已确认'
    case 'computed_coarse':
      return '已找到代码计算结果，但对应关系尚不明确'
    case 'computed':
      return '代码执行产生了这个值，业务含义未单独确认'
    case 'semantic_mismatch':
      return '与已记录的代码事实不一致'
    case 'model_stated':
    case 'unverified':
      return '未找到对应的代码计算证据'
    default:
      return '状态待确认'
  }
}

export function artifactsForEvidence<T extends Record<string, unknown>>(
  evidence: EvidenceItem,
  artifacts: T[] = [],
): T[] {
  const artifactIds = new Set(evidence.artifact_ids)
  return artifacts.filter(
    (artifact) => typeof artifact.id === 'string' && artifactIds.has(artifact.id),
  )
}
