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

  it('loads, authors, saves and clears the character export ID', async () => {
    const soma = { name: 'Soma', sheet: 'docs/Soma.md', dndbeyond_id: '42' }
    apiFetchMock.mockResolvedValueOnce([soma])
    apiPutMock.mockResolvedValueOnce([{ ...soma, dndbeyond_id: '123' }])
    apiPutMock.mockResolvedValueOnce([{ ...soma, dndbeyond_id: null }])

    const w = mount(PartyConfigEditor, { global: { stubs: { PathField: true } } })
    await w.get('button').trigger('click')
    await flushPromises()
    const id = w.get('input[inputmode="numeric"]')
    expect((id.element as HTMLInputElement).value).toBe('42')
    const save = w.findAll('button').find(b => b.text().includes('Save'))!

    await id.setValue(' 00123 ')
    await save.trigger('click')
    await flushPromises()
    expect(apiPutMock.mock.calls[0][1][0].dndbeyond_id).toBe('00123')
    expect((id.element as HTMLInputElement).value).toBe('123')

    await id.setValue('')
    await save.trigger('click')
    await flushPromises()
    expect(apiPutMock.mock.calls[1][1][0].dndbeyond_id).toBeNull()
    expect((id.element as HTMLInputElement).value).toBe('')
  })

  it('reports the duplicate owners returned by the roster API', async () => {
    apiFetchMock.mockResolvedValueOnce([{ name: 'Soma', sheet: 'docs/Soma.md' }])
    const detail = "D&D Beyond ID 42 is assigned to both 'Soma' and 'Brewbarry'."
    apiPutMock.mockRejectedValueOnce(new Error(detail))
    const w = mount(PartyConfigEditor, { global: { stubs: { PathField: true } } })
    await w.get('button').trigger('click')
    await flushPromises()

    const id = w.get('input[inputmode="numeric"]')
    await id.setValue('42')
    await w.findAll('button').find(b => b.text().includes('Save'))!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain(detail)
    expect((id.element as HTMLInputElement).value).toBe('42')
  })

})
