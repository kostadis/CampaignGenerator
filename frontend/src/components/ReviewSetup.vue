<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { apiFetch, ApiError } from '../api/client'

interface SetupStatus {
  authority_initialized: boolean
  review_initialized: boolean
}

const emit = defineEmits<{ status: [SetupStatus] }>()
const setup = ref<SetupStatus | null>(null)
const busy = ref(false)
const error = ref('')

async function refresh() {
  const state = await apiFetch<SetupStatus>('/api/reviews/setup')
  if (typeof state.authority_initialized === 'boolean' && typeof state.review_initialized === 'boolean') {
    setup.value = state
    emit('status', state)
  }
}

async function run(path?: string) {
  busy.value = true
  error.value = ''
  try {
    if (path) {
      await apiFetch(path, {
        method: 'POST',
        body: '{}',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      })
    }
    await refresh()
  } catch (exc) {
    const data = exc instanceof ApiError ? exc.data : null
    error.value = data && typeof data === 'object' && 'message' in data
      ? String(data.message) : String(exc)
  } finally {
    busy.value = false
  }
}

onMounted(() => run())
defineExpose({ refresh })
</script>

<template>
  <section v-if="error || (setup && (!setup.authority_initialized || !setup.review_initialized))"
    aria-label="Review setup">
    <p v-if="error" role="alert">{{ error }}</p>
    <button v-if="error" :disabled="busy" @click="run()">Refresh review setup</button>
    <template v-if="setup">
      <p v-if="!setup.authority_initialized">The authority ledger needs initialization before review storage.</p>
      <p v-else-if="!setup.review_initialized">Initialize review storage to create a review.</p>
      <button v-if="!setup.authority_initialized" :disabled="busy"
        @click="run('/api/summary-native/authority/init')">Initialize authority ledger</button>
      <button v-if="!setup.review_initialized" :disabled="busy || !setup.authority_initialized"
        @click="run('/api/reviews/init')">Initialize review storage</button>
    </template>
  </section>
</template>
