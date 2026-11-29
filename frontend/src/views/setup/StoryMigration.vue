<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'
import { streamPostSSE } from '../../api/sse'
import PathField from '../../components/shared/PathField.vue'
import StreamOutput from '../../components/shared/StreamOutput.vue'
import StoryDecisions from './StoryDecisions.vue'

const panel = ref<'migration' | 'decisions'>('migration')

const operations = [
  { id: 'preview', label: 'Preview legacy records' },
  { id: 'prepare', label: 'Prepare candidate' },
  { id: 'rebuild', label: 'Rebuild views' },
  { id: 'rehearse', label: 'Rehearse recovery' },
] as const
type Operation = typeof operations[number]['id']
const operation = ref<Operation>('preview')
const campaignDir = ref('')
const sandboxDir = ref('')
const selection = ref('')
const preview = ref('')
const dispositions = ref('')
const snapshot = ref('')
const output = ref('')
const result = ref('')
const error = ref('')
const running = ref(false)
let controller: AbortController | undefined

const fields = computed(() => {
  switch (operation.value) {
    case 'preview':
      return { campaign_dir: campaignDir.value, selection: selection.value, output: output.value }
    case 'prepare':
      return { campaign_dir: campaignDir.value, preview: preview.value, output: output.value }
    case 'rebuild':
      return { snapshot: snapshot.value, output: output.value }
    case 'rehearse':
      return { sandbox_dir: sandboxDir.value, snapshot: snapshot.value }
  }
})
const ready = computed(() => Object.values(fields.value).every(value => value.trim()))

async function run() {
  if (running.value || !ready.value) return
  const request = { operation: operation.value, ...fields.value }
  const disposition = operation.value === 'prepare' ? dispositions.value.trim() : ''
  const body = disposition ? { ...request, dispositions: disposition } : request
  running.value = true
  result.value = ''
  error.value = ''
  controller = new AbortController()
  try {
    await streamPostSSE('/api/setup/story-migration/run', body, {
      onData(text) {
        result.value += text
      },
      onDone(returncode, message) {
        if (returncode !== 0) error.value = message || 'Story migration refused. See the result below.'
      },
      onError(err) {
        error.value = err.message
      },
    }, controller.signal)
  } catch (err) {
    if (!controller.signal.aborted) error.value = String(err)
  } finally {
    running.value = false
    controller = undefined
  }
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <div class="page">
    <h2>Story Migration</h2>
    <div class="story-panels" role="group" aria-label="Story tools">
      <button type="button" :aria-pressed="panel === 'migration'" :disabled="running"
        @click="panel = 'migration'">Legacy migration</button>
      <button type="button" :aria-pressed="panel === 'decisions'" :disabled="running"
        @click="panel = 'decisions'">Story decisions</button>
    </div>
    <div v-show="panel === 'decisions'">
      <StoryDecisions />
    </div>
    <div v-show="panel === 'migration'">
      <form class="migration-form" @submit.prevent="run">
        <fieldset :disabled="running">
          <label for="story-operation">Operation</label>
          <select id="story-operation" v-model="operation">
            <option v-for="item in operations" :key="item.id" :value="item.id">{{ item.label }}</option>
          </select>
          <PathField v-if="operation === 'preview' || operation === 'prepare'"
            v-model="campaignDir" label="Campaign directory" required absolute />
          <PathField v-if="operation === 'preview'"
            v-model="selection" label="Selection manifest" required absolute />
          <template v-if="operation === 'prepare'">
            <PathField v-model="preview" label="Frozen preview file" required absolute />
            <PathField v-model="dispositions" label="Recorded GM decisions file" absolute />
          </template>
          <PathField v-if="operation === 'rebuild' || operation === 'rehearse'"
            v-model="snapshot" label="Candidate snapshot directory" required absolute />
          <PathField v-if="operation === 'rehearse'"
            v-model="sandboxDir" label="Disposable workspace directory"
            help="Use a workspace created for rehearsal." required absolute />
          <PathField v-else v-model="output" label="Output directory" required absolute is-output />
        </fieldset>
        <button type="submit" :disabled="!ready || running">{{ running ? 'Running…' : 'Run' }}</button>
      </form>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <StreamOutput v-if="result" :text="result" />
    </div>
  </div>
</template>

<style scoped>
.page { padding: 20px 24px; max-width: 800px; }
h2 { font-size: 16px; margin: 0 0 16px; }
.story-panels { display: flex; gap: 8px; margin-bottom: 16px; }
.story-panels button[aria-pressed='true'] { font-weight: 700; }
.migration-form { margin-bottom: 16px; }
fieldset { border: 0; padding: 0; margin: 0; }
label { display: block; color: var(--text-sub); font-size: 11px; font-weight: 600; }
select { margin: 4px 0 12px; }
.error { color: var(--red); }
</style>
