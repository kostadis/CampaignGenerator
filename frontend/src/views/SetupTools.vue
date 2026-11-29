<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { connectSSE } from '../api/sse'

const output = ref('')
const error = ref('')
const loading = ref(false)
const loaded = ref(false)
let stream: EventSource | undefined

function finish(message = '') {
  stream?.close()
  stream = undefined
  loading.value = false
  error.value = message
  loaded.value = !message
}

function loadCommands() {
  if (loading.value || loaded.value) return
  output.value = ''
  error.value = ''
  loading.value = true
  let invocation = ''
  stream = connectSSE('/api/setup/command-index', {
    onCommand: (command) => { invocation = command },
    onData: (chunk) => {
      if (chunk !== `$ ${invocation}\\n\\n`) output.value += chunk
    },
    onDone: (code, message) => finish(code === 0 ? '' : message || 'Could not load the command index.'),
    onError: () => finish('Could not connect to the command index.'),
  })
}

function onToggle(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) loadCommands()
}

onBeforeUnmount(() => stream?.close())
</script>

<template>
  <div class="setup-content">
    <details class="command-reference" @toggle="onToggle">
      <summary>Command reference</summary>
      <p v-if="loading" role="status">Loading commands…</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <button v-if="error" type="button" @click="loadCommands">Try again</button>
      <pre v-if="output" aria-label="CampaignGenerator commands">{{ output }}</pre>
    </details>
    <router-view />
  </div>
</template>

<style scoped>
.setup-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.command-reference {
  margin: 16px 24px 0;
  padding: 10px 14px;
  border: 1px solid var(--bg-surface1);
  border-radius: 6px;
}
.command-reference summary { cursor: pointer; font-weight: 600; }
.command-reference p { margin: 8px 0; }
.command-reference pre {
  max-height: 32rem;
  overflow: auto;
  margin: 12px 0 0;
  font-family: var(--mono);
  font-size: 12px;
  line-height: 1.6;
}
</style>
