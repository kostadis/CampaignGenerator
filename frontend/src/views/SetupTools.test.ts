/** Setup's read-only view of the installed command index. */
import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import { connectSSE, type SSECallbacks } from '../api/sse'
import SetupTools from './SetupTools.vue'

vi.mock('../api/sse', () => ({ connectSSE: vi.fn() }))

const connect = vi.mocked(connectSSE)
const close = vi.fn()

afterEach(() => vi.resetAllMocks())

function mountSetup() {
  const callbacks: SSECallbacks[] = []
  connect.mockImplementation((_url, handlers) => {
    callbacks.push(handlers)
    return { close } as unknown as EventSource
  })
  const view = mount(SetupTools, {
    global: { stubs: { RouterView: { template: '<div>Existing setup tool</div>' } } },
  })
  return { view, callbacks }
}

it('loads and caches the command index when the reference is opened', async () => {
  const { view, callbacks } = mountSetup()
  const reference = view.get('details')

  expect(view.text()).toContain('Existing setup tool')
  expect(connect).not.toHaveBeenCalled()

  reference.element.open = true
  await reference.trigger('toggle')
  expect(connect).toHaveBeenCalledWith('/api/setup/command-index', expect.any(Object))
  expect(view.text()).toContain('Loading commands')

  callbacks[0]!.onCommand?.('/installed/cg --help')
  callbacks[0]!.onData('$ /installed/cg --help\\n\\n')
  callbacks[0]!.onData('Usage: cg <command>\n')
  callbacks[0]!.onDone(0)
  await view.vm.$nextTick()
  expect(view.get('pre').text()).toBe('Usage: cg <command>')

  reference.element.open = false
  await reference.trigger('toggle')
  reference.element.open = true
  await reference.trigger('toggle')
  expect(connect).toHaveBeenCalledTimes(1)
  view.unmount()
  expect(close).toHaveBeenCalled()
})

it('shows an error and can retry loading the index', async () => {
  const { view, callbacks } = mountSetup()
  const reference = view.get('details')
  reference.element.open = true
  await reference.trigger('toggle')

  callbacks[0]!.onDone(1, 'cg is unavailable')
  await view.vm.$nextTick()
  expect(view.get('[role=alert]').text()).toContain('cg is unavailable')
  await view.get('button').trigger('click')
  expect(connect).toHaveBeenCalledTimes(2)
  expect(view.find('[role=alert]').exists()).toBe(false)
  view.unmount()
})
