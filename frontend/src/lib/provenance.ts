export type EvidenceItem = Record<string, unknown> & {
  text: string
  status: string
  artifact_ids: string[]
  fact_id?: string
  unit?: string
  label?: string
}

/**
 * 按当前对话轮次筛选会话级 provenance 返回的 claims。
 *
 * 后端接口按 session 返回数据，但“查看计算证据”是轮次级操作。
 * 优先使用 answer 事件中的 claim ID；旧事件没有 claim ID 时，
 * 才使用该轮携带的 artifact ID 做兼容兜底。没有定位信息时返回空，
 * 绝不把整个会话的 claims 当成本轮证据。
 */
export function selectProvenanceClaims(
  claims: Array<Record<string, unknown>> = [],
  claimIds: string[] = [],
  artifactIds: string[] = [],
  claimEvidence: Array<Record<string, unknown>> = [],
): Array<Record<string, unknown>> {
  if (claimIds.length > 0) {
    const ids = new Set(claimIds.map(String))
    return claims.filter((claim) => ids.has(String(claim.id)))
  }

  if (artifactIds.length === 0) return []
  const artifacts = new Set(artifactIds.map(String))
  const artifactsByClaim = new Map<string, Set<string>>()
  for (const relation of claimEvidence) {
    const claimId = relation.claim_id
    const artifactId = relation.artifact_id
    if (claimId == null || artifactId == null) continue
    const ids = artifactsByClaim.get(String(claimId)) ?? new Set<string>()
    ids.add(String(artifactId))
    artifactsByClaim.set(String(claimId), ids)
  }

  return claims.filter((claim) => {
    const referencedArtifacts = new Set<string>()
    const relatedArtifacts = artifactsByClaim.get(String(claim.id))
    if (relatedArtifacts) {
      for (const id of relatedArtifacts) referencedArtifacts.add(id)
    }
    const collect = (value: unknown) => {
      if (!Array.isArray(value)) return
      for (const item of value) {
        if (typeof item === 'string' || typeof item === 'number') {
          referencedArtifacts.add(String(item))
        } else if (item && typeof item === 'object' && !Array.isArray(item)) {
          const ids = (item as Record<string, unknown>).artifact_ids
          if (Array.isArray(ids)) {
            for (const id of ids) {
              if (typeof id === 'string' || typeof id === 'number') {
                referencedArtifacts.add(String(id))
              }
            }
          }
        }
      }
    }

    collect(claim.evidence)
    collect(claim.artifact_ids)
    collect(claim.fact_evidence)
    collect(claim.numeric_evidence)
    collect(claim.metric_claims)
    return [...referencedArtifacts].some((id) => artifacts.has(id))
  })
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

/** 将旧版 `computed` 映射为当前产品可对用户承诺的展示状态。 */
export function evidenceDisplayStatus(status: unknown): string {
  return status === 'computed' ? 'computed_coarse' : String(status ?? 'unverified')
}

export function evidenceStatusLabel(status: unknown): string {
  switch (evidenceDisplayStatus(status)) {
    case 'computed_exact':
      return '代码算出，且含义与这条事实对应'
    case 'computed_partial':
      return '只有部分内容已确认，建议检查其余事实'
    case 'computed_coarse':
      return '找到代码结果，但它与这条结论的对应关系待核对'
    case 'semantic_mismatch':
      return '与代码记录的事实不一致，建议核对'
    case 'model_stated':
    case 'unverified':
      return '未找到对应代码结果，建议核对'
    default:
      return '状态待确认'
  }
}

/** 结论级摘要；它描述整条 Claim 的覆盖情况，不替代单项事实状态。 */
export function claimStatusLabel(status: unknown): string {
  switch (evidenceDisplayStatus(status)) {
    case 'computed_exact':
      return '本条结论中的关键事实都找到了对应的代码结果'
    case 'computed_partial':
      return '本条结论只有部分关键事实找到代码结果，建议检查其余内容'
    case 'computed_coarse':
      return '找到代码结果，但它与本条结论的对应关系待核对'
    case 'semantic_mismatch':
      return '代码记录与本条结论不一致，建议核对'
    case 'model_stated':
    case 'unverified':
      return '未找到本条结论对应的代码结果，建议复核'
    default:
      return '本条结论的证据状态待确认'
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
