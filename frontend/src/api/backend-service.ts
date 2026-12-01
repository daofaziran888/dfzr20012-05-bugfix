import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  ClauseEvidence,
  EntryRow,
  EvidenceVerification,
  OverviewResult,
  PageResult,
  ReplacementEvidenceResponse,
} from '@/data/types'

export { moduleMeta }
export type { EvidenceVerification, ReplacementEvidenceResponse }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
  evidenceId?: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify(evidenceId ? { action, evidence_id: evidenceId } : { action }),
  })
  return await response.json()
}

export async function fetchReplacementEvidence(id: number): Promise<ReplacementEvidenceResponse> {
  const response = await request(`/api/evidence/replacement/${id}`)
  if (!response.ok) throw new Error('条款证据单读取失败')
  return await response.json()
}

export async function verifyApprovalEvidence(id: number): Promise<EvidenceVerification> {
  const response = await request(`/api/evidence/approval/${id}/verification`)
  if (!response.ok) throw new Error('证据复核请求失败')
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
