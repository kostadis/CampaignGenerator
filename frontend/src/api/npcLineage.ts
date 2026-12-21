/**
 * Client for `/api/summary-native/npc-lineage` (spec 050 UI follow-up, #697).
 *
 * Thin by design (Principle VI): every function maps to one subprocess route.
 * Nothing is cached in browser storage (Principle IX); callers re-read from disk
 * after every mutation.
 */
import { ApiError, apiFetch } from './client'
import type { NpcPublicationDestination, NpcPublicationResult } from './delta'

export const LINEAGE_BASE = '/api/summary-native/npc-lineage'

export interface LineageChainNode {
  slug: string
  published_sha256?: string
  observed_sha256?: string
  run?: string
  range?: string
  lineage_plan?: string
}

export interface RetiredRecord {
  plan_id?: string | null
  slug: string
  reason?: string | null
  run?: string | null
  range?: string | null
}

export interface PublishedSlugSummary {
  slug: string
  range?: string | null
  run?: string | null
  live_patched: boolean | null
  has_predecessor: boolean
}

export interface SavedLineagePlan {
  plan_id: string
  kind: 'rename' | 'retire'
  old_slug: string
  new_slug: string | null
  new_name: string | null
  reason: string | null
  applied: boolean
}

export interface LineageStatus {
  lineage: Record<string, LineageChainNode[]>
  retired: RetiredRecord[]
  corrections?: { slug: string; cause: { kind: string; reference: string }; receipt: string }[]
  published_slugs: PublishedSlugSummary[]
  plans: SavedLineagePlan[]
  destination_configured: boolean
}

export interface LineagePlanChecks {
  bytes_and_log: string
  lineage_signoff: string
  draft_signoff: string
  destination_configured: boolean
}

export interface LineagePlanDetail {
  plan_id: string
  kind: 'rename' | 'retire'
  plan_sha256: string
  reason: string | null
  old: {
    slug: string
    file_sha256: string
    body_sha256?: string
    live_patched: boolean
    log_entry?: Record<string, unknown>
  }
  new?: {
    slug: string
    name: string
    range_dir?: string
    draft_sha256?: string
    body_sha256?: string
  } | null
  checks: LineagePlanChecks
  lineage_preview: LineageChainNode[]
  diff: string | null
  diff_error: string | null
}

export interface LineagePlanCreated {
  plan_id: string
  kind: 'rename' | 'retire'
  plan_path?: string
  [key: string]: unknown
}

export interface LineageReviewCreated {
  review_id: string
  item_id: string
  [key: string]: unknown
}

export interface LineageSignResult {
  plan_id: string
  signed: boolean
  [key: string]: unknown
}

export interface LocalPublishResult {
  plan_id: string
  already_applied?: boolean
  retired: { slug: string; reason?: string | null; [key: string]: unknown }
  successor?: { slug: string; published_sha256?: string; [key: string]: unknown } | null
  [key: string]: unknown
}

export interface RemoteLineagePreview {
  plan_id?: string
  preview_sha256: string
  published?: boolean
  old: { slug: string; live_patched?: boolean; [key: string]: unknown }
  new?: { slug: string; name?: string; [key: string]: unknown } | null
  destination: NpcPublicationDestination
  baseline: { revision: string; [key: string]: unknown }
}

export interface RenamePlanRequest {
  old: string
  name: string
  since: number
  until: number
  npc_root?: string
  reason?: string
}

export interface RetirePlanRequest {
  old: string
  reason: string
}

function errorMessage(error: unknown): string {
  if (error instanceof ApiError && error.data && typeof error.data === 'object') {
    const d = error.data as Record<string, unknown>
    if (typeof d.error === 'string' && d.error) return d.error
    if (typeof d.message === 'string' && d.message) return d.message
    if (typeof d.detail === 'string' && d.detail) return d.detail
  }
  return error instanceof Error ? error.message : String(error)
}

async function readLineage<T>(path: string, options?: RequestInit): Promise<T> {
  try {
    return await apiFetch<T>(path, options)
  } catch (error) {
    if (error instanceof ApiError) {
      throw new ApiError(error.status, error.data, errorMessage(error))
    }
    throw error
  }
}

function postLineage<T>(path: string, body: unknown = {}): Promise<T> {
  return readLineage<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
  })
}

const planUrl = (planId: string) => `${LINEAGE_BASE}/plans/${encodeURIComponent(planId)}`

export function fetchLineageStatus(slug?: string): Promise<LineageStatus> {
  const q = slug && slug.trim() ? `?slug=${encodeURIComponent(slug.trim())}` : ''
  return readLineage<LineageStatus>(`${LINEAGE_BASE}/status${q}`)
}

export function createRenamePlan(req: RenamePlanRequest): Promise<LineagePlanCreated> {
  const body: Record<string, unknown> = {
    old: req.old,
    name: req.name,
    since: req.since,
    until: req.until,
  }
  if (req.npc_root?.trim()) body.npc_root = req.npc_root.trim()
  if (req.reason?.trim()) body.reason = req.reason.trim()
  return postLineage<LineagePlanCreated>(`${LINEAGE_BASE}/plans/rename`, body)
}

export function createRetirePlan(req: RetirePlanRequest): Promise<LineagePlanCreated> {
  return postLineage<LineagePlanCreated>(`${LINEAGE_BASE}/plans/retire`, {
    old: req.old,
    reason: req.reason,
  })
}

export function fetchLineagePlan(planId: string): Promise<LineagePlanDetail> {
  return readLineage<LineagePlanDetail>(planUrl(planId))
}

export function createLineageReview(planId: string): Promise<LineageReviewCreated> {
  return postLineage<LineageReviewCreated>(`${planUrl(planId)}/review`, {})
}

export function signLineagePlan(planId: string, reviewer: string): Promise<LineageSignResult> {
  return postLineage<LineageSignResult>(`${planUrl(planId)}/sign`, { reviewer })
}

export function publishLineageLocal(planId: string): Promise<LocalPublishResult> {
  return postLineage<LocalPublishResult>(`${planUrl(planId)}/publish`, {})
}

export function previewLineageRemote(planId: string): Promise<RemoteLineagePreview> {
  return postLineage<RemoteLineagePreview>(`${planUrl(planId)}/remote/preview`, {})
}

export async function confirmLineageRemote(planId: string, previewSha: string): Promise<NpcPublicationResult> {
  try {
    return await postLineage<NpcPublicationResult>(`${planUrl(planId)}/remote/confirm`, {
      preview_sha: previewSha,
    })
  } catch (error) {
    if (error instanceof ApiError && error.data && typeof error.data === 'object') {
      const data = error.data as Record<string, unknown>
      if (typeof data.publication_status === 'string') {
        return data as unknown as NpcPublicationResult
      }
      if (data.data && typeof data.data === 'object') {
        const inner = data.data as Record<string, unknown>
        if (typeof inner.publication_status === 'string') {
          return inner as unknown as NpcPublicationResult
        }
      }
    }
    throw error
  }
}

export interface CorrectionMember {
  slug: string
  draft: string
}

export interface CorrectionSelection {
  members: CorrectionMember[]
  cause_kind: 'summary' | 'gm-ruling'
  cause_ref: string
}

export interface CorrectionPreview {
  preview_sha256: string
  head: string
  destination: NpcPublicationDestination
  cause: { kind: string; reference: string }
  members: (CorrectionMember & { diff: string; approval: { review_id: string } })[]
}

const correctionBase = `${LINEAGE_BASE}/corrections`
export const prepareCorrectionCustody = (members: CorrectionMember[]) =>
  postLineage(`${correctionBase}/custody`, { members })
export const reviewCorrection = (mode: 'preflight' | 'preview', selection: CorrectionSelection) =>
  postLineage<CorrectionPreview>(`${correctionBase}/${mode}`, selection)
export const showCorrection = (digest: string) =>
  readLineage<CorrectionPreview>(`${correctionBase}/preview/${encodeURIComponent(digest)}`)
export async function confirmCorrection(digest: string): Promise<NpcPublicationResult> {
  try {
    return await postLineage<NpcPublicationResult>(`${correctionBase}/confirm`, { preview_sha: digest })
  } catch (error) {
    if (error instanceof ApiError && error.data && typeof error.data === 'object'
        && 'publication_status' in error.data) {
      return error.data as NpcPublicationResult
    }
    throw error
  }
}
