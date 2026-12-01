/** 工作台的记录、分页结果与操作回执。 */

/** 条款证据单：固定命中位置、原句、扫描版本与指纹，随建议和审批一并冻结。 */
export type ClauseEvidence = {
  evidence_id: string
  rule_id: string
  rule_name: string
  risk_level: string
  risk_category: string
  position: string
  original_text: string
  matched_excerpts: string[]
  text_fingerprint: string
  text_version?: string
}

export type EntryValue = string | number | boolean | ClauseEvidence | ClauseEvidence[] | Record<string, unknown> | null | undefined

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: EntryValue
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  requiredFields?: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type ReplacementEvidenceResponse = {
  replacement_id: number
  replacement_code: string
  contract_name: string
  evidence_state: string
  own_evidence_id: string
  candidates: ClauseEvidence[]
}

export type EvidenceVerificationStatus = 'consistent' | 'revised' | 'removed' | 'needs_evidence'

export type EvidenceVerification = {
  ok: boolean
  approval_id: number
  verification: EvidenceVerificationStatus
  message: string
  contract_name?: string
  position?: string
  adopted_scan_id?: number
  latest_scan_id?: number
  adopted_text_version?: string
  latest_text_version?: string
  adopted_fingerprint: string
  latest_fingerprint: string
  adopted_text?: string
  latest_text?: string
  revision_text?: string
  adopted_positions?: string[]
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
