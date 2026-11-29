<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { streamPostSSE } from '../../api/sse'
import PathField from '../../components/shared/PathField.vue'
import StreamOutput from '../../components/shared/StreamOutput.vue'

const operations = [
  { id: 'init', label: 'Initialize disposable workspace' },
  { id: 'preview', label: 'Preview proposed decision' },
  { id: 'verdict', label: 'Record GM response' },
  { id: 'apply', label: 'Apply approved decision' },
  { id: 'rebuild', label: 'Rebuild committed views' },
  { id: 'status', label: 'Check view status' },
  { id: 'answered', label: 'Check ADVANCE answer' },
] as const
type Operation = typeof operations[number]['id']
const operation = ref<Operation>('init')
const campaignDir = ref('')
const snapshot = ref('')
const reviewedBundle = ref('')
const proposal = ref('')
const previewFile = ref('')
const verdictFile = ref('')
const previewOutput = ref('')
const viewsOutput = ref('')
const moveId = ref('')
const prepDate = ref('')
const result = ref('')
const error = ref('')
const running = ref(false)
let controller: AbortController | undefined

const needsPreview = computed(() => operation.value === 'verdict' || operation.value === 'apply')
const needsViews = computed(() => operation.value === 'rebuild' || operation.value === 'status')

const fields = computed<Record<string, string>>(() => {
  const root = { campaign_dir: campaignDir.value.trim() }
  switch (operation.value) {
    case 'init':
      return { ...root, snapshot: snapshot.value.trim() }
    case 'preview':
      return { ...root, proposal: proposal.value.trim(), output: previewOutput.value.trim() }
    case 'verdict':
      return { ...root, preview: previewFile.value.trim() }
    case 'apply':
      return { ...root, preview: previewFile.value.trim(), verdict: verdictFile.value.trim() }
    case 'rebuild':
    case 'status':
      return { ...root, output: viewsOutput.value.trim() }
    case 'answered':
      return { ...root, move_id: moveId.value.trim(), prep_date: prepDate.value }
  }
})
const ready = computed(() => Object.values(fields.value).every(Boolean))

async function run() {
  if (running.value || !ready.value) return
  const request: Record<string, string> = { operation: operation.value, ...fields.value }
  if (operation.value === 'init' && reviewedBundle.value.trim()) {
    request.reviewed_bundle = reviewedBundle.value.trim()
  }
  if (operation.value === 'verdict' && verdictFile.value.trim()) {
    request.verdict = verdictFile.value.trim()
  }

  running.value = true
  result.value = ''
  error.value = ''
  const requestController = new AbortController()
  controller = requestController
  try {
    await streamPostSSE('/api/setup/story-migration/decisions/run', request, {
      onData(text) {
        result.value += text
      },
      onDone(returncode, message) {
        if (returncode !== 0) error.value = message || 'Story decision refused. See the result below.'
      },
      onError(err) {
        error.value = err.message
      },
    }, requestController.signal)
  } catch (err) {
    if (!requestController.signal.aborted) error.value = String(err)
  } finally {
    running.value = false
    controller = undefined
  }
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <form class="decision-form" @submit.prevent="run">
    <fieldset :disabled="running">
      <label for="story-decision-operation">Operation</label>
      <select id="story-decision-operation" v-model="operation">
        <option v-for="item in operations" :key="item.id" :value="item.id">{{ item.label }}</option>
      </select>
      <PathField v-model="campaignDir" label="Disposable campaign directory"
        :is-output="operation === 'init'" required absolute />
      <template v-if="operation === 'init'">
        <PathField v-model="snapshot" label="Candidate snapshot directory" required absolute />
        <PathField v-model="reviewedBundle" label="Reviewed evidence bundle" absolute />
      </template>
      <template v-if="operation === 'preview'">
        <PathField v-model="proposal" label="Proposal file" required absolute />
        <PathField v-model="previewOutput" label="New preview file" required absolute is-output />
      </template>
      <template v-if="needsPreview">
        <PathField v-model="previewFile" label="Frozen preview file" required absolute />
        <PathField v-model="verdictFile" label="Recorded GM verdict file"
          :required="operation === 'apply'" absolute />
      </template>
      <PathField v-if="needsViews" v-model="viewsOutput" label="Views directory" required absolute is-output />
      <template v-if="operation === 'answered'">
        <label for="story-decision-move">Move ID</label>
        <input id="story-decision-move" v-model="moveId" required autocomplete="off" />
        <label for="story-decision-date">Prep date</label>
        <input id="story-decision-date" v-model="prepDate" type="date" required />
      </template>
    </fieldset>
    <button type="submit" :disabled="!ready || running">{{ running ? 'Running…' : 'Run' }}</button>
  </form>
  <p v-if="error" role="alert" class="error">{{ error }}</p>
  <StreamOutput v-if="result" :text="result" />
</template>

<style scoped>
.decision-form { margin-bottom: 16px; }
fieldset { border: 0; padding: 0; margin: 0; }
label { display: block; color: var(--text-sub); font-size: 11px; font-weight: 600; }
select, input { margin: 4px 0 12px; }
.error { color: var(--red); }
</style>
