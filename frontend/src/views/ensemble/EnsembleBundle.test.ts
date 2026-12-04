import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

vi.mock('./useEnsembleRun', () => ({
  useEnsembleRun: () => ({
    output: ref(''), status: ref('idle'), returnCode: ref(null), command: ref(''),
    run: vi.fn(), abort: vi.fn(),
  }),
  fetchEnsembleConfig: vi.fn(async () => ({ extract: { backend: 'anthropic' } })),
  fetchRegistrySummary: vi.fn(),
}))

import EnsembleBundle from './EnsembleBundle.vue'
import { fetchRegistrySummary } from './useEnsembleRun'

describe('EnsembleBundle registry checks', () => {
  it.each([true, false])('shows skipped sources when clean is %s', async (clean) => {
    vi.mocked(fetchRegistrySummary).mockResolvedValue({
      found: true, path: 'docs/entity_registry.yaml', error: null, entity_count: 1, alias_count: 0,
      check: {
        clean, grouping: clean ? [] : ['Reviewed identity conflict'],
        fuzzy: [], missing_from_registry: [], missing_from_legacy: [],
        source_notices: [
          { path: 'docs/ensemble/aliases.json', reason: 'Untyped alias map may contain transcription repairs.' },
        ],
      },
    })

    const wrapper = mount(EnsembleBundle, {
      global: { stubs: { StreamOutput: true, RouterLink: true } },
    })
    await flushPromises()

    expect(wrapper.text()).toContain('Skipped identity sources (1)')
    expect(wrapper.text()).toContain('docs/ensemble/aliases.json')
    expect(wrapper.text()).toContain('Untyped alias map may contain transcription repairs.')
    expect(wrapper.text().includes('No drift in the identity sources checked.')).toBe(clean)
    expect(wrapper.text().includes('Reviewed identity conflict')).toBe(!clean)
    wrapper.unmount()
  })
})
