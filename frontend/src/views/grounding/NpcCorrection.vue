<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  confirmCorrection, prepareCorrectionCustody, reviewCorrection, showCorrection,
  type CorrectionMember, type CorrectionPreview, type PublishedSlugSummary,
} from '../../api/npcLineage'
import { fetchNpcPublicationRequest, retryNpcPublication, type NpcPublicationResult } from '../../api/delta'

defineProps<{ published: PublishedSlugSummary[] }>()
const emit = defineEmits<{ published: [] }>()

const members = ref<CorrectionMember[]>([{ slug: '', draft: '' }])
const causeKind = ref<'summary' | 'gm-ruling'>('gm-ruling')
const causeRef = ref('')
const lookup = ref('')
const requestId = ref('')
const reviewed = ref<CorrectionPreview | null>(null)
const saved = ref(false)
const result = ref<NpcPublicationResult | null>(null)
const busy = ref(false)
const error = ref('')
const status = ref('')
const ready = computed(() => members.value.length > 0
  && members.value.every(member => member.slug.trim() && member.draft.trim()))
const hasCause = computed(() => Boolean(causeRef.value.trim()))

watch([members, causeKind, causeRef], () => {
  reviewed.value = null
  saved.value = false
}, { deep: true, flush: 'sync' })

async function execute(action: () => Promise<void>) {
  busy.value = true
  error.value = ''
  status.value = ''
  try {
    await action()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : String(cause)
  } finally {
    busy.value = false
  }
}
function prepare() {
  return execute(async () => {
    await prepareCorrectionCustody(members.value)
    status.value = 'Custody proof is ready.'
  })
}
function inspect(mode: 'preflight' | 'preview') {
  return execute(async () => {
    reviewed.value = null
    saved.value = false
    reviewed.value = await reviewCorrection(mode, {
      members: members.value,
      cause_kind: causeKind.value,
      cause_ref: causeRef.value,
    })
    saved.value = mode === 'preview'
    if (saved.value) lookup.value = reviewed.value.preview_sha256
  })
}
function load() {
  return execute(async () => {
    reviewed.value = null
    saved.value = false
    const record = await showCorrection(lookup.value.trim())
    members.value = record.members.map(({ slug, draft }) => ({ slug, draft }))
    causeKind.value = record.cause.kind === 'summary' ? 'summary' : 'gm-ruling'
    causeRef.value = record.cause.reference
    reviewed.value = record
    saved.value = true
  })
}
function showResult(value: NpcPublicationResult) {
  result.value = value
  requestId.value = value.request_id ?? requestId.value
  if (value.publication_status === "confirmed") emit('published')
}
function confirm() {
  const digest = reviewed.value?.preview_sha256
  if (!digest || !saved.value) return
  return execute(async () => {
    saved.value = false
    showResult(await confirmCorrection(digest))
  })
}
function request(retry: boolean) {
  return execute(async () => {
    const id = requestId.value.trim()
    showResult(await (retry ? retryNpcPublication(id) : fetchNpcPublicationRequest(id)))
  })
}
</script>

<template>
  <details class="correction">
    <summary>Publish signed dossier corrections</summary>
    <fieldset :disabled="busy">
      <legend>Selected drafts</legend>
      <datalist id="correction-published-slugs">
        <option v-for="entry in published" :key="entry.slug" :value="entry.slug" />
      </datalist>
      <div v-for="(member, index) in members" :key="index" class="member">
        <label>Published slug
          <input v-model.trim="member.slug" list="correction-published-slugs" autocomplete="off">
        </label>
        <label>Campaign-relative draft path
          <input v-model.trim="member.draft" autocomplete="off">
        </label>
        <button type="button" class="btn-neutral" @click="members.splice(index, 1)"
          :aria-label="`Remove member ${index + 1}`">Remove</button>
      </div>
      <button type="button" class="btn-neutral" @click="members.push({ slug: '', draft: '' })">Add member</button>
      <div class="member">
        <label>Cause
          <select v-model="causeKind">
            <option value="gm-ruling">GM ruling</option>
            <option value="summary">Corrected summary</option>
          </select>
        </label>
        <label>Cause reference <input v-model.trim="causeRef"></label>
      </div>
      <div class="actions">
        <button type="button" class="btn-neutral" :disabled="!ready" @click="prepare">Prepare legacy custody</button>
        <button type="button" class="btn-neutral" :disabled="!ready || !hasCause" @click="inspect('preflight')">Check correction</button>
        <button type="button" class="btn-primary" :disabled="!ready || !hasCause" @click="inspect('preview')">Save correction preview</button>
      </div>
    </fieldset>

    <div class="actions">
      <label>Saved preview digest <input v-model.trim="lookup" :disabled="busy"></label>
      <button type="button" class="btn-neutral" :disabled="busy || !lookup" @click="load">Load correction preview</button>
    </div>
    <p v-if="status" role="status">{{ status }}</p>
    <p v-if="error" role="alert">{{ error }}</p>

    <section v-if="reviewed" aria-label="Correction preview">
      <p>Branch <code>{{ reviewed.destination.branch_ref }}</code> at <code>{{ reviewed.head }}</code></p>
      <p>{{ reviewed.cause.kind === 'summary' ? 'Corrected summary' : 'GM ruling' }} — {{ reviewed.cause.reference }}</p>
      <p v-if="saved">Preview digest <code>{{ reviewed.preview_sha256 }}</code></p>
      <article v-for="member in reviewed.members" :key="member.slug">
        <h4>{{ member.slug }}</h4>
        <p><code>{{ member.draft }}</code> · Review <code>{{ member.approval.review_id }}</code></p>
        <pre tabindex="0" :aria-label="`Correction diff for ${member.slug}`">{{ member.diff }}</pre>
      </article>
      <button type="button" class="btn-success" :disabled="busy || !saved" @click="confirm">Confirm correction publication</button>
    </section>

    <div class="actions">
      <label>Correction request ID <input v-model.trim="requestId" :disabled="busy"></label>
      <button type="button" class="btn-neutral" :disabled="busy || !requestId" @click="request(false)">Check request</button>
      <button type="button" class="btn-neutral" :disabled="busy || !requestId" @click="request(true)">Retry request</button>
    </div>
    <p v-if="result" role="status">
      Publication {{ result.publication_status }}.
      {{ result.reason }}
      <template v-if="result.local_reconciliation_pending">Local reconciliation is pending.</template>
    </p>
  </details>
</template>

<style scoped>
.correction {
  border: 1px solid var(--bg-surface1);
  border-radius: 6px;
  padding: 1rem;
  min-width: 0;
  overflow-wrap: anywhere;
}
summary { cursor: pointer; font-weight: 600; }
fieldset { min-width: 0; border: 1px solid var(--bg-surface1); margin: 0.75rem 0; }
.member, .actions { display: flex; flex-wrap: wrap; align-items: end; gap: 0.5rem; margin: 0.5rem 0; }
.member label { flex: 1 1 11rem; }
label { display: grid; gap: 0.25rem; }
input, select { min-width: 0; color: var(--text); background: var(--bg-base); border: 1px solid var(--bg-surface1); border-radius: 4px; padding: 0.35rem; }
pre { overflow: auto; max-height: 18rem; padding: 0.75rem; background: var(--bg-crust); }
</style>
