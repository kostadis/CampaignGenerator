import { mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import * as api from '../../api/whoIsWho'
import WhoIsWho from './WhoIsWho.vue'

vi.mock('../../api/whoIsWho', () => ({
  fetchWhoIsWhoStatus: vi.fn(),
  streamWhoIsWhoStage: vi.fn(),
}))

const mockFetchStatus = vi.mocked(api.fetchWhoIsWhoStatus)
const mockStreamStage = vi.mocked(api.streamWhoIsWhoStage)

afterEach(() => {
  vi.resetAllMocks()
})

function mountView() {
  return mount(WhoIsWho, {
    global: {
      stubs: {
        PathField: {
          props: ['modelValue', 'label'],
          emits: ['update:modelValue'],
          template:
            '<label>{{ label }}<input :aria-label="label" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" /></label>',
        },
        StreamOutput: {
          props: ['text'],
          template: '<pre data-testid="stream-out">{{ text }}</pre>',
        },
      },
    },
  })
}

it('discovers CLI-prepared run status and requires explicit chapter selection before run', async () => {
  mockFetchStatus.mockResolvedValue({
    exists: true,
    run_dir: '/tmp/private-run',
    campaign_name: 'Tide of Dragon Queens',
    stage: 'evaluated',
    source_mode: 'summaries',
    cross_chapter_enabled: true,
    chapters: [3, 25],
    question_count: 7,
    arms: {
      context: { completed: [3, 25], failed: [], missing: [] },
      question_only: { completed: [3, 25], failed: [], missing: [] },
      cross_chapter: { completed: [3, 25], failed: [], missing: [] },
    },
    evaluation: {
      cross_chapter: {
        referents: 7,
        relations: { same_referent: 4, ambiguous: 3 },
        positive_by_confidence: { high: 4 },
        rows_with_errors: 0,
        forward_leak_positives: 1,
        canon_note_positives: 0,
        missing: [],
      },
    },
    cards: {
      items_path: '/tmp/private-run/cards/review_items.json',
      map_path: '/tmp/private-run/cards/review_map.json',
      bundle_index_path: '/tmp/private-run/cards/bundle/index.html',
      item_count: 4,
    },
    rulings_count: 2,
    recorded_review_ids: ['rev-1'],
  })
  mockStreamStage.mockImplementation(async (_stage, _body, cb) => {
    cb.onData('ok\n')
    cb.onDone(0)
  })

  const wrapper = mountView()
  await wrapper.get('input[aria-label="Private run directory"]').setValue('/tmp/private-run')
  await wrapper.get('button').trigger('click')
  await Promise.resolve()
  await wrapper.vm.$nextTick()

  expect(mockFetchStatus).toHaveBeenCalledWith('/tmp/private-run', undefined)
  expect(wrapper.get('[data-testid="run-status"]').text()).toContain('evaluated')
  expect(wrapper.get('[data-testid="cards-links"]').text()).toContain('review_items.json')

  // Run button stays disabled while zero chapters are explicitly selected
  expect((wrapper.get('[data-testid="btn-run"]').element as HTMLButtonElement).disabled).toBe(true)

  // Explicit "Select all" materializes [3, 25]
  await wrapper.get('[data-testid="btn-select-all"]').trigger('click')
  expect((wrapper.get('[data-testid="btn-run"]').element as HTMLButtonElement).disabled).toBe(false)

  // Set claude_code_thinking = false and submit run
  await wrapper.get('[data-testid="claude-thinking-select"]').setValue('false')
  await wrapper.get('[data-testid="btn-run"]').element.closest('form')!.dispatchEvent(new Event('submit'))
  await Promise.resolve()

  expect(mockStreamStage).toHaveBeenCalledWith(
    'run',
    expect.objectContaining({
      run_dir: '/tmp/private-run',
      arms: ['context', 'question_only', 'cross_chapter'],
      chapters: [3, 25],
      claude_code_thinking: false,
    }),
    expect.any(Object),
    expect.any(AbortSignal),
  )

  // Clear chapters re-disables run
  await wrapper.get('[data-testid="btn-clear-chapters"]').trigger('click')
  expect((wrapper.get('[data-testid="btn-run"]').element as HTMLButtonElement).disabled).toBe(true)
})

it('submits cards with review_pages_dir and record payload cleanly', async () => {
  mockStreamStage.mockImplementation(async (_stage, _body, cb) => {
    cb.onDone(0)
  })
  mockFetchStatus.mockResolvedValue({
    exists: true,
    run_dir: '/tmp/run',
    stage: 'cards_emitted',
    source_mode: 'summaries',
    cross_chapter_enabled: true,
    chapters: [25],
    question_count: 1,
    arms: {},
    evaluation: null,
    cards: null,
    rulings_count: 1,
    recorded_review_ids: [],
  })

  const wrapper = mountView()
  await wrapper.get('input[aria-label="Campaign directory"]').setValue('/tmp/camp')
  await wrapper.get('input[aria-label="Private run directory"]').setValue('/tmp/run')
  await wrapper.get('input[aria-label="Optional review-pages skill dir (--review-pages-dir)"]').setValue('/opt/review-pages')

  await wrapper.get('[data-testid="btn-cards"]').element.closest('form')!.dispatchEvent(new Event('submit'))
  await Promise.resolve()

  expect(mockStreamStage).toHaveBeenCalledWith(
    'cards',
    expect.objectContaining({
      run_dir: '/tmp/run',
      review_pages_dir: '/opt/review-pages',
    }),
    expect.any(Object),
    expect.any(AbortSignal),
  )

  await wrapper.get('input[aria-label="Saved review decisions JSON"]').setValue('/tmp/dec.json')
  await wrapper.get('input[aria-label="review_map.json"]').setValue('/tmp/map.json')
  await wrapper.get('[data-testid="btn-record"]').element.closest('form')!.dispatchEvent(new Event('submit'))
  await Promise.resolve()

  expect(mockStreamStage).toHaveBeenCalledWith(
    'record',
    expect.objectContaining({
      campaign_dir: '/tmp/camp',
      decisions: '/tmp/dec.json',
      map_path: '/tmp/map.json',
    }),
    expect.any(Object),
    expect.any(AbortSignal),
  )
})
