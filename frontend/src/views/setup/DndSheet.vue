<script setup lang="ts">
import { ref, computed } from 'vue'
import { useConfigStore } from '../../stores/config'
import MultiPathField from '../../components/shared/MultiPathField.vue'
import PathField from '../../components/shared/PathField.vue'
import RunPanel from '../../components/shared/RunPanel.vue'

const config = useConfigStore()

const pdfs = ref('')
const partyConfig = ref('')
const output = ref('')
const outputDir = ref('')

const pdfList = computed(() =>
  pdfs.value.split('\n').map(l => l.trim()).filter(Boolean)
)

const ready = computed(() => pdfList.value.length > 0)

const singleOutput = computed(() => pdfList.value.length === 1 ? output.value.trim() : '')
const explicitOutput = computed(() => !!(singleOutput.value || outputDir.value.trim()))
const rosterMode = computed(() => !!partyConfig.value.trim() && !explicitOutput.value)

const runParams = computed(() => ({
  pdfs: pdfList.value,
  party_config: partyConfig.value,
  output: singleOutput.value || undefined,
  output_dir: outputDir.value,
  model: config.model || undefined,
}))
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>D&amp;D Sheet &rarr; Markdown</h2>
      <p class="subtitle">Convert D&amp;D Beyond PDF character sheets to structured Markdown.</p>
    </div>

    <div class="form-grid">
      <div class="form-section">
        <MultiPathField v-model="pdfs" label="PDF files" required resolve-base="campaign"
          help="One PDF path per line. For roster imports, keep the original D&amp;D Beyond export filenames." />
      </div>

      <div class="form-section">
        <PathField v-model="partyConfig" label="Party config (party.yaml)" resolve-base="campaign"
          help="Select the campaign’s party.yaml to import into roster sheets. Leave blank for standalone conversion." />
      </div>

      <div class="form-section">
        <PathField v-if="pdfList.length <= 1" v-model="output" label="Output file (single PDF)" is-output resolve-base="campaign"
          help="For a single PDF. Leave blank to let the roster name the file." />
        <PathField v-model="outputDir" label="Output directory" is-output resolve-base="campaign"
          help="One .md file per PDF, named after the input. Leave blank to let the roster name the files." />
      </div>

      <div :class="['info-box', rosterMode ? 'mode-roster' : 'mode-legacy']">
        <template v-if="rosterMode">
          <strong>Roster mode.</strong> Use the original export filename, for example
          <code>account_67390528.pdf</code>. Set the number after the last underscore in
          Grounding → <router-link to="/grounding/party">Party Document</router-link> under the character’s D&amp;D Beyond character ID.
          Download renamed PDFs again and resolve missing or duplicate IDs before retrying.
          The importer archives the existing sheet under <code>old/level/&lt;N&gt;/</code>.
        </template>
        <template v-else-if="explicitOutput">
          <strong>Standalone conversion.</strong> The output goes to the selected location.
          Clear the output fields and select a party config to import into the roster.
        </template>
        <template v-else>
          <strong>Standalone conversion.</strong> Output goes to <code>doc/</code>,
          with one Markdown file per PDF. Select a party config to import into the roster.
        </template>
      </div>

      <div v-if="pdfList.length > 1 && output.trim()" class="info-box" role="status">
        The single-file output is inactive for this selection. Use an output directory
        for standalone conversion of multiple PDFs.
      </div>

      <RunPanel
        selection-service="setup"
        endpoint="/api/setup/run/dnd-sheet"
        :params="runParams"
        :disabled="!ready"
        label="Convert Sheet"
        @done="() => {}"
      />
    </div>
  </div>
</template>

<style scoped>
.page { padding: 20px 24px; max-width: 700px; }
.page-header { margin-bottom: 20px; }
.page-header h2 { font-size: 16px; font-weight: 700; color: var(--text); margin-bottom: 4px; }
.subtitle { font-size: 12px; color: var(--text-muted); }

.form-grid { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
.form-section {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--bg-surface0);
}
.form-section:last-child { border-bottom: none; }

.info-box {
  padding: 10px 14px; background: #3a2a1e; border-radius: 4px;
  font-size: 11px; color: var(--peach); line-height: 1.5;
}
.info-box code {
  font-family: var(--font-mono, monospace); font-size: 10px;
  background: rgba(0, 0, 0, 0.25); padding: 1px 4px; border-radius: 3px;
}
.info-box a { color: var(--blue); }
.info-box.mode-roster { background: var(--bg-surface0); color: var(--text-sub); }
.info-box.mode-legacy { background: var(--bg-surface0); color: var(--text-muted); }
</style>
