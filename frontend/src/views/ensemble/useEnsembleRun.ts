import { ref } from 'vue'
import { apiFetch, apiPut } from '../../api/client'
import { connectSSE } from '../../api/sse'
import type { Backend } from '../../stores/config'

/** Run an ensemble stage over SSE.
 *
 *  This hook used to be the one runner that did NOT gate on ANTHROPIC_API_KEY,
 *  because the ensemble page supports OpenRouter/DGX backends that never read
 *  it. #342 deleted that gate everywhere else too: no runner asks whether a
 *  credential is present, and every backend refuses for itself at call time. */
export function useEnsembleRun() {
  const output = ref('')
  const status = ref<'idle' | 'running' | 'done' | 'error' | 'aborted'>('idle')
  const returnCode = ref<number | null>(null)
  /** Secret-free, copyable invocation from the server's `command` SSE event (US1). */
  const command = ref<string>('')

  // Private EventSource handle — kept so abort() can close it.
  let _es: EventSource | null = null

  function buildUrl(endpoint: string, params: Record<string, any>): string {
    const url = new URL(endpoint, window.location.origin)
    for (const [k, v] of Object.entries(params)) {
      if (v === '' || v === false || v === null || v === undefined) continue
      if (Array.isArray(v)) {
        for (const it of v) if (it) url.searchParams.append(k, String(it))
      } else if (typeof v === 'boolean') {
        url.searchParams.set(k, 'true')
      } else {
        url.searchParams.set(k, String(v))
      }
    }
    return url.pathname + url.search
  }

  function run(endpoint: string, params: Record<string, any>, onDone?: (rc: number) => void) {
    if (status.value === 'running') return
    status.value = 'running'
    output.value = ''
    returnCode.value = null
    command.value = ''
    _es = connectSSE(buildUrl(endpoint, params), {
      onCommand(cmd) { command.value = cmd },
      onData(t) { output.value += t },
      onDone(rc, error) {
        _es = null
        status.value = rc === 0 ? 'done' : 'error'
        returnCode.value = rc
        // Surface precondition refusals (FR-011): done.error carries the message.
        if (error && !output.value.includes(error)) {
          output.value += `\nError: ${error}\n`
        }
        if (onDone) onDone(rc)
      },
      onError(_e) {
        // I1: onerror during 'running' = network drop / disconnect.
        // Close the EventSource explicitly — prevents automatic reconnect which
        // would re-issue the GET and silently restart the run (metered calls!).
        // Treat as implicit abort; the server group-kills the process tree.
        if (status.value === 'running') {
          _es?.close()
          _es = null
          status.value = 'aborted'
          output.value += '\n[connection lost — run stopped]\n'
        } else {
          // Not running (e.g. initial connection failure) — just error out.
          _es?.close()
          _es = null
          status.value = 'error'
        }
      },
    })
  }

  /** Close the EventSource and mark status as aborted (valid only from 'running').
   *  The server observes the connection drop and group-kills the worker tree.
   */
  function abort() {
    if (status.value !== 'running') return
    _es?.close()
    _es = null
    status.value = 'aborted'
  }

  function clear() {
    output.value = ''
    status.value = 'idle'
    returnCode.value = null
    command.value = ''
  }

  return { output, status, returnCode, command, run, abort, clear }
}

// ── Ensemble config ────────────────────────────────────────────────────────
//
// Mirrors server/ensemble_config_shared.py's EnsembleConfig exactly. Phase 3
// of docs/config/ensemble-isolation.md: this file no longer declares ANY
// default of its own — it fetches them from GET /api/ensemble/config, which
// reads <config>/ensemble.yaml. Fallbacks here would be a third copy of the
// defaults, which is the drift the isolation work exists to remove.

export interface BackendProfile {
  backend: Backend
  endpoints: string[]
  // Empty/null is intentional for Codex: the saved CLI login supplies its
  // own default. It must not be filled with an inherited Claude id.
  model: string | null
  // Per-stage batch selection (005-ui-batch-selection) — the ensemble's own
  // parallel tier, alongside backend/model above. Mirrors
  // server/ensemble_config_shared.py's EnsembleBackend.batch, which inherits
  // straight from ModelSelection: `bool | null`, not a plain bool. `null`
  // means "defer to the platform's default_batch"; `false` is a genuine,
  // sticky per-stage "off" that does NOT follow an app-wide change — same
  // three-state distinction as the per-service tier (grounding/party/
  // planning/editor), just scoped to one ensemble stage instead of one
  // service. See data-model.md's "Batch selection, by tier".
  batch: boolean | null
  // Codex-only remembered value. Null is the deliberate "Codex default"
  // omission; it stays on this stage profile while another backend is active.
  codex_reasoning_effort: string | null
  // 021 — the claude-code twin. Null is the deliberate "Claude Code default"
  // (omission), never a guessed level.
  claude_code_effort: string | null
  // Tri-state (#365): null defers to CG_CLAUDE_CODE_THINKING, false is a
  // sticky off that beats it.
  claude_code_thinking: boolean | null
  // 059 — Antigravity CLI (agy) effort. Null is "Antigravity default".
  agy_effort: string | null
}

export function codexReasoningValue(profile: BackendProfile): string {
  return profile.codex_reasoning_effort || ''
}

export function claudeCodeEffortValue(profile: BackendProfile): string {
  return profile.claude_code_effort || ''
}

export function claudeCodeThinkingValue(profile: BackendProfile): string {
  return profile.claude_code_thinking === true ? 'on'
    : profile.claude_code_thinking === false ? 'off' : ''
}

export function agyEffortValue(profile: BackendProfile): string {
  return profile.agy_effort || ''
}

export interface EnsemblePaths {
  chapters_glob: string
  per_chapter_dir: string
  corpus_glob: string
  merged_out: string
  state_dossiers_dir: string
  dossiers_glob: string
  npc_dossiers_glob: string
  threads_out: string
  // recent_events_out moved to State Projection's own projections.yaml as
  // output.recent_events (006-state-projection-service, research D15) — see
  // EnsembleTuning's server-side docstring for why it left this document.
  inventory: string
}

export interface EnsembleTuning {
  chapter_parallel: number
  chunk_parallel: number
  bundle_min_facts: number
  threads_min_facts: number
  // world_state's dossier payload (issue #194). The floor applies ONLY to
  // entities last seen before the window — inside it, everything is included
  // whatever its fact count, because a debuting entity has the fewest facts by
  // construction and "current state" is exactly what it is about.
  background_min_facts: number
  dossier_recent_window: number
  entity_parallel: number
}

/** How ensemble_merge collapses the five lenses into merged.json (issue #197).
 *  Mirrors server/ensemble_config_shared.py's EnsembleMerge. `method: null`
 *  derives — "embed" when an endpoint is set, else "subject" — matching
 *  ensemble_merge's own default; an explicit value is a deliberate choice and
 *  suppresses its fallback warning. The two methods are not tunings of one
 *  algorithm: `subject` keys on (type, subject) and so never compares facts
 *  across subjects at all. */
export interface EnsembleMerge {
  method: 'subject' | 'embed' | null
  embed_endpoint: string
  embed_model: string
  embed_threshold: number
  similarity: number
}

export interface EnsemblePlanning {
  synth_mode: 'config' | 'flat'
  npc: string[]
  arc_scores: string[]
  context: string[]
  depth: 'scene' | 'full'
  force_include: string[]
}

export interface EnsembleConfig {
  chapters_selected: string[]
  extract: BackendProfile
  synthesize: BackendProfile
  paths: EnsemblePaths
  tuning: EnsembleTuning
  merge: EnsembleMerge
  planning: EnsemblePlanning
}

/** GET the campaign's ensemble.yaml. The server fills in every default. */
export async function fetchEnsembleConfig(): Promise<EnsembleConfig> {
  return apiFetch<EnsembleConfig>('/api/ensemble/config')
}

/** PUT a partial into ensemble.yaml; returns the merged, validated result.
 *  The body is the grouped partial itself — no {"values": …} envelope. */
export async function saveEnsembleConfig(
  partial: Record<string, unknown>,
): Promise<EnsembleConfig> {
  return apiPut<EnsembleConfig>('/api/ensemble/config', partial)
}

// ── Entity registry status (GET /api/ensemble/registry) ─────────────────────
//
// Mirrors server/routers/ensemble.py's ensemble_registry_status() response
// shape exactly. Consumed by EnsembleSetup (read-only summary), EnsembleBundle
// (the ② checkpoint + ③ gate), and EnsembleSynthesize (world_state pre-flight
// hint).

export interface RegistryCheck {
  grouping: string[]
  fuzzy: string[]
  missing_from_registry: string[]
  missing_from_legacy: string[]
  source_notices?: { path: string; reason: string }[]
  clean: boolean
}

export interface RegistrySummary {
  found: boolean
  path: string | null
  error: string | null
  entity_count?: number
  alias_count?: number
  types?: Record<string, number>
  check?: RegistryCheck
}

/** GET the campaign's entity-registry status. Always resolves — the route
 *  never 4xxs, "not found" and "invalid" are both states to render. */
export async function fetchRegistrySummary(): Promise<RegistrySummary> {
  return apiFetch<RegistrySummary>('/api/ensemble/registry')
}
