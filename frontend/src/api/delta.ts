/**
 * Client for `/api/summary-native/delta` (spec 039, contracts/http.md).
 *
 * Thin by design (Principle VI): every function is one route. Nothing is cached or
 * remembered here (Principle IX) — state lives on disk and is re-read through
 * `fetchStatus`. Sources are always an explicit list (Principle X); backend and model are
 * never sent from the page, the router resolves them from the owning config model.
 */
import { ApiError, apiFetch } from './client'

export const DELTA_BASE = '/api/summary-native/delta'

interface DeltaEnvelope<T> {
  ok: boolean
  code: string
  message: string
  data: T
}

export async function readDelta<T = unknown>(path: string, options?: RequestInit): Promise<T> {
  try {
    const result = await apiFetch<DeltaEnvelope<T>>(path, options)
    if (!result.ok) throw new ApiError(200, result, result.message)
    return result.data
  } catch (error) {
    if (error instanceof ApiError && isDeltaEnvelope(error.data)) {
      throw new ApiError(error.status, error.data, error.data.message)
    }
    throw error
  }
}

function isDeltaEnvelope(value: unknown): value is DeltaEnvelope<unknown> {
  return !!value && typeof value === 'object' && 'data' in value && 'ok' in value
    && 'code' in value && 'message' in value && typeof value.message === 'string'
}

export function postDelta<T = unknown>(path: string, body: unknown): Promise<T> {
  return readDelta(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
  })
}

export type RunStatusName =
  | 'running' | 'failed' | 'stale' | 'awaiting_review' | 'partial' | 'recovery_required' | 'complete'

export interface StageArtifact { path: string; sha256: string }
export interface StageRecord {
  name: string
  status: string
  artifacts: StageArtifact[]
  started_at?: string | null
  finished_at?: string | null
}
export interface MemberRecord { subject: string; outcome: string; receipt_ref?: string | null }
export interface DeltaStatus {
  run_id?: string
  status: RunStatusName
  stages: StageRecord[]
  members?: MemberRecord[]
  counts?: Record<string, unknown>
  next_action?: string
  recovery_command?: string
  message?: string
  npc_publication?: NpcPublicationResult
  [key: string]: unknown
}

export type Decision = 'approve' | 'reject' | 'discuss'
export const DECISIONS: readonly Decision[] = ['approve', 'reject', 'discuss']

const planPath = (planId: string) => `${DELTA_BASE}/plans/${encodeURIComponent(planId)}`

export interface ChapterFile { chapter: number; path: string }
export interface ChapterListing { present: number[]; files: ChapterFile[]; duplicate_chapters?: number[] }

/** Existing summary-native chapters listing; `path` is a file name under `summariesDir`. */
export function fetchChapters(summariesDir: string): Promise<ChapterListing> {
  return apiFetch(`/api/grounding/summary-native/chapters?summaries_dir=${encodeURIComponent(summariesDir)}`)
}

/** POST /plans — body `{sources: string[], product: string[], stop?}`. Never a flag or glob. */
export function createPlan(sources: string[], product: string[], stop?: string) {
  const body: Record<string, unknown> = { sources, product }
  if (stop) body.stop = stop
  return postDelta(`${DELTA_BASE}/plans`, body)
}

export const fetchStatus = (planId: string) => readDelta<DeltaStatus>(`${planPath(planId)}/status`)
export const fetchBaseline = (planId: string) => readDelta(`${planPath(planId)}/baseline`)
export const fetchReceipt = (planId: string) => readDelta(`${planPath(planId)}/receipt`)
export const fetchReview = (planId: string) => readDelta(`${planPath(planId)}/review`)
export const reviewHandoff = (planId: string) => postDelta(`${planPath(planId)}/review/handoff`, {})
export const ingestSources = (planId: string) => postDelta(`${planPath(planId)}/sources`, {})

/**
 * POST /associations/{id}/decision — body `{plan, decision, reviewer, reason?}`; decision and reviewer are
 * explicit (the CLI refuses a decision with no reviewer, exit 2), plan is required by the CLI.
 */
export function decideAssociation(id: string, decision: Decision, reviewer: string, reason?: string, plan?: string) {
  return postDelta(`${DELTA_BASE}/associations/${encodeURIComponent(id)}/decision`, body(decision, reviewer, reason, plan))
}

/** POST /grounding/proposals/{id}/decision — body `{plan?, decision, reviewer, reason?}`. */
export function decideProposal(id: string, decision: Decision, reviewer: string, reason?: string, plan?: string) {
  return postDelta(`${DELTA_BASE}/grounding/proposals/${encodeURIComponent(id)}/decision`, body(decision, reviewer, reason, plan))
}

function body(decision: Decision, reviewer: string, reason?: string, plan?: string) {
  const out: Record<string, string> = { decision, reviewer }
  if (reason) out.reason = reason
  if (plan) out.plan = plan
  return out
}

/** POST /plans/{id}/npc/{subject}/attest — body `{reason, publication}`; both required. */
export function attestUnchanged(planId: string, subject: string, reason: string, publication: string) {
  return postDelta(`${planPath(planId)}/npc/${encodeURIComponent(subject)}/attest`, { reason, publication })
}

/** POST /plans/{id}/grounding/preview — body `{}`; the response carries the preview sha. */
export const previewGrounding = (planId: string) => postDelta(`${planPath(planId)}/grounding/preview`, {})

// ── streamed stages ────────────────────────────────────────────────────────

export interface StreamResult { exitCode: number; lines: string[] }

/** Parse `event: line` / `event: exit` (and the shared helper's default / `done`) frames. */
export async function streamStage(
  path: string, reqBody: unknown, onLine?: (line: string) => void,
): Promise<StreamResult> {
  const res = await fetch(`${DELTA_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(reqBody ?? {}),
  })
  if (!res.ok || !res.body) {
    const text = res.body ? await res.text() : ''
    throw new Error(`API ${res.status}: ${text || 'stream request failed'}`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  const lines: string[] = []
  let exitCode = -1
  let buffer = ''
  const dispatch = (frame: string) => {
    let event = 'message'
    const data: string[] = []
    for (const l of frame.split('\n')) {
      if (l.startsWith('event:')) event = l.slice(6).trim()
      if (l.startsWith('data:')) data.push(l.slice(5).trimStart())
    }
    if (!data.length) return
    const payload = data.join('\n')
    if (event === 'exit' || event === 'done') {
      const p = JSON.parse(payload)
      exitCode = typeof p === 'number' ? p : Number(p.exit_code ?? p.returncode ?? p.code ?? -1)
    } else if (event === 'line' || event === 'message') {
      let text = payload
      try { const p = JSON.parse(payload); text = typeof p === 'string' ? p : payload } catch { /* raw */ }
      lines.push(text)
      onLine?.(text)
    }
  }
  while (true) {
    const { value, done } = await reader.read()
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n')
    let i = buffer.indexOf('\n\n')
    while (i >= 0) { dispatch(buffer.slice(0, i)); buffer = buffer.slice(i + 2); i = buffer.indexOf('\n\n') }
    if (done) break
  }
  if (buffer.trim()) dispatch(buffer)
  return { exitCode, lines }
}

export type StreamStageName =
  | 'census' | 'associations/propose' | 'npc/draft' | 'npc/verify'
  | 'grounding/propose' | 'grounding/check' | 'resume'

export const runStage = (planId: string, stage: StreamStageName, onLine?: (l: string) => void,
  allowHistoricalParse = false) =>
  streamStage(`/plans/${encodeURIComponent(planId)}/${stage}`,
    allowHistoricalParse ? { allow_historical_parse: true } : {}, onLine)

export interface NpcPublishPreview {
  plan_id?: string
  preview_sha256: string
  members: { subject: string; slug: string; [key: string]: unknown }[]
  published?: boolean
  destination: NpcPublicationDestination
  baseline: NpcPublicationBaseline
}

export interface NpcPublicationDestination {
  campaign_id: string
  campaign_prefix?: string
  remote_alias: string
  branch_ref: string
  endpoint: string
}

interface NpcPublicationBaseline {
  revision: string
  entries?: Record<string, { published_sha256?: string }>
}

export interface NpcDestinationDetails {
  destination: NpcPublicationDestination
  baseline: NpcPublicationBaseline
  designated: boolean
  next_action?: string | null
}

export interface NpcPublicationResult {
  publication_status: string
  request_id?: string | null
  remote_revision?: string | null
  receipt_refs?: string[] | Record<string, string> | null
  local_reconciliation_pending?: boolean
  affected_inputs?: string[] | Record<string, unknown> | null
  intervening_receipt?: string | Record<string, unknown> | null
  message?: string
  reason?: string
  error?: string
  exit_code?: number
  members?: { subject: string; slug: string; outcome: string; reason?: string | null }[]
}

/**
 * POST /plans/{id}/npc/publish/preview — body `{members}`. The CLI's own preview (no `--preview-sha`):
 * writes nothing and returns the digest the GM confirms before publishing.
 */
export function previewNpcPublish(planId: string, members: string[]): Promise<NpcPublishPreview> {
  if (!members.length) throw new Error('no members selected; npc publish needs an explicit member list.')
  return postDelta(`${planPath(planId)}/npc/publish/preview`, { members }) as Promise<NpcPublishPreview>
}

/** POST /plans/{id}/npc/publish — body `{members, preview_sha}`: an explicit list plus a previewed digest. */
export function publishNpcs(planId: string, members: string[], previewSha: string) {
  if (!members.length) throw new Error('no members selected; npc publish needs an explicit member list.')
  if (!previewSha) throw new Error('preview the NPC publication first; publishing needs its sha.')
  return publicationResult(postDelta(`${planPath(planId)}/npc/publish`, { members, preview_sha: previewSha }))
}

async function publicationResult(request: Promise<NpcPublicationResult>): Promise<NpcPublicationResult> {
  try {
    return await request
  } catch (error) {
    if (error instanceof ApiError && isDeltaEnvelope(error.data)) {
      const data = error.data.data
      if (data && typeof data === 'object' && 'publication_status' in data
        && typeof data.publication_status === 'string') {
        return data as NpcPublicationResult
      }
    }
    throw error
  }
}

const npcPath = `${DELTA_BASE}/npc`
export const fetchNpcDestination = () => readDelta<NpcDestinationDetails>(`${npcPath}/destination`)
export const designateNpcDestination = (remote: string, branchRef: string, lineagePlan?: string) => {
  const body: Record<string, string> = { remote, branch_ref: branchRef }
  if (lineagePlan?.trim()) body.lineage_plan = lineagePlan.trim()
  return postDelta<NpcDestinationDetails>(`${npcPath}/destination`, body)
}
export const fetchNpcPublicationStatus = (planId: string) =>
  readDelta<{ requests: NpcPublicationResult[] }>(`${npcPath}/publication/status?plan=${encodeURIComponent(planId)}`)
export const retryNpcPublication = (requestId: string) =>
  publicationResult(postDelta(`${npcPath}/publication/${encodeURIComponent(requestId)}/retry`, {}))

/** POST /plans/{id}/grounding/apply — body `{preview_sha}`. */
export function applyGrounding(planId: string, previewSha: string, onLine?: (l: string) => void) {
  return streamStage(`/plans/${encodeURIComponent(planId)}/grounding/apply`, { preview_sha: previewSha }, onLine)
}

export const fetchNpcPublicationRequest = (requestId: string) =>
  publicationResult(readDelta(`${npcPath}/publication/status?request_id=${encodeURIComponent(requestId)}`))
