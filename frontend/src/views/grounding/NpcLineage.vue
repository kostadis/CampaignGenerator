<script setup lang="ts">
/**
 * NPC Lineage (Rename / Retire) publication view (spec 050 follow-up, #697).
 *
 * Principle IX: disk-first view over files the CLI also writes — zero browser
 * storage; every mutation re-reads plan and status from disk.
 * Principle X: no preselected mode, old slug, or reviewer; explicit preview ->
 * confirm for remote publish; explicit Retry on unconfirmed/pending requests.
 */
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import NpcCorrection from './NpcCorrection.vue'
import {
  fetchLineageStatus,
  createRenamePlan,
  createRetirePlan,
  fetchLineagePlan,
  createLineageReview,
  signLineagePlan,
  publishLineageLocal,
  previewLineageRemote,
  confirmLineageRemote,
  type LineageStatus,
  type LineagePlanDetail,
  type LocalPublishResult,
  type RemoteLineagePreview,
  type LineageChainNode,
  type RetiredRecord,
} from '../../api/npcLineage'
import {
  designateNpcDestination,
  retryNpcPublication,
  type NpcDestinationDetails,
  type NpcPublicationResult,
} from '../../api/delta'

const route = useRoute()

const busy = ref(false)
const error = ref('')
const notice = ref('')

// Section 1 state (unfiltered disk inventory + plan creation form)
const status = ref<LineageStatus | null>(null)
const selectedSavedPlan = ref('')
const planMode = ref<'' | 'rename' | 'retire'>('')
const oldSlug = ref('')
const newName = ref('')
const since = ref<number | ''>('')
const until = ref<number | ''>('')
const npcRoot = ref('')
const reason = ref('')

// Section 2 state (active plan + review/sign + local/remote publish)
const activePlan = ref<LineagePlanDetail | null>(null)
const reviewer = ref('')
const localReceipt = ref<LocalPublishResult | null>(null)
const remotePreview = ref<RemoteLineagePreview | null>(null)
const remoteResult = ref<NpcPublicationResult | null>(null)

// Optional collapsible remote destination designation (campaigns#846 deadlock escape)
const showDestinationForm = ref(false)
const destRemote = ref('')
const destBranchRef = ref('')
const destLineagePlan = ref('')
const destResult = ref<NpcDestinationDetails | null>(null)

// Section 3 state (lineage & retirements, independently filterable by slug)
const slugFilter = ref('')
const activeSlugFilter = ref('')
const lineageRows = ref<Record<string, LineageChainNode[]>>({})
const retiredRows = ref<RetiredRecord[]>([])

const msg = (e: unknown) => (e instanceof Error ? e.message : String(e))

async function guard(fn: () => Promise<void>) {
  error.value = ''
  notice.value = ''
  busy.value = true
  try {
    await fn()
  } catch (e) {
    error.value = msg(e)
  } finally {
    busy.value = false
  }
}

const canCreateRename = computed(() =>
  !busy.value &&
  planMode.value === 'rename' &&
  !!oldSlug.value &&
  !!newName.value.trim() &&
  typeof since.value === 'number' &&
  typeof until.value === 'number'
)

const canCreateRetire = computed(() =>
  !busy.value &&
  planMode.value === 'retire' &&
  !!oldSlug.value &&
  !!reason.value.trim()
)

const canSign = computed(() =>
  !busy.value && !!activePlan.value && !!reviewer.value.trim()
)

const checksReady = computed(() => {
  const c = activePlan.value?.checks
  if (!c) return false
  return c.bytes_and_log === 'ok' && c.lineage_signoff === 'ok' && c.draft_signoff === 'ok'
})

const canPublishLocal = computed(() =>
  !busy.value && !!activePlan.value && !activePlan.value.checks.destination_configured && checksReady.value
)

const canPreviewRemote = computed(() =>
  !busy.value && !!activePlan.value && activePlan.value.checks.destination_configured && checksReady.value
)

const canConfirmRemote = computed(() =>
  !busy.value && !!activePlan.value && !!remotePreview.value?.preview_sha256
)

const canDesignateDestination = computed(() =>
  !busy.value && !!destRemote.value.trim() && !!destBranchRef.value.trim()
)

const needsRemoteRetry = computed(() => {
  const r = remoteResult.value
  if (!r || !r.request_id) return false
  return r.publication_status === 'unconfirmed' || !!r.local_reconciliation_pending
})

const remoteResultDetail = computed(() => {
  const r = remoteResult.value
  if (!r) return ''
  return r.reason || r.message || r.error || ''
})

const remoteAffectedInputs = computed(() => {
  const raw = remoteResult.value?.affected_inputs
  if (!raw) return [] as string[]
  if (Array.isArray(raw)) return raw.map(String)
  return Object.entries(raw).map(([k, v]) => `${k}: ${String(v)}`)
})

const diffLines = computed(() => {
  const raw = activePlan.value?.diff
  if (!raw) return []
  return raw.split('\n').map((text, idx) => ({
    idx,
    text,
    kind: text.startsWith('+++') || text.startsWith('---')
      ? 'meta'
      : text.startsWith('@@')
        ? 'hunk'
        : text.startsWith('+')
          ? 'add'
          : text.startsWith('-')
            ? 'del'
            : 'ctx',
  }))
})

function clearTransientPublishState() {
  remotePreview.value = null
  localReceipt.value = null
  remoteResult.value = null
}

async function loadStatus() {
  const data = await fetchLineageStatus()
  status.value = data
  if (!activeSlugFilter.value) {
    lineageRows.value = data.lineage
    retiredRows.value = data.retired
  }
}

async function refreshAll() {
  await guard(async () => {
    await loadStatus()
    if (activePlan.value) {
      await loadPlanInternal(activePlan.value.plan_id)
    }
  })
}

async function loadPlanInternal(planId: string) {
  remotePreview.value = null
  const detail = await fetchLineagePlan(planId)
  activePlan.value = detail
  selectedSavedPlan.value = detail.plan_id
}

async function loadSelectedPlan() {
  if (!selectedSavedPlan.value) return
  await guard(async () => {
    clearTransientPublishState()
    await loadPlanInternal(selectedSavedPlan.value)
  })
}

async function reloadActivePlan() {
  if (!activePlan.value) return
  await guard(async () => {
    remotePreview.value = null
    await loadPlanInternal(activePlan.value!.plan_id)
  })
}

async function submitRenamePlan() {
  if (!canCreateRename.value) return
  await guard(async () => {
    clearTransientPublishState()
    const created = await createRenamePlan({
      old: oldSlug.value,
      name: newName.value.trim(),
      since: since.value as number,
      until: until.value as number,
      npc_root: npcRoot.value.trim() || undefined,
      reason: reason.value.trim() || undefined,
    })
    notice.value = `Created rename plan ${created.plan_id}.`
    await loadStatus()
    await loadPlanInternal(created.plan_id)
  })
}

async function submitRetirePlan() {
  if (!canCreateRetire.value) return
  await guard(async () => {
    clearTransientPublishState()
    const created = await createRetirePlan({
      old: oldSlug.value,
      reason: reason.value.trim(),
    })
    notice.value = `Created retire plan ${created.plan_id}.`
    await loadStatus()
    await loadPlanInternal(created.plan_id)
  })
}

async function runCreateReview() {
  if (!activePlan.value) return
  await guard(async () => {
    const rev = await createLineageReview(activePlan.value!.plan_id)
    notice.value = `Review ${rev.review_id} ready (${rev.item_id}).`
    await loadPlanInternal(activePlan.value!.plan_id)
  })
}

async function runSignPlan() {
  if (!canSign.value || !activePlan.value) return
  await guard(async () => {
    await signLineagePlan(activePlan.value!.plan_id, reviewer.value.trim())
    notice.value = `Signed plan ${activePlan.value!.plan_id}.`
    await loadPlanInternal(activePlan.value!.plan_id)
  })
}

async function runLocalPublish() {
  if (!canPublishLocal.value || !activePlan.value) return
  await guard(async () => {
    const receipt = await publishLineageLocal(activePlan.value!.plan_id)
    localReceipt.value = receipt
    notice.value = receipt.already_applied
      ? `Plan ${receipt.plan_id} was already applied.`
      : `Published plan ${receipt.plan_id} locally.`
    await loadStatus()
    await loadPlanInternal(activePlan.value!.plan_id)
  })
}

async function runRemotePreview() {
  if (!canPreviewRemote.value || !activePlan.value) return
  await guard(async () => {
    remoteResult.value = null
    remotePreview.value = await previewLineageRemote(activePlan.value!.plan_id)
  })
}

async function runRemoteConfirm() {
  if (!canConfirmRemote.value || !activePlan.value || !remotePreview.value) return
  await guard(async () => {
    const sha = remotePreview.value!.preview_sha256
    const result = await confirmLineageRemote(activePlan.value!.plan_id, sha)
    remoteResult.value = result
    remotePreview.value = null
    if (result.publication_status === 'confirmed' && !result.local_reconciliation_pending) {
      notice.value = `Published plan ${activePlan.value!.plan_id} to remote destination.`
    }
    await loadStatus()
    await loadPlanInternal(activePlan.value!.plan_id)
  })
}

async function runRemoteRetry() {
  const reqId = remoteResult.value?.request_id
  if (!reqId) return
  await guard(async () => {
    const result = await retryNpcPublication(reqId)
    remoteResult.value = result
    if (result.publication_status === 'confirmed' && !result.local_reconciliation_pending) {
      notice.value = `Recovered remote publication request ${reqId}.`
    }
    await loadStatus()
    if (activePlan.value) {
      await loadPlanInternal(activePlan.value.plan_id)
    }
  })
}

async function submitDesignateDestination() {
  if (!canDesignateDestination.value) return
  await guard(async () => {
    destResult.value = await designateNpcDestination(
      destRemote.value.trim(),
      destBranchRef.value.trim(),
      destLineagePlan.value.trim() || undefined,
    )
    notice.value = `Destination ${destResult.value.destination.remote_alias} ${destResult.value.destination.branch_ref} checked.`
    await loadStatus()
    if (activePlan.value) {
      await loadPlanInternal(activePlan.value.plan_id)
    }
  })
}

async function applySlugFilter() {
  const target = slugFilter.value.trim()
  if (!target) {
    await clearSlugFilter()
    return
  }
  await guard(async () => {
    const filtered = await fetchLineageStatus(target)
    activeSlugFilter.value = target
    lineageRows.value = filtered.lineage
    retiredRows.value = filtered.retired
  })
}

async function clearSlugFilter() {
  slugFilter.value = ''
  activeSlugFilter.value = ''
  if (status.value) {
    lineageRows.value = status.value.lineage
    retiredRows.value = status.value.retired
    return
  }
  await guard(loadStatus)
}

onMounted(async () => {
  await guard(async () => {
    await loadStatus()
    const queryPlan = typeof route?.query?.plan === 'string' ? route.query.plan.trim() : ''
    if (queryPlan) {
      await loadPlanInternal(queryPlan)
    }
  })
})
</script>

<template>
  <div class="page lineage-page">
    <div class="page-header">
      <div>
        <h2>NPC Lineage (Rename / Retire)</h2>
        <p class="subtitle">
          Rename or retire a published NPC dossier while preserving its lineage chain and publication baseline.
          No model calls — plans, reviews, sign-offs, and receipts live on disk and stay interchangeable with
          <code>summary_native npc-lineage</code>.
        </p>
      </div>
      <button class="btn-neutral btn-sm" type="button" :disabled="busy" @click="refreshAll" data-testid="refresh-status">
        Refresh status
      </button>
    </div>

    <div v-if="error" class="banner banner-err" role="alert" data-testid="error-banner">{{ error }}</div>
    <div v-if="notice" class="banner banner-ok" role="status" data-testid="notice-banner">{{ notice }}</div>

    <NpcCorrection :published="status?.published_slugs ?? []" @published="refreshAll" />

    <!-- Section 1: Saved plans & New plan -->
    <section class="card" data-testid="plan-section">
      <h3>1. Plan</h3>

      <div class="row">
        <label class="field-label" for="saved-plan-select">Saved plans</label>
        <select
          id="saved-plan-select"
          v-model="selectedSavedPlan"
          class="field-input"
          data-testid="saved-plan-select"
        >
          <option value="" disabled>Select a saved plan&hellip;</option>
          <option v-for="p in status?.plans ?? []" :key="p.plan_id" :value="p.plan_id">
            {{ p.plan_id }} — {{ p.kind }} {{ p.old_slug }}
            {{ p.new_slug ? `-> ${p.new_slug}` : '' }}
            {{ p.applied ? '(applied)' : '(pending)' }}
          </option>
        </select>
        <button
          class="btn-neutral btn-sm"
          type="button"
          :disabled="busy || !selectedSavedPlan"
          @click="loadSelectedPlan"
          data-testid="load-plan-btn"
        >
          Load plan
        </button>
      </div>

      <fieldset class="mode-fieldset">
        <legend class="field-label">New plan</legend>
        <label class="radio-opt">
          <input type="radio" name="plan-mode" value="rename" v-model="planMode" data-testid="mode-rename" />
          Rename published NPC
        </label>
        <label class="radio-opt">
          <input type="radio" name="plan-mode" value="retire" v-model="planMode" data-testid="mode-retire" />
          Retire published NPC
        </label>
      </fieldset>

      <div v-if="planMode" class="form-grid">
        <div class="field">
          <label class="field-label" for="old-slug-select">Old published slug</label>
          <select
            id="old-slug-select"
            v-model="oldSlug"
            class="field-input"
            data-testid="old-slug-select"
          >
            <option value="" disabled>Select published slug&hellip;</option>
            <option v-for="s in status?.published_slugs ?? []" :key="s.slug" :value="s.slug">
              {{ s.slug }}{{ s.range ? ` (${s.range})` : '' }}{{ s.live_patched ? ' [LIVE-PATCHED]' : '' }}
            </option>
          </select>
        </div>

        <template v-if="planMode === 'rename'">
          <div class="field">
            <label class="field-label" for="new-name-input">New canonical name</label>
            <input
              id="new-name-input"
              v-model="newName"
              class="field-input"
              placeholder="e.g. Khelessa Draga"
              data-testid="new-name-input"
            />
          </div>
          <div class="field-pair">
            <div class="field">
              <label class="field-label" for="since-input">Since chapter</label>
              <input
                id="since-input"
                v-model.number="since"
                type="number"
                class="field-input narrow"
                data-testid="since-input"
              />
            </div>
            <div class="field">
              <label class="field-label" for="until-input">Until chapter</label>
              <input
                id="until-input"
                v-model.number="until"
                type="number"
                class="field-input narrow"
                data-testid="until-input"
              />
            </div>
          </div>
          <div class="field">
            <label class="field-label" for="npc-root-input">NPC root (optional)</label>
            <input
              id="npc-root-input"
              v-model="npcRoot"
              class="field-input"
              placeholder="default: docs/npcs/summary_native"
              data-testid="npc-root-input"
            />
          </div>
          <div class="field">
            <label class="field-label" for="rename-reason-input">Reason (optional)</label>
            <input
              id="rename-reason-input"
              v-model="reason"
              class="field-input"
              placeholder="e.g. GM spelling ruling"
              data-testid="reason-input"
            />
          </div>
          <div>
            <button
              class="btn-primary btn-sm"
              type="button"
              :disabled="!canCreateRename"
              @click="submitRenamePlan"
              data-testid="create-rename-btn"
            >
              Create rename plan
            </button>
          </div>
        </template>

        <template v-else-if="planMode === 'retire'">
          <div class="field">
            <label class="field-label" for="retire-reason-input">Reason (required)</label>
            <input
              id="retire-reason-input"
              v-model="reason"
              class="field-input"
              placeholder="Why is this published dossier being retired?"
              data-testid="reason-input"
            />
          </div>
          <div>
            <button
              class="btn-primary btn-sm"
              type="button"
              :disabled="!canCreateRetire"
              @click="submitRetirePlan"
              data-testid="create-retire-btn"
            >
              Create retire plan
            </button>
          </div>
        </template>
      </div>
    </section>

    <!-- Section 2: Active Plan -->
    <section v-if="activePlan" class="card" data-testid="active-plan-section">
      <div class="section-head">
        <h3>
          2. Active Plan <code>{{ activePlan.plan_id }}</code>
          <span v-if="activePlan.old.live_patched" class="badge badge-warn" data-testid="live-patched-badge">
            LIVE-PATCHED
          </span>
        </h3>
        <button class="btn-neutral btn-sm" type="button" :disabled="busy" @click="reloadActivePlan" data-testid="reload-plan-btn">
          Reload plan
        </button>
      </div>

      <dl class="meta-grid">
        <dt>Operation</dt>
        <dd>
          <strong>{{ activePlan.kind }}</strong>:
          <code>{{ activePlan.old.slug }}</code>
          <template v-if="activePlan.new">
            &rarr; <code>{{ activePlan.new.slug }}</code> ({{ activePlan.new.name }})
          </template>
          <template v-else> (retire with no successor)</template>
        </dd>
        <dt>Plan SHA-256</dt>
        <dd><code>{{ activePlan.plan_sha256 }}</code></dd>
        <dt>Old file SHA-256</dt>
        <dd><code>{{ activePlan.old.file_sha256 }}</code></dd>
        <dt v-if="activePlan.reason">Reason</dt>
        <dd v-if="activePlan.reason">{{ activePlan.reason }}</dd>
      </dl>

      <h4>Checks</h4>
      <ul class="checks-list" data-testid="checks-list">
        <li>
          <code>bytes_and_log</code>:
          <span :class="activePlan.checks.bytes_and_log === 'ok' ? 'ok' : 'fail'">{{ activePlan.checks.bytes_and_log }}</span>
        </li>
        <li>
          <code>lineage_signoff</code>:
          <span :class="activePlan.checks.lineage_signoff === 'ok' ? 'ok' : 'fail'">{{ activePlan.checks.lineage_signoff }}</span>
        </li>
        <li v-if="activePlan.kind === 'rename'">
          <code>draft_signoff</code>:
          <span :class="activePlan.checks.draft_signoff === 'ok' ? 'ok' : 'fail'">{{ activePlan.checks.draft_signoff }}</span>
        </li>
        <li>
          <code>destination_configured</code>:
          <code>{{ activePlan.checks.destination_configured }}</code>
        </li>
      </ul>

      <h4>Predecessor lineage</h4>
      <p class="lineage-line" data-testid="lineage-preview">
        <code>{{ activePlan.old.slug }}</code>
        <template v-if="activePlan.lineage_preview.length">
          &larr; {{ activePlan.lineage_preview.map(n => n.slug).join(' <- ') }}
        </template>
        <template v-else> (no prior predecessor)</template>
      </p>

      <h4>Old &rarr; New Diff</h4>
      <pre v-if="activePlan.diff" class="diff-box" data-testid="plan-diff"><code
        v-for="ln in diffLines"
        :key="ln.idx"
        :class="['diff-line', `diff-${ln.kind}`]"
      >{{ ln.text + '\n' }}</code></pre>
      <p v-else class="muted" data-testid="diff-error">
        {{ activePlan.diff_error || 'No diff available.' }}
      </p>

      <h4>Review &amp; Sign</h4>
      <div class="row">
        <button
          class="btn-neutral btn-sm"
          type="button"
          :disabled="busy"
          @click="runCreateReview"
          data-testid="create-review-btn"
        >
          Create review
        </button>
        <input
          v-model="reviewer"
          class="field-input"
          placeholder="Reviewer name (required)"
          aria-label="Reviewer name"
          data-testid="reviewer-input"
        />
        <button
          class="btn-primary btn-sm"
          type="button"
          :disabled="!canSign"
          @click="runSignPlan"
          data-testid="sign-plan-btn"
        >
          Sign plan
        </button>
      </div>

      <h4>Publish</h4>
      <div v-if="!activePlan.checks.destination_configured" class="publish-box" data-testid="local-publish-box">
        <button
          class="btn-primary btn-sm"
          type="button"
          :disabled="!canPublishLocal"
          @click="runLocalPublish"
          data-testid="publish-local-btn"
        >
          Publish locally
        </button>
        <div v-if="localReceipt" class="receipt-card" data-testid="local-receipt">
          <strong>Local publish receipt:</strong>
          retired <code>{{ localReceipt.retired.slug }}</code>
          <template v-if="localReceipt.successor">
            &rarr; published <code>{{ localReceipt.successor.slug }}</code>
          </template>
          <span v-if="localReceipt.already_applied"> (already applied)</span>
        </div>
      </div>

      <div v-else class="publish-box" data-testid="remote-publish-box">
        <div class="row">
          <button
            class="btn-neutral btn-sm"
            type="button"
            :disabled="!canPreviewRemote"
            @click="runRemotePreview"
            data-testid="remote-preview-btn"
          >
            Preview remote publish
          </button>
          <button
            class="btn-primary btn-sm"
            type="button"
            :disabled="!canConfirmRemote"
            @click="runRemoteConfirm"
            data-testid="remote-confirm-btn"
          >
            Confirm remote publish
          </button>
        </div>

        <div v-if="remotePreview" class="receipt-card" data-testid="remote-preview-card">
          <div><strong>Preview SHA-256:</strong> <code>{{ remotePreview.preview_sha256 }}</code></div>
          <div>
            <strong>Destination:</strong>
            <code>{{ remotePreview.destination.endpoint }}</code>
            (<code>{{ remotePreview.destination.branch_ref }}</code>)
          </div>
          <div><strong>Baseline revision:</strong> <code>{{ remotePreview.baseline.revision }}</code></div>
        </div>

        <div v-if="remoteResult" class="receipt-card" data-testid="remote-result-card">
          <div>
            <strong>Publication status:</strong>
            <code>{{ remoteResult.publication_status }}</code>
            <span v-if="remoteResult.request_id"> (request <code>{{ remoteResult.request_id }}</code>)</span>
          </div>
          <div v-if="remoteResult.remote_revision">
            <strong>Remote revision:</strong> <code>{{ remoteResult.remote_revision }}</code>
          </div>
          <div v-if="remoteResultDetail">{{ remoteResultDetail }}</div>
          <div v-if="remoteAffectedInputs.length">
            <strong>Affected inputs:</strong>
            <code>{{ remoteAffectedInputs.join(', ') }}</code>
          </div>
          <div v-if="remoteResult.local_reconciliation_pending" class="warn-text">
            Local authority reconciliation is pending.
          </div>
          <button
            v-if="needsRemoteRetry"
            class="btn-primary btn-sm"
            type="button"
            :disabled="busy"
            @click="runRemoteRetry"
            data-testid="remote-retry-btn"
          >
            Retry request {{ remoteResult.request_id }}
          </button>
        </div>
      </div>

      <details class="dest-details" :open="showDestinationForm" @toggle="showDestinationForm = ($event.target as HTMLDetailsElement).open">
        <summary>Designate remote destination (optional <code>--lineage-plan</code>)</summary>
        <div class="form-grid dest-grid">
          <div class="field">
            <label class="field-label" for="dest-remote-input">Git remote alias</label>
            <input id="dest-remote-input" v-model="destRemote" class="field-input" placeholder="e.g. origin" data-testid="dest-remote-input" />
          </div>
          <div class="field">
            <label class="field-label" for="dest-branch-input">Full branch ref</label>
            <input id="dest-branch-input" v-model="destBranchRef" class="field-input" placeholder="e.g. refs/heads/main" data-testid="dest-branch-input" />
          </div>
          <div class="field">
            <label class="field-label" for="dest-lineage-input">Lineage plan exemption (optional)</label>
            <input id="dest-lineage-input" v-model="destLineagePlan" class="field-input" placeholder="Optional plan_id for live-patched old dossier" data-testid="dest-lineage-input" />
          </div>
          <div>
            <button
              class="btn-neutral btn-sm"
              type="button"
              :disabled="!canDesignateDestination"
              @click="submitDesignateDestination"
              data-testid="dest-submit-btn"
            >
              Designate destination
            </button>
          </div>
        </div>
      </details>
    </section>

    <!-- Section 3: Published Lineage & Retirements -->
    <section class="card" data-testid="status-section">
      <h3>3. Published Lineage &amp; Retirements</h3>

      <div class="row">
        <input
          v-model="slugFilter"
          class="field-input"
          placeholder="Filter by slug (published, predecessor, or retired)"
          aria-label="Filter by slug"
          data-testid="slug-filter-input"
        />
        <button class="btn-neutral btn-sm" type="button" :disabled="busy" @click="applySlugFilter" data-testid="slug-filter-btn">
          Filter
        </button>
        <button
          v-if="activeSlugFilter"
          class="btn-neutral btn-sm"
          type="button"
          :disabled="busy"
          @click="clearSlugFilter"
          data-testid="slug-filter-clear-btn"
        >
          Clear
        </button>
      </div>

      <h4>Rename chains</h4>
      <ul v-if="Object.keys(lineageRows).length" data-testid="lineage-chains">
        <li v-for="(nodes, slug) in lineageRows" :key="slug">
          <code>{{ slug }}</code>
          <template v-if="nodes.length">
            &larr; {{ nodes.map(n => n.slug).join(' <- ') }}
          </template>
          <template v-else> (no predecessor)</template>
        </li>
      </ul>
      <p v-else class="muted" data-testid="lineage-chains-empty">No rename lineage recorded.</p>

      <template v-if="status?.corrections?.length">
        <h4>Published corrections</h4>
        <ul>
          <li v-for="correction in status.corrections" :key="correction.receipt">
            <code>{{ correction.slug }}</code> — {{ correction.cause.reference }}
          </li>
        </ul>
      </template>

      <h4>Retired dossiers</h4>
      <ul v-if="retiredRows.length" data-testid="retired-list">
        <li v-for="r in retiredRows" :key="`${r.slug}-${r.plan_id}`">
          <code>{{ r.slug }}</code>
          <span v-if="r.reason"> — {{ r.reason }}</span>
          <span v-if="r.range"> ({{ r.range }})</span>
          <span v-if="r.plan_id"> [plan <code>{{ r.plan_id }}</code>]</span>
        </li>
      </ul>
      <p v-else class="muted" data-testid="retired-list-empty">No retired dossiers recorded.</p>
    </section>
  </div>
</template>

<style scoped>
.lineage-page { display: flex; flex-direction: column; gap: 1rem; }
.page-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 1rem; }
.card { border: 1px solid var(--border-color, #333); border-radius: 6px; padding: 1rem; display: flex; flex-direction: column; gap: 0.75rem; }
.section-head { display: flex; justify-content: space-between; align-items: center; gap: 0.75rem; }
.row { display: flex; flex-wrap: wrap; align-items: center; gap: 0.5rem; }
.form-grid { display: flex; flex-direction: column; gap: 0.6rem; max-width: 40rem; }
.field { display: flex; flex-direction: column; gap: 0.25rem; }
.field-pair { display: flex; gap: 0.75rem; }
.mode-fieldset { border: 1px solid var(--border-color, #333); border-radius: 4px; padding: 0.5rem 0.75rem; display: flex; gap: 1.25rem; }
.radio-opt { display: inline-flex; align-items: center; gap: 0.35rem; }
.meta-grid { display: grid; grid-template-columns: max-content 1fr; gap: 0.25rem 0.75rem; margin: 0; }
.meta-grid dt { font-weight: 600; }
.meta-grid dd { margin: 0; }
.checks-list { margin: 0; padding-left: 1.25rem; }
.ok { color: #2e8b57; font-weight: 600; }
.fail { color: #c0392b; }
.badge-warn { background: #b45309; color: #fff; font-size: 0.75rem; padding: 0.1rem 0.4rem; border-radius: 4px; margin-left: 0.5rem; }
.diff-box { background: #141414; color: #e5e5e5; padding: 0.75rem; border-radius: 4px; overflow-x: auto; max-height: 24rem; font-size: 0.82rem; line-height: 1.35; }
.diff-line { display: block; }
.diff-add { color: #86efac; }
.diff-del { color: #fca5a5; }
.diff-hunk { color: #93c5fd; }
.diff-meta { color: #fde68a; }
.receipt-card { border: 1px solid var(--border-color, #444); border-radius: 4px; padding: 0.65rem 0.75rem; display: flex; flex-direction: column; gap: 0.35rem; margin-top: 0.5rem; }
.banner { padding: 0.6rem 0.8rem; border-radius: 4px; }
.banner-err { background: rgba(192, 57, 43, 0.15); border: 1px solid #c0392b; }
.banner-ok { background: rgba(46, 139, 87, 0.15); border: 1px solid #2e8b57; }
.muted { opacity: 0.75; margin: 0; }
.warn-text { color: #d97706; font-weight: 600; }
.dest-details { margin-top: 0.5rem; }
.dest-grid { margin-top: 0.5rem; }
</style>
