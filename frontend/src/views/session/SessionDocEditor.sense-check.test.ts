import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'

import TranscriptSenseCheck from '../../components/scene-editor/TranscriptSenseCheck.vue'
import { apiFetch } from '../../api/client'
import { streamPostSSE } from '../../api/sse'

vi.mock('../../api/client', () => ({ apiFetch: vi.fn() }))
vi.mock('../../api/sse', () => ({ streamPostSSE: vi.fn() }))

const filename = 'sense-check-0123456789abcdef0123456789abcdef.json'
const relativeReport = `summaries/ch052/${filename}`

beforeEach(() => {
  vi.clearAllMocks()
})

it('runs the selected scan, then displays its saved incomplete report', async () => {
  vi.mocked(streamPostSSE).mockImplementation(async (_url, _body, callbacks) => {
    callbacks.onData(`Sense check report: /campaign/${relativeReport}\n`)
    callbacks.onDone(3)
  })
  vi.mocked(apiFetch).mockResolvedValue({
    status: 'incomplete',
    counts: { eligible: 72, assessed: 5, deferred: 4, presented: 1 },
    findings: [{ cue: 880, timing: '00:45:00.000', text: 'the associated feed', reason: 'rules context' }],
  })
  const wrapper = mount(TranscriptSenseCheck, {
    props: { campaignDir: '/campaign', sessionDir: '/campaign/summaries/ch052' },
  })
  await wrapper.get('input[name="skip-before"]').setValue('15')
  await wrapper.get('button[data-action="scan"]').trigger('click')
  await flushPromises()
  expect(streamPostSSE).toHaveBeenCalledWith('/api/editor/sense-check/scan', {
    session: 'summaries/ch052', skip_before: 15,
  }, expect.anything(), expect.anything())
  expect(vi.mocked(apiFetch).mock.calls[0][0]).toContain(encodeURIComponent(filename))
  expect(wrapper.text()).toContain('incomplete')
  expect(wrapper.text()).toContain('Cue 880')
  expect(wrapper.text()).toContain('00:45:00.000')
})

it('sends the saved decisions for dry run and regenerates as a separate action', async () => {
  vi.mocked(streamPostSSE).mockImplementation(async (_url, _body, callbacks) => {
    callbacks.onDone(0)
  })
  const wrapper = mount(TranscriptSenseCheck, {
    props: { campaignDir: '/campaign', sessionDir: '/campaign/summaries/ch052' },
  })
  await wrapper.get('input[name="report"]').setValue(relativeReport)
  await wrapper.get('input[name="decisions"]').setValue('summaries/ch052/approved.json')
  await wrapper.get('button[data-action="dry-run"]').trigger('click')
  await flushPromises()
  expect(streamPostSSE).toHaveBeenCalledWith('/api/editor/sense-check/record', {
    session: 'summaries/ch052', report: relativeReport, decisions: 'summaries/ch052/approved.json', dry_run: true,
  }, expect.anything(), expect.anything())
  await wrapper.get('button[data-action="regenerate"]').trigger('click')
  await flushPromises()
  expect(streamPostSSE).toHaveBeenLastCalledWith('/api/editor/sense-check/regenerate', {
    session: 'summaries/ch052',
  }, expect.anything(), expect.anything())
})
