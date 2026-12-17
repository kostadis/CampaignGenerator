<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { apiFetch } from '../../api/client'
import { streamPostSSE } from '../../api/sse'

type Action = 'scan' | 'record' | 'regenerate'

interface Finding {
  id?: string
  cue: number
  timing?: string
  text?: string
  reason?: string
  suggestions?: { before: string; after: string }[]
}

interface SenseCheckReport {
  status: string
  boundary?: { origin: string; first_cue: number | null; last_cue: number | null }
  assessment_error?: string
  counts: Record<string, number>
  findings: Finding[]
}

const props = defineProps<{
  campaignDir: string
  sessionDir: string
  disabled?: boolean
}>()

const emit = defineEmits<{ regenerated: [] }>()

function relativeToCampaign(path: string): string {
  const prefix = props.campaignDir.replace(/\/$/, '') + '/'
  if (props.campaignDir && path.startsWith(prefix)) return path.slice(prefix.length)
  return path.startsWith('/') ? '' : path
}

const session = ref(relativeToCampaign(props.sessionDir))
const raw = ref('')
const record = ref('')
const config = ref('')
const skipBefore = ref<number | ''>('')
const trims = ref('')
const reportPath = ref('')
const decisions = ref('')
const running = ref(false)
const result = ref<SenseCheckReport | null>(null)
const output = ref('')
const status = ref('')
let active: AbortController | undefined

watch(() => props.sessionDir, (path) => {
  active?.abort()
  active = undefined
  session.value = relativeToCampaign(path)
  for (const field of [raw, record, config, trims, reportPath, decisions, output, status]) field.value = ''
  skipBefore.value = ''
  result.value = null
  running.value = false
})

onBeforeUnmount(() => active?.abort())

async function readReport(path: string, reportSession: string, signal: AbortSignal) {
  const params = new URLSearchParams({ session: reportSession, report: path })
  const saved = await apiFetch<SenseCheckReport>(`/api/editor/sense-check/report?${params}`, { signal })
  if (!signal.aborted) result.value = saved
}

async function run(action: Action, dryRun = false) {
  if (running.value || props.disabled || !session.value.trim()) return
  const inputs: Record<string, string | number | boolean> = { session: session.value.trim() }
  function add(name: string, value: string) {
    if (value.trim()) inputs[name] = value.trim()
  }

  if (action === 'scan') {
    add('raw', raw.value)
    add('record', record.value)
    add('config', config.value)
    add('session_trims', trims.value)
    if (skipBefore.value !== '') inputs.skip_before = Number(skipBefore.value)
    reportPath.value = ''
    result.value = null
  } else if (action === 'record') {
    add('report', reportPath.value)
    add('decisions', decisions.value)
    if (!inputs.report || !inputs.decisions) return
    if (dryRun) inputs.dry_run = true
  } else {
    add('record', record.value)
  }

  const controller = new AbortController()
  active = controller
  running.value = true
  output.value = ''
  status.value = 'Running…'
  let completed = false
  try {
    await streamPostSSE(`/api/editor/sense-check/${action}`, inputs, {
      onData(text) {
        if (!controller.signal.aborted) output.value += text
      },
      onDone(rc, error) {
        if (controller.signal.aborted) return
        completed = true
        status.value = rc === 0
          ? (action === 'record' && dryRun ? 'Dry run complete.' : 'Complete.')
          : rc === 3 && action === 'scan'
            ? 'Assessment incomplete. Review the saved coverage.'
            : error || `Command failed (exit ${rc}).`
        if (rc === 0 && action === 'regenerate') emit('regenerated')
      },
      onError(error) {
        if (!controller.signal.aborted) status.value = error.message
      },
    }, controller.signal)
    if (controller.signal.aborted) return
    if (!completed && status.value === 'Running…') status.value = 'Stream ended before completion.'
    if (action === 'scan' && completed) {
      const match = output.value.match(/^Sense check report: (.+)$/m)
      const path = match?.[1] && relativeToCampaign(match[1].trim())
      if (path) {
        reportPath.value = path
        await readReport(path, session.value.trim(), controller.signal)
      }
    }
  } catch (error) {
    if (!controller.signal.aborted) status.value = error instanceof Error ? error.message : String(error)
  } finally {
    if (active === controller) {
      active = undefined
      running.value = false
    }
  }
}
</script>

<template>
  <details class="sense-check">
    <summary>Transcript Sense Check</summary>
    <fieldset :disabled="running || disabled">
      <legend>Scan before enhancement</legend>
      <div class="fields">
        <label>Session directory <input name="session" v-model="session" required /></label>
        <label>Raw VTT override <input name="raw" v-model="raw" /></label>
        <label>Correction record override <input name="record" v-model="record" /></label>
        <label>Config override <input name="config" v-model="config" /></label>
        <label>Skip before (seconds) <input type="number" min="0" step="any" name="skip-before" v-model="skipBefore" /></label>
        <label>Session trims file <input name="session-trims" v-model="trims" /></label>
      </div>
      <p>Use paths relative to the campaign. Scan uses the editor’s selected backend and model.</p>
      <button type="button" data-action="scan"
        :disabled="!session.trim() || (skipBefore !== '' && Boolean(trims.trim()))" @click="run('scan')">Scan</button>
    </fieldset>
    <fieldset :disabled="running || disabled">
      <legend>Record saved GM decisions</legend>
      <div class="fields">
        <label>Saved report <input name="report" v-model="reportPath" /></label>
        <label>Decisions file <input name="decisions" v-model="decisions" /></label>
      </div>
      <div class="actions">
        <button type="button" data-action="dry-run" :disabled="!session.trim() || !reportPath.trim() || !decisions.trim()"
          @click="run('record', true)">Dry Run</button>
        <button type="button" data-action="record" :disabled="!session.trim() || !reportPath.trim() || !decisions.trim()"
          @click="run('record')">Record</button>
        <button type="button" data-action="regenerate" :disabled="!session.trim()"
          @click="run('regenerate')">Regenerate Cleaned VTT</button>
      </div>
    </fieldset>

    <p v-if="status" role="status">{{ status }}</p>
    <template v-if="result">
      <p>
        Review status: {{ result.status }}.
        <span v-for="(count, label) in result.counts" :key="label">{{ count }} {{ label }}. </span>
      </p>
      <p v-if="result.boundary?.first_cue != null">
        Scanned cues {{ result.boundary.first_cue }}–{{ result.boundary.last_cue }}.
      </p>
      <p v-if="result.assessment_error">{{ result.assessment_error }}</p>
      <ol v-if="result.findings.length">
        <li v-for="finding in result.findings" :key="finding.cue">
          <strong>Cue {{ finding.cue }}</strong> {{ finding.timing }}
          <code v-if="finding.id">{{ finding.id }}</code>
          <blockquote>{{ finding.text }}</blockquote>
          <p v-if="finding.reason">{{ finding.reason }}</p>
          <ul v-if="finding.suggestions?.length">
            <li v-for="edit in finding.suggestions" :key="edit.before">{{ edit.before }} → {{ edit.after }}</li>
          </ul>
        </li>
      </ol>
    </template>
    <details v-if="output">
      <summary>Command output</summary>
      <pre>{{ output }}</pre>
    </details>
  </details>
</template>

<style scoped>
.sense-check { flex-shrink: 0; margin: 4px 12px; padding: 6px 8px; max-height: 40vh; overflow: auto; }
.sense-check summary { cursor: pointer; }
fieldset { margin: 8px 0; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 8px; }
label { display: flex; flex-direction: column; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
pre, blockquote { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
