import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import PartyConfigEditor from './PartyConfigEditor.vue'

const apiFetchMock = vi.fn()
const apiPutMock = vi.fn()

vi.mock('../../api/client', () => ({
  apiFetch: (...args: unknown[]) => apiFetchMock(...args),
  apiPut: (...args: unknown[]) => apiPutMock(...args),
}))

describe('PartyConfigEditor', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    apiFetchMock.mockReset()
    apiPutMock.mockReset()
  })

  it('preserves aliases across load and save', async () => {
    const serverRows = [
      {
        name: 'Whistler',
        sheet: 'docs/party/Whistler.md',
        sheet_name: null,
        aliases: ['Kenku'],
        pronouns: null,
        backstory: null,
        dossier: null,
        voice: null,
        examples: null,
        arc_score: null,
        trackless: false,
        missing_files: [],
      },
    ]
    apiFetchMock.mockResolvedValueOnce(serverRows)
    apiPutMock.mockResolvedValueOnce(serverRows)

    const w = mount(PartyConfigEditor, {
      global: { stubs: { PathField: true } },
    })

    // Open editor -> triggers load()
    await w.find('button').trigger('click')
    await flushPromises()

    // Click Save button
    const saveBtn = w.findAll('button').find(b => b.text().includes('Save'))
    expect(saveBtn).toBeTruthy()
    await saveBtn!.trigger('click')
    await flushPromises()

    expect(apiPutMock).toHaveBeenCalledTimes(1)
    const [, payload] = apiPutMock.mock.calls[0]
    expect(payload[0].aliases).toEqual(['Kenku'])
  })
})
