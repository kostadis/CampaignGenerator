<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'

export interface WizardStep {
  label: string
  path: string
  number: number
  queryStage?: string
}

const props = defineProps<{
  steps: WizardStep[]
}>()

const router = useRouter()
const route = useRoute()

const currentIndex = computed(() => {
  const stage = (route.query.stage as string) || ''
  let i = props.steps.findIndex(s =>
    s.path === route.path && (s.queryStage || '') === stage
  )
  if (i < 0) {
    // Fallback: first step matching the path (so visiting the page
    // without a stage query still highlights its first step).
    i = props.steps.findIndex(s => s.path === route.path)
  }
  return i
})

const stepStrip = ref<HTMLElement | null>(null)

function revealCurrentStep() {
  const strip = stepStrip.value
  const active = strip?.querySelector('[aria-current="step"]')
  if (!strip || !active || strip.scrollWidth <= strip.clientWidth) return
  const track = strip.getBoundingClientRect()
  const step = active.getBoundingClientRect()
  const focusInset = 4
  if (step.left < track.left + focusInset) {
    strip.scrollLeft += step.left - track.left - focusInset
  } else if (step.right > track.right - focusInset) {
    strip.scrollLeft += step.right - track.right + focusInset
  }
}

watch(currentIndex, revealCurrentStep, { flush: 'post' })
watch(stepStrip, (strip, _, onCleanup) => {
  if (!strip) return
  const observer = new ResizeObserver(revealCurrentStep)
  observer.observe(strip)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })

const canPrev = computed(() => currentIndex.value > 0)
const canNext = computed(() => currentIndex.value < props.steps.length - 1)

function navigate(step: WizardStep) {
  router.push(step.queryStage
    ? { path: step.path, query: { stage: step.queryStage } }
    : { path: step.path })
}

function prev() {
  if (canPrev.value) {
    navigate(props.steps[currentIndex.value - 1])
  }
}

function next() {
  if (canNext.value) {
    navigate(props.steps[currentIndex.value + 1])
  }
}
</script>

<template>
  <div class="wizard-shell">
    <!-- Step indicators -->
    <nav class="wizard-header" aria-label="Workflow steps">
      <div ref="stepStrip" class="steps">
        <button
          v-for="(step, i) in steps"
          :key="`${step.path}|${step.queryStage || ''}`"
          type="button"
          class="step"
          :class="{ active: i === currentIndex, completed: i < currentIndex }"
          :aria-current="i === currentIndex ? 'step' : undefined"
          @click="navigate(step)"
        >
          <span class="step-number" aria-hidden="true">{{ step.number }}</span>
          <span class="step-label">{{ step.label }}</span>
        </button>
      </div>

      <div class="wizard-nav">
        <button class="btn-neutral btn-sm" :disabled="!canPrev" @click="prev">&larr; Prev</button>
        <button class="btn-neutral btn-sm" :disabled="!canNext" @click="next">Next &rarr;</button>
      </div>
    </nav>

    <!-- Content -->
    <div class="wizard-content">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.wizard-shell {
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.wizard-header {
  background: var(--bg-mantle);
  border-bottom: 1px solid var(--bg-surface0);
  padding: 10px 20px;
  display: flex;
  align-items: center;
  gap: 8px 16px;
  flex-wrap: wrap;
  flex-shrink: 0;
}

.steps {
  display: flex;
  align-items: center;
  flex: 1 1 280px;
  min-width: 0;
  flex-wrap: wrap;
}

.step {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 4px;
  background: transparent;
  transition: background .1s;
}
.step:hover { background: var(--bg-surface0); }

.step-number {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  font-weight: 700;
  background: var(--bg-surface0);
  color: var(--text-sub);
  flex-shrink: 0;
}

.step.active .step-number {
  background: var(--mauve);
  color: var(--bg-base);
}
.step.completed .step-number {
  background: var(--green);
  color: var(--bg-base);
}

.step-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-sub);
  white-space: nowrap;
}
.step.active .step-label { color: var(--text); }
.step.completed .step-label { color: var(--text-sub); }

.wizard-nav {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

@media (max-width: 760px), (max-height: 500px) {
  .steps {
    flex-wrap: nowrap;
    overflow-x: auto;
    padding: 3px;
  }
  .step { flex-shrink: 0; }
}

.wizard-content {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
</style>
