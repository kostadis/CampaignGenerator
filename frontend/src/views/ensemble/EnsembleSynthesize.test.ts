import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createTestingPinia } from '@pinia/testing'
import { ref } from 'vue'

vi.mock('./useEnsembleRun', () => ({
  useEnsembleRun: () => ({
    output: ref(''), status: ref('idle'), returnCode: ref(null), command: ref(''),
    run: vi.fn(), abort: vi.fn(),
  }),
  fetchEnsembleConfig: vi.fn(async () => ({
    chapters_selected: [],
    extract: { backend: 'anthropic' },
    synthesize: { backend: 'anthropic' },
    paths: { inventory: '', merged_out: 'docs/ensemble/merged.json' },
    tuning: {},
    merge: {},
    planning: { synth_mode: 'config', npc: [], arc_scores: [], context: [], depth: 'scene', force_include: [] },
  })),
  saveEnsembleConfig: vi.fn(async () => ({})),
  fetchRegistrySummary: vi.fn(async () => ({ found: false, error: null })),
}))

import EnsembleSynthesize from './EnsembleSynthesize.vue'

function stubFetch() {
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
    ok: true,
    status: 200,
    json: async () => url.includes('/api/ensemble/diff?') ? { diff: '+Reviewed draft line' } : {},
  } as Response)))
}

function mountPage() {
  return mount(EnsembleSynthesize, {
    global: {
      plugins: [createTestingPinia({ createSpy: vi.fn })],
      stubs: { RouterLink: { props: ['to'], template: '<a :data-route="to.name"><slot /></a>' }, StreamOutput: true, EnsemblePlanningFields: true, PathField: true },
    },
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('EnsembleSynthesize draft review', () => {
  it('links to whole-bundle promotion and keeps the draft diff', async () => {
    stubFetch()
    const wrapper = mountPage()
    await flushPromises()
    const promotionLinks = wrapper.findAll('[data-route="grounding-promotion"]')
    expect(promotionLinks.length).toBeGreaterThan(0)
    expect(promotionLinks.every(link => link.text() === 'Summary-native Promotion')).toBe(true)
    expect(wrapper.find('[data-test^="promote-"]').exists()).toBe(false)

    await wrapper.find('.promote-tbl button').trigger('click')
    await flushPromises()
    expect(wrapper.get('.diff').text()).toContain('+Reviewed draft line')
  })
})
