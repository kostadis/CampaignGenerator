import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import ProjectionSections from './ProjectionSections.vue'
import { apiFetch, apiPut } from '../../api/client'

vi.mock('../../api/client', () => ({ apiFetch: vi.fn(), apiPut: vi.fn() }))

const missingSpine = {
  name: 'recent_events', mode: 'spine', state: 'no-input',
  inputs: ['docs/ensemble/events.jsonl'],
  missing: ['docs/ensemble/events.jsonl'],
  provenance: null,
}
const party = {
  name: 'party', mode: 'copy', state: 'unbuilt',
  inputs: ['docs/party.md'], missing: [], provenance: null,
}
const chapter = 'docs/ensemble/per_chapter/chapter_01/merged.json'

function mountProjection() {
  return mount(ProjectionSections, {
    global: {
      stubs: {
        RouterLink: true,
        RunPanel: {
          name: 'RunPanel',
          props: ['params', 'disabled', 'label'],
          emits: ['done'],
          template: '<button :disabled="disabled" @click="$emit(\'done\', 0)">{{ label }}</button>',
        },
      },
    },
  })
}

describe('State Projection prerequisites', () => {
  beforeEach(() => vi.clearAllMocks())

  it('builds the explicitly selected corpus and refreshes readiness', async () => {
    let spine = missingSpine
    vi.mocked(apiFetch).mockImplementation(async path => path.includes('/sections')
      ? { doc: 'campaign_state', sections: [spine, party] }
      : { files: [chapter] })
    const wrapper = mountProjection()
    await flushPromises()

    const panels = wrapper.findAllComponents({ name: 'RunPanel' })
    expect(panels).toHaveLength(2)
    const [eventRun, projectionRun] = panels
    expect(eventRun!.props('disabled')).toBe(true)
    expect(wrapper.get('input[aria-label="Select recent_events"]').attributes('disabled')).toBeDefined()

    await wrapper.get('input[aria-label="Select all available sections"]').setValue(true)
    expect(projectionRun!.props('params').sections).toEqual(['party'])
    expect(projectionRun!.props('disabled')).toBe(true)

    await wrapper.get('.file-choices input[type="checkbox"]').setValue(true)
    expect(eventRun!.props('params')).toEqual({ corpus: [chapter], exact: true })
    expect(eventRun!.props('disabled')).toBe(false)

    spine = { ...missingSpine, state: 'unbuilt', missing: [] }
    await eventRun!.trigger('click')
    await flushPromises()
    expect(wrapper.get('input[aria-label="Select recent_events"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('input[aria-label="Select recent_events"]').setValue(true)
    expect(projectionRun!.props('disabled')).toBe(false)
  })

  it('shows missing Threads when a different section is selected', async () => {
    const threads = {
      name: 'threads', mode: 'copy', state: 'no-input',
      inputs: ['docs/threads.md'], missing: ['docs/threads.md'], provenance: null,
    }
    vi.mocked(apiFetch).mockImplementation(async path => path.includes('/sections')
      ? { sections: [party, threads] }
      : { files: [] })
    const wrapper = mountProjection()
    await flushPromises()

    await wrapper.get('input[aria-label="Select party"]').setValue(true)
    const projectionRun = wrapper.findAllComponents({ name: 'RunPanel' })
      .find(panel => panel.props('label') === 'Rebuild selected section(s)')

    expect(projectionRun?.props('params').sections).toEqual(['party'])
    expect(projectionRun?.props('disabled')).toBe(true)
    expect(wrapper.get('.blocked-box').text()).toContain('threads — needs docs/threads.md')
  })

  it('moves a note to one role, saves it, and reloads the saved assignment', async () => {
    const note = 'notes/next-session.md'
    let choices = { files: [note], planning_notes: [note], speculations: [] as string[] }
    vi.mocked(apiFetch).mockImplementation(async path => {
      if (path.includes('/planning-notes')) return choices
      if (path.includes('/sections')) return { sections: [party] }
      return { files: [] }
    })
    vi.mocked(apiPut).mockImplementation(async (_path, body) => {
      choices = { ...choices, ...body.inputs }
      return {}
    })
    const wrapper = mountProjection()
    await wrapper.get('select.doc-select').setValue('planning')
    await flushPromises()

    const select = wrapper.get<HTMLSelectElement>(`select[aria-label="Section for ${note}"]`)
    expect(select.element.value).toBe('planning_notes')
    await select.setValue('speculations')
    const save = wrapper.findAll('button').find(button => button.text() === 'Save note selection')
    await save!.trigger('click')
    await flushPromises()
    expect(apiPut).toHaveBeenCalledExactlyOnceWith('/api/projections/config', {
      inputs: { planning_notes: [], speculations: [note] },
    })
    wrapper.unmount()

    const reloaded = mountProjection()
    await reloaded.get('select.doc-select').setValue('planning')
    await flushPromises()
    expect(reloaded.get<HTMLSelectElement>(`select[aria-label="Section for ${note}"]`)
      .element.value).toBe('speculations')
  })
})
