<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import {
  fetchWhoIsWhoStatus,
  streamWhoIsWhoStage,
  type WhoIsWhoArm,
  type WhoIsWhoSourceMode,
  type WhoIsWhoStatus,
} from '../../api/whoIsWho'
import PathField from '../../components/shared/PathField.vue'
import StreamOutput from '../../components/shared/StreamOutput.vue'

// Shared workspace inputs
const campaignDir = ref('')
const runDir = ref('')
const status = ref<WhoIsWhoStatus | null>(null)
const statusError = ref('')
const loadingStatus = ref(false)

// Stage 1: prepare
const questionsPath = ref('')
const sourceMode = ref<WhoIsWhoSourceMode>('summaries')
const summariesDir = ref('')
const knownAdditions = ref('')
const maxCrossHits = ref(5)
const palace = ref('')
const noIndex = ref(false)
const prepareForce = ref(false)

// Stage 2: run (explicit selections — empty lists refused per Principle X)
const selectedArms = ref<WhoIsWhoArm[]>(['context', 'question_only', 'cross_chapter'])
const selectedChapters = ref<number[]>([])
const workers = ref(4)
const maxTokens = ref(16384)
const backend = ref('')
const model = ref('')
const endpoint = ref('')
const batch = ref(false)
const claudeCodeEffort = ref('')
const claudeCodeThinking = ref<'default' | 'true' | 'false'>('default')
const codexReasoningEffort = ref('')
const agyEffort = ref('')
const runForce = ref(false)

// Stage 4: cards
const cardsOutDir = ref('')
const cardsArm = ref<'' | 'cross_chapter' | 'context'>('')
const reviewId = ref('')
const includeDistinct = ref(false)
const includeAmbiguous = ref(false)
const buildBundle = ref(false)
const reviewPagesDir = ref('')
const cardsForce = ref(false)

// Stage 5: record
const decisionsPath = ref('')
const mapPath = ref('')
const recordDryRun = ref(false)
const recordForce = ref(false)

// Streaming state
const running = ref(false)
const activeStage = ref<string>('')
const output = ref('')
const runError = ref('')
let controller: AbortController | undefined

const availableChapters = computed(() => status.value?.chapters ?? [])

const canRunArms = computed(
  () =>
    !running.value &&
    Boolean(runDir.value.trim()) &&
    selectedArms.value.length > 0 &&
    selectedChapters.value.length > 0,
)

function selectAllChapters() {
  selectedChapters.value = [...availableChapters.value]
}

function clearChapters() {
  selectedChapters.value = []
}

function toggleArm(arm: WhoIsWhoArm) {
  if (selectedArms.value.includes(arm)) {
    selectedArms.value = selectedArms.value.filter(a => a !== arm)
  } else {
    selectedArms.value = [...selectedArms.value, arm]
  }
}

function toggleChapter(ch: number) {
  if (selectedChapters.value.includes(ch)) {
    selectedChapters.value = selectedChapters.value.filter(c => c !== ch)
  } else {
    selectedChapters.value = [...selectedChapters.value, ch].sort((a, b) => a - b)
  }
}

async function refreshStatus() {
  if (!runDir.value.trim()) return
  loadingStatus.value = true
  statusError.value = ''
  try {
    const next = await fetchWhoIsWhoStatus(runDir.value.trim(), campaignDir.value.trim() || undefined)
    status.value = next
    if (next.cards?.map_path && !mapPath.value.trim()) {
      mapPath.value = next.cards.map_path
    }
    // Keep only still-valid chapter selections; never silently auto-select all
    const valid = new Set(next.chapters)
    selectedChapters.value = selectedChapters.value.filter(c => valid.has(c))
  } catch (err) {
    statusError.value = err instanceof Error ? err.message : String(err)
  } finally {
    loadingStatus.value = false
  }
}

async function executeStage(
  stage: 'prepare' | 'run' | 'evaluate' | 'cards' | 'record',
  payload: Parameters<typeof streamWhoIsWhoStage>[1],
) {
  if (running.value) return
  running.value = true
  activeStage.value = stage
  output.value = ''
  runError.value = ''
  controller = new AbortController()
  try {
    await streamWhoIsWhoStage(
      stage,
      payload,
      {
        onData(chunk) {
          output.value += chunk
        },
        onDone(returncode, message) {
          if (returncode !== 0) {
            runError.value = message || `Stage "${stage}" exited with code ${returncode}.`
          }
        },
        onError(err) {
          runError.value = err.message
        },
      },
      controller.signal,
    )
    if (runDir.value.trim()) {
      await refreshStatus()
    }
  } catch (err) {
    if (!controller.signal.aborted) {
      runError.value = err instanceof Error ? err.message : String(err)
    }
  } finally {
    running.value = false
    activeStage.value = ''
    controller = undefined
  }
}

function submitPrepare() {
  if (!campaignDir.value.trim() || !questionsPath.value.trim() || !runDir.value.trim()) {
    runError.value = 'Campaign directory, questions file, and private run directory are required.'
    return
  }
  executeStage('prepare', {
    campaign_dir: campaignDir.value.trim(),
    questions: questionsPath.value.trim(),
    run_dir: runDir.value.trim(),
    source: sourceMode.value,
    summaries_dir: summariesDir.value.trim() || null,
    known_additions: knownAdditions.value.trim() || null,
    max_cross_hits: Number(maxCrossHits.value),
    palace: palace.value.trim() || null,
    no_index: noIndex.value,
    force: prepareForce.value,
  })
}

function submitRun() {
  if (selectedArms.value.length === 0) {
    runError.value = 'Select at least one arm before running (empty selection is refused).'
    return
  }
  if (selectedChapters.value.length === 0) {
    runError.value = 'Select at least one chapter before running (empty selection is refused).'
    return
  }
  const thinkingVal =
    claudeCodeThinking.value === 'default'
      ? null
      : claudeCodeThinking.value === 'true'
  executeStage('run', {
    run_dir: runDir.value.trim(),
    arms: [...selectedArms.value],
    chapters: [...selectedChapters.value],
    workers: Number(workers.value),
    max_tokens: Number(maxTokens.value),
    backend: backend.value.trim() || null,
    model: model.value.trim() || null,
    endpoint: endpoint.value.trim() || null,
    batch: batch.value,
    claude_code_effort: claudeCodeEffort.value.trim() || null,
    claude_code_thinking: thinkingVal,
    codex_reasoning_effort: codexReasoningEffort.value.trim() || null,
    agy_effort: agyEffort.value.trim() || null,
    force: runForce.value,
  })
}

function submitEvaluate() {
  if (!runDir.value.trim()) {
    runError.value = 'Private run directory is required.'
    return
  }
  executeStage('evaluate', { run_dir: runDir.value.trim() })
}

function submitCards() {
  if (!runDir.value.trim()) {
    runError.value = 'Private run directory is required.'
    return
  }
  executeStage('cards', {
    run_dir: runDir.value.trim(),
    out_dir: cardsOutDir.value.trim() || null,
    arm: cardsArm.value || null,
    review_id: reviewId.value.trim() || null,
    include_distinct: includeDistinct.value,
    include_ambiguous: includeAmbiguous.value,
    build_bundle: buildBundle.value,
    review_pages_dir: reviewPagesDir.value.trim() || null,
    force: cardsForce.value,
  })
}

function submitRecord() {
  if (!campaignDir.value.trim() || !decisionsPath.value.trim() || !mapPath.value.trim()) {
    runError.value = 'Campaign directory, saved decisions JSON, and review_map.json are required.'
    return
  }
  executeStage('record', {
    campaign_dir: campaignDir.value.trim(),
    decisions: decisionsPath.value.trim(),
    map_path: mapPath.value.trim(),
    dry_run: recordDryRun.value,
    force: recordForce.value,
  })
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <main class="who-is-who-page">
    <header class="page-header">
      <h2>Who Is Who — Unnamed Character Identity Resolution</h2>
      <p class="subtitle">
        Proposals only — every identification is adjudicated by the GM in standalone
        <code>review-pages</code> and recorded to <code>docs/identity/identity_rulings.yaml</code>.
      </p>
    </header>

    <section class="panel" aria-label="Workspace and Run Status">
      <h3>Workspace &amp; Private Run Directory</h3>
      <div class="grid">
        <PathField v-model="campaignDir" label="Campaign directory" absolute />
        <PathField
          v-model="runDir"
          label="Private run directory"
          help="Must be outside git or git-ignored (campaign prose never enters git)."
          absolute
          is-output
        />
      </div>
      <div class="actions">
        <button type="button" :disabled="!runDir.trim() || loadingStatus" @click="refreshStatus">
          {{ loadingStatus ? 'Inspecting…' : 'Inspect Run on Disk' }}
        </button>
      </div>
      <p v-if="statusError" role="alert" class="error">{{ statusError }}</p>
      <div v-if="status" class="status-box" data-testid="run-status">
        <p>
          <strong>Stage:</strong> {{ status.stage }}
          <span v-if="status.source_mode"> | <strong>Source:</strong> {{ status.source_mode }}</span>
          <span v-if="status.exists"> | <strong>Questions:</strong> {{ status.question_count }}</span>
          <span v-if="status.rulings_count !== null"> | <strong>Campaign rulings:</strong> {{ status.rulings_count }}</span>
        </p>
        <table v-if="status.evaluation" class="eval-table" aria-label="Verification summary">
          <thead>
            <tr>
              <th>Arm</th>
              <th>Referents</th>
              <th>Errors</th>
              <th>Forward Clues</th>
              <th>Canon-Note</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(ev, armName) in status.evaluation" :key="armName">
              <td><code>{{ armName }}</code></td>
              <td>{{ ev.referents }}</td>
              <td>{{ ev.rows_with_errors }}</td>
              <td>{{ ev.forward_leak_positives }}</td>
              <td>{{ ev.canon_note_positives }}</td>
            </tr>
          </tbody>
        </table>
        <div v-if="status.cards" class="cards-links" data-testid="cards-links">
          <p><strong>Review cards ({{ status.cards.item_count }}):</strong> <code>{{ status.cards.items_path }}</code></p>
          <p v-if="status.cards.bundle_index_path">
            <strong>Offline HTML bundle:</strong> <code>{{ status.cards.bundle_index_path }}</code>
          </p>
        </div>
      </div>
    </section>

    <section class="panel" aria-label="Stage 1 Prepare">
      <h3>1. Prepare Frozen Run Package</h3>
      <form @submit.prevent="submitPrepare">
        <fieldset :disabled="running">
          <PathField v-model="questionsPath" label="Questions file (JSON/YAML)" required absolute />
          <label>
            Source layer
            <select v-model="sourceMode" data-testid="source-select">
              <option value="summaries">Summaries (default, authoritative)</option>
              <option value="chapters">Chapters (explicit opt-in: docs/chapters/)</option>
            </select>
          </label>
          <details class="advanced">
            <summary>Advanced prepare options</summary>
            <PathField v-model="summariesDir" label="Custom summaries dir (summaries mode only)" absolute />
            <PathField v-model="knownAdditions" label="Optional known-additions markdown" absolute />
            <label>Max cross-chapter hits <input v-model.number="maxCrossHits" type="number" min="0" /></label>
            <label>MemPalace palace <input v-model="palace" type="text" placeholder="Optional palace alias/path" /></label>
            <label class="inline"><input v-model="noIndex" type="checkbox" /> Skip MemPalace index (lexical only)</label>
            <label class="inline"><input v-model="prepareForce" type="checkbox" /> Overwrite existing run (--force)</label>
          </details>
          <button type="submit" data-testid="btn-prepare">Run Prepare</button>
        </fieldset>
      </form>
    </section>

    <section class="panel" aria-label="Stage 2 Run Arms">
      <h3>2. Run Proposal Arms</h3>
      <form @submit.prevent="submitRun">
        <fieldset :disabled="running">
          <div class="arm-group" role="group" aria-label="Arms">
            <label v-for="arm in (['context', 'question_only', 'cross_chapter'] as WhoIsWhoArm[])" :key="arm" class="inline">
              <input
                type="checkbox"
                :checked="selectedArms.includes(arm)"
                :data-testid="`arm-${arm}`"
                @change="toggleArm(arm)"
              />
              <code>{{ arm }}</code>
            </label>
          </div>
          <div class="chapter-picker">
            <div class="picker-bar">
              <span><strong>Explicit chapters ({{ selectedChapters.length }}/{{ availableChapters.length }}):</strong></span>
              <button type="button" data-testid="btn-select-all" @click="selectAllChapters">Select all</button>
              <button type="button" data-testid="btn-clear-chapters" @click="clearChapters">Clear</button>
            </div>
            <p v-if="availableChapters.length === 0" class="muted">Inspect a prepared run to load chapters.</p>
            <div v-else class="chapter-chips">
              <label v-for="ch in availableChapters" :key="ch" class="inline">
                <input
                  type="checkbox"
                  :checked="selectedChapters.includes(ch)"
                  :data-testid="`chapter-${ch}`"
                  @change="toggleChapter(ch)"
                />
                Ch. {{ ch }}
              </label>
            </div>
          </div>
          <details class="advanced">
            <summary>Backend, model, effort &amp; concurrency</summary>
            <label>Backend <input v-model="backend" type="text" placeholder="anthropic | claude-code | codex-cli | agy | dgx | openrouter" /></label>
            <label>Model <input v-model="model" type="text" placeholder="Optional model override" /></label>
            <label>Endpoint <input v-model="endpoint" type="text" placeholder="Optional DGX endpoint URL" /></label>
            <label>Claude Code effort <input v-model="claudeCodeEffort" type="text" placeholder="low | medium | high | max" /></label>
            <label>
              Claude Code thinking
              <select v-model="claudeCodeThinking" data-testid="claude-thinking-select">
                <option value="default">Default</option>
                <option value="true">Enabled (--claude-code-thinking)</option>
                <option value="false">Disabled (--no-claude-code-thinking)</option>
              </select>
            </label>
            <label>Codex reasoning effort <input v-model="codexReasoningEffort" type="text" placeholder="minimal | low | medium | high | xhigh" /></label>
            <label>Antigravity effort <input v-model="agyEffort" type="text" placeholder="low | medium | high" /></label>
            <label>Workers <input v-model.number="workers" type="number" min="1" /></label>
            <label>Max tokens <input v-model.number="maxTokens" type="number" min="1" /></label>
            <label class="inline"><input v-model="batch" type="checkbox" /> Batch API (--batch, Anthropic only)</label>
            <label class="inline"><input v-model="runForce" type="checkbox" /> Re-run completed pairs (--force)</label>
          </details>
          <button type="submit" data-testid="btn-run" :disabled="!canRunArms">Run Selected Arms</button>
        </fieldset>
      </form>
    </section>

    <section class="panel" aria-label="Stage 3 Evaluate and Stage 4 Cards">
      <h3>3. Evaluate &amp; 4. Emit Review Cards</h3>
      <div class="actions">
        <button type="button" data-testid="btn-evaluate" :disabled="running || !runDir.trim()" @click="submitEvaluate">
          Run Evaluate
        </button>
      </div>
      <form class="subform" @submit.prevent="submitCards">
        <fieldset :disabled="running">
          <PathField v-model="cardsOutDir" label="Cards output directory (default <run>/cards)" absolute is-output />
          <label>
            Card source arm
            <select v-model="cardsArm">
              <option value="">Auto (cross_chapter else context)</option>
              <option value="cross_chapter">cross_chapter</option>
              <option value="context">context</option>
            </select>
          </label>
          <label>Review ID <input v-model="reviewId" type="text" placeholder="Auto-generated if omitted" /></label>
          <PathField v-model="reviewPagesDir" label="Optional review-pages skill dir (--review-pages-dir)" absolute />
          <label class="inline"><input v-model="includeDistinct" type="checkbox" /> Include distinct_referents</label>
          <label class="inline"><input v-model="includeAmbiguous" type="checkbox" /> Include ambiguous</label>
          <label class="inline"><input v-model="buildBundle" type="checkbox" /> Build offline HTML bundle (--build-bundle)</label>
          <label class="inline"><input v-model="cardsForce" type="checkbox" /> Overwrite existing cards (--force)</label>
          <button type="submit" data-testid="btn-cards">Emit Review Cards</button>
        </fieldset>
      </form>
    </section>

    <section class="panel" aria-label="Stage 5 Record GM Rulings">
      <h3>5. Record Saved GM Rulings</h3>
      <form @submit.prevent="submitRecord">
        <fieldset :disabled="running">
          <PathField v-model="decisionsPath" label="Saved review decisions JSON" required absolute />
          <PathField v-model="mapPath" label="review_map.json" required absolute />
          <label class="inline"><input v-model="recordDryRun" type="checkbox" /> Dry run (preview only)</label>
          <label class="inline"><input v-model="recordForce" type="checkbox" /> Supersede conflicting rulings (--force)</label>
          <button type="submit" data-testid="btn-record">Record Rulings to identity_rulings.yaml</button>
        </fieldset>
      </form>
    </section>

    <p v-if="runError" role="alert" class="error">{{ runError }}</p>
    <StreamOutput v-if="output" :text="output" />
  </main>
</template>

<style scoped>
.who-is-who-page {
  padding: 20px 24px 48px;
  max-width: 960px;
  overflow-y: auto;
}
.subtitle { color: var(--text-muted, #666); margin: 4px 0 16px; }
.panel {
  border: 1px solid var(--bg-surface1, #ddd);
  border-radius: 6px;
  padding: 14px 16px;
  margin-bottom: 16px;
}
.panel h3 { margin: 0 0 10px; font-size: 14px; }
.grid { display: grid; gap: 10px; }
.actions, .picker-bar, .arm-group, .chapter-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin: 8px 0;
}
label { display: block; margin: 6px 0; font-size: 13px; }
label.inline { display: inline-flex; gap: 6px; align-items: center; }
.advanced { margin: 8px 0; }
.subform { margin-top: 12px; }
.eval-table { width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }
.eval-table th, .eval-table td { border: 1px solid var(--bg-surface1, #ddd); padding: 4px 8px; text-align: left; }
.error { color: #c62828; font-weight: 500; }
.muted { color: var(--text-muted, #666); font-size: 12px; }
</style>
