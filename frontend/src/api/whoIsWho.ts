/**
 * API client for /api/who-is-who/* (status discovery + SSE stage execution).
 */
import { streamPostSSE, type PostSSECallbacks } from './sse'

export type WhoIsWhoSourceMode = 'summaries' | 'chapters'
export type WhoIsWhoArm = 'context' | 'question_only' | 'cross_chapter'

export interface WhoIsWhoArmStatus {
  completed: number[]
  failed: number[]
  missing: number[]
}

export interface WhoIsWhoArmEvalSummary {
  referents: number
  relations: Record<string, number>
  positive_by_confidence: Record<string, number>
  rows_with_errors: number
  forward_leak_positives: number
  canon_note_positives: number
  control_abstention_rate?: number
  missing: string[]
}

export interface WhoIsWhoCardsInfo {
  items_path: string
  map_path: string | null
  bundle_index_path: string | null
  item_count: number
}

export interface WhoIsWhoStatus {
  exists: boolean
  run_dir: string
  campaign_name?: string | null
  stage: 'unprepared' | 'prepared' | 'partial' | 'executed' | 'evaluated' | 'cards_emitted'
  source_mode: WhoIsWhoSourceMode | null
  cross_chapter_enabled: boolean | null
  chapters: number[]
  question_count: number
  arms: Record<string, WhoIsWhoArmStatus>
  evaluation: Record<string, WhoIsWhoArmEvalSummary> | null
  cards: WhoIsWhoCardsInfo | null
  rulings_count: number | null
  recorded_review_ids: string[]
}

export interface WhoIsWhoPreparePayload {
  campaign_dir: string
  questions: string
  run_dir: string
  source: WhoIsWhoSourceMode
  summaries_dir?: string | null
  known_additions?: string | null
  max_cross_hits: number
  palace?: string | null
  no_index: boolean
  force: boolean
}

export interface WhoIsWhoRunPayload {
  run_dir: string
  arms: WhoIsWhoArm[]
  chapters: number[]
  workers: number
  max_tokens: number
  backend?: string | null
  model?: string | null
  endpoint?: string | null
  batch: boolean
  claude_code_effort?: string | null
  claude_code_thinking?: boolean | null
  codex_reasoning_effort?: string | null
  agy_effort?: string | null
  force: boolean
}

export interface WhoIsWhoEvaluatePayload {
  run_dir: string
}

export interface WhoIsWhoCardsPayload {
  run_dir: string
  out_dir?: string | null
  arm?: 'cross_chapter' | 'context' | null
  review_id?: string | null
  include_distinct: boolean
  include_ambiguous: boolean
  build_bundle: boolean
  review_pages_dir?: string | null
  force: boolean
}

export interface WhoIsWhoRecordPayload {
  campaign_dir: string
  decisions: string
  map_path: string
  dry_run: boolean
  force: boolean
}

export async function fetchWhoIsWhoStatus(
  runDir: string,
  campaignDir?: string,
  signal?: AbortSignal,
): Promise<WhoIsWhoStatus> {
  const params = new URLSearchParams({ run_dir: runDir })
  if (campaignDir && campaignDir.trim()) {
    params.set('campaign_dir', campaignDir.trim())
  }
  const resp = await fetch(`/api/who-is-who/status?${params.toString()}`, { signal })
  if (!resp.ok) {
    throw new Error(`Status check failed (${resp.status})`)
  }
  return (await resp.json()) as WhoIsWhoStatus
}

export function streamWhoIsWhoStage(
  stage: 'prepare' | 'run' | 'evaluate' | 'cards' | 'record',
  body:
    | WhoIsWhoPreparePayload
    | WhoIsWhoRunPayload
    | WhoIsWhoEvaluatePayload
    | WhoIsWhoCardsPayload
    | WhoIsWhoRecordPayload,
  callbacks: PostSSECallbacks,
  signal?: AbortSignal,
): Promise<void> {
  return streamPostSSE(`/api/who-is-who/${stage}`, body, callbacks, signal)
}
