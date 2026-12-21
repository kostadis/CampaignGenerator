import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import NpcLineage from './NpcLineage.vue'
import NpcCorrection from './NpcCorrection.vue'
import type { LineageStatus, LineagePlanDetail } from '../../api/npcLineage'

const mocks = vi.hoisted(() => ({
  routeQuery: {} as Record<string, string>,
  fetchLineageStatus: vi.fn(),
  createRenamePlan: vi.fn(),
  createRetirePlan: vi.fn(),
  fetchLineagePlan: vi.fn(),
  createLineageReview: vi.fn(),
  signLineagePlan: vi.fn(),
  publishLineageLocal: vi.fn(),
  previewLineageRemote: vi.fn(),
  confirmLineageRemote: vi.fn(),
  reviewCorrection: vi.fn(),
  showCorrection: vi.fn(),
  confirmCorrection: vi.fn(),
  designateNpcDestination: vi.fn(),
  retryNpcPublication: vi.fn(),
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ query: mocks.routeQuery }),
}))

vi.mock('../../api/npcLineage', () => ({
  fetchLineageStatus: (...args: unknown[]) => mocks.fetchLineageStatus(...args),
  createRenamePlan: (...args: unknown[]) => mocks.createRenamePlan(...args),
  createRetirePlan: (...args: unknown[]) => mocks.createRetirePlan(...args),
  fetchLineagePlan: (...args: unknown[]) => mocks.fetchLineagePlan(...args),
  createLineageReview: (...args: unknown[]) => mocks.createLineageReview(...args),
  signLineagePlan: (...args: unknown[]) => mocks.signLineagePlan(...args),
  publishLineageLocal: (...args: unknown[]) => mocks.publishLineageLocal(...args),
  previewLineageRemote: (...args: unknown[]) => mocks.previewLineageRemote(...args),
  confirmLineageRemote: (...args: unknown[]) => mocks.confirmLineageRemote(...args),
  reviewCorrection: (...args: unknown[]) => mocks.reviewCorrection(...args),
  showCorrection: (...args: unknown[]) => mocks.showCorrection(...args),
  confirmCorrection: (...args: unknown[]) => mocks.confirmCorrection(...args),
}))

vi.mock('../../api/delta', () => ({
  designateNpcDestination: (...args: unknown[]) => mocks.designateNpcDestination(...args),
  retryNpcPublication: (...args: unknown[]) => mocks.retryNpcPublication(...args),
}))

function baseStatus(overrides: Partial<LineageStatus> = {}): LineageStatus {
  return {
    lineage: { 'khelessa-draga': [{ slug: 'khalessa-draga' }] },
    retired: [{ plan_id: 'p-ret', slug: 'jimjar', reason: 'duplicate', range: 'ch002-070' }],
    published_slugs: [
      { slug: 'khalessa-draga', range: 'ch002-076', run: 'r1', live_patched: true, has_predecessor: false },
      { slug: 'buppido', range: 'ch002-076', run: 'r1', live_patched: false, has_predecessor: false },
    ],
    plans: [
      {
        plan_id: 'plan-1',
        kind: 'rename',
        old_slug: 'khalessa-draga',
        new_slug: 'khelessa-draga',
        new_name: 'Khelessa Draga',
        reason: 'spelling',
        applied: false,
      },
    ],
    destination_configured: false,
    ...overrides,
  }
}

function basePlan(overrides: Partial<LineagePlanDetail> = {}): LineagePlanDetail {
  return {
    plan_id: 'plan-1',
    kind: 'rename',
    plan_sha256: 'sha-plan-1',
    reason: 'GM spelling ruling',
    old: { slug: 'khalessa-draga', file_sha256: 'sha-old', live_patched: true },
    new: { slug: 'khelessa-draga', name: 'Khelessa Draga', range_dir: 'docs/npcs/summary_native/ch002-076' },
    checks: {
      bytes_and_log: 'ok',
      lineage_signoff: 'NPC_LINEAGE_NO_SIGNOFF: unsigned',
      draft_signoff: 'ok',
      destination_configured: false,
    },
    lineage_preview: [{ slug: 'khalessa-old' }],
    diff: '--- docs/npcs/khalessa-draga.md\n+++ docs/npcs/khelessa-draga.md\n@@ -1 +1 @@\n-Khalessa\n+Khelessa\n',
    diff_error: null,
    ...overrides,
  }
}

describe('NpcLineage', () => {
  beforeEach(() => {
    mocks.routeQuery = {}
    for (const fn of [
      mocks.fetchLineageStatus,
      mocks.createRenamePlan,
      mocks.createRetirePlan,
      mocks.fetchLineagePlan,
      mocks.createLineageReview,
      mocks.signLineagePlan,
      mocks.publishLineageLocal,
      mocks.previewLineageRemote,
      mocks.confirmLineageRemote,
      mocks.designateNpcDestination,
      mocks.retryNpcPublication,
    ]) {
      fn.mockReset()
    }
  })

  it('loads status on mount with nothing preselected and respects ?plan= query', async () => {
    mocks.routeQuery = { plan: 'plan-1' }
    mocks.fetchLineageStatus.mockResolvedValueOnce(baseStatus())
    mocks.fetchLineagePlan.mockResolvedValueOnce(basePlan())

    const w = mount(NpcLineage)
    await flushPromises()

    expect(mocks.fetchLineageStatus).toHaveBeenCalledTimes(1)
    expect(mocks.fetchLineagePlan).toHaveBeenCalledWith('plan-1')
    expect((w.get('[data-testid=mode-rename]').element as HTMLInputElement).checked).toBe(false)
    expect((w.get('[data-testid=mode-retire]').element as HTMLInputElement).checked).toBe(false)
    expect(w.find('[data-testid=live-patched-badge]').exists()).toBe(true)
    expect(w.get('[data-testid=lineage-preview]').text()).toContain('khalessa-old')
    expect(w.get('[data-testid=plan-diff]').text()).toContain('+Khelessa')
  })

  it('creates a rename plan, gates Sign on non-empty reviewer, and publishes locally', async () => {
    mocks.fetchLineageStatus
      .mockResolvedValueOnce(baseStatus())
      .mockResolvedValueOnce(baseStatus())
      .mockResolvedValueOnce(baseStatus())
    mocks.createRenamePlan.mockResolvedValueOnce({ plan_id: 'plan-1', kind: 'rename' })
    const unsigned = basePlan()
    const signed = basePlan({
      checks: {
        bytes_and_log: 'ok',
        lineage_signoff: 'ok',
        draft_signoff: 'ok',
        destination_configured: false,
      },
    })
    mocks.fetchLineagePlan
      .mockResolvedValueOnce(unsigned)
      .mockResolvedValueOnce(unsigned)
      .mockResolvedValueOnce(signed)
      .mockResolvedValueOnce(signed)
    mocks.createLineageReview.mockResolvedValueOnce({ review_id: 'npc-lineage-plan-1', item_id: 'npc-lineage-plan-1' })
    mocks.signLineagePlan.mockResolvedValueOnce({ plan_id: 'plan-1', signed: true })
    mocks.publishLineageLocal.mockResolvedValueOnce({
      plan_id: 'plan-1',
      retired: { slug: 'khalessa-draga' },
      successor: { slug: 'khelessa-draga' },
    })

    const w = mount(NpcLineage)
    await flushPromises()

    await w.get('[data-testid=mode-rename]').setValue()
    expect((w.get('[data-testid=old-slug-select]').element as HTMLSelectElement).value).toBe('')
    await w.get('[data-testid=old-slug-select]').setValue('khalessa-draga')
    await w.get('[data-testid=new-name-input]').setValue('Khelessa Draga')
    await w.get('[data-testid=since-input]').setValue('2')
    await w.get('[data-testid=until-input]').setValue('76')
    await w.get('[data-testid=create-rename-btn]').trigger('click')
    await flushPromises()

    expect(mocks.createRenamePlan).toHaveBeenCalledWith({
      old: 'khalessa-draga',
      name: 'Khelessa Draga',
      since: 2,
      until: 76,
      npc_root: undefined,
      reason: undefined,
    })

    // Sign button disabled until reviewer is entered; publish disabled until signed.
    expect((w.get('[data-testid=sign-plan-btn]').element as HTMLButtonElement).disabled).toBe(true)
    expect((w.get('[data-testid=publish-local-btn]').element as HTMLButtonElement).disabled).toBe(true)

    await w.get('[data-testid=create-review-btn]').trigger('click')
    await flushPromises()
    await w.get('[data-testid=reviewer-input]').setValue('Kostadis')
    expect((w.get('[data-testid=sign-plan-btn]').element as HTMLButtonElement).disabled).toBe(false)
    await w.get('[data-testid=sign-plan-btn]').trigger('click')
    await flushPromises()
    expect(mocks.signLineagePlan).toHaveBeenCalledWith('plan-1', 'Kostadis')

    expect((w.get('[data-testid=publish-local-btn]').element as HTMLButtonElement).disabled).toBe(false)
    await w.get('[data-testid=publish-local-btn]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid=local-receipt]').text()).toContain('khelessa-draga')
  })

  it('handles remote preview -> confirm, clears stale preview on reload, and retries unconfirmed 409', async () => {
    mocks.routeQuery = { plan: 'plan-1' }
    const remotePlan = basePlan({
      checks: {
        bytes_and_log: 'ok',
        lineage_signoff: 'ok',
        draft_signoff: 'ok',
        destination_configured: true,
      },
    })
    mocks.fetchLineageStatus.mockResolvedValue(baseStatus({ destination_configured: true }))
    mocks.fetchLineagePlan.mockResolvedValue(remotePlan)
    mocks.previewLineageRemote.mockResolvedValue({
      plan_id: 'plan-1',
      preview_sha256: 'pv-sha-99',
      old: { slug: 'khalessa-draga', live_patched: true },
      new: { slug: 'khelessa-draga', name: 'Khelessa Draga' },
      destination: {
        campaign_id: 'oota',
        remote_alias: 'origin',
        branch_ref: 'refs/heads/main',
        endpoint: 'git@example:oota.git',
      },
      baseline: { revision: 'rev-1' },
    })
    mocks.confirmLineageRemote.mockResolvedValueOnce({
      publication_status: 'unconfirmed',
      request_id: 'req-77',
      reason: 'push ack lost',
      affected_inputs: ['docs/npcs/khalessa-draga.md'],
    })
    mocks.retryNpcPublication.mockResolvedValueOnce({
      publication_status: 'confirmed',
      request_id: 'req-77',
      remote_revision: 'rev-2',
    })

    const w = mount(NpcLineage)
    await flushPromises()

    expect((w.get('[data-testid=remote-confirm-btn]').element as HTMLButtonElement).disabled).toBe(true)
    await w.get('[data-testid=remote-preview-btn]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid=remote-preview-card]').text()).toContain('pv-sha-99')
    expect((w.get('[data-testid=remote-confirm-btn]').element as HTMLButtonElement).disabled).toBe(false)

    // Reloading the plan clears stale preview_sha256.
    await w.get('[data-testid=reload-plan-btn]').trigger('click')
    await flushPromises()
    expect(w.find('[data-testid=remote-preview-card]').exists()).toBe(false)
    expect((w.get('[data-testid=remote-confirm-btn]').element as HTMLButtonElement).disabled).toBe(true)

    // Preview again and confirm -> unconfirmed 409 (with real CLI `reason` & `affected_inputs`) -> Retry button.
    await w.get('[data-testid=remote-preview-btn]').trigger('click')
    await flushPromises()
    await w.get('[data-testid=remote-confirm-btn]').trigger('click')
    await flushPromises()
    const cardText = w.get('[data-testid=remote-result-card]').text()
    expect(cardText).toContain('unconfirmed')
    expect(cardText).toContain('push ack lost')
    expect(cardText).toContain('docs/npcs/khalessa-draga.md')
    expect(w.get('[data-testid=remote-retry-btn]').text()).toContain('req-77')

    await w.get('[data-testid=remote-retry-btn]').trigger('click')
    await flushPromises()
    expect(mocks.retryNpcPublication).toHaveBeenCalledWith('req-77')
    expect(w.get('[data-testid=remote-result-card]').text()).toContain('confirmed')
    expect(w.get('[data-testid=notice-banner]').text()).toContain('Recovered remote publication request req-77')
  })

  it('handles retire flow (hiding draft_signoff) and local_reconciliation_pending retry', async () => {
    mocks.routeQuery = { plan: 'p-ret-1' }
    const retirePlan = basePlan({
      plan_id: 'p-ret-1',
      kind: 'retire',
      new: null,
      checks: {
        bytes_and_log: 'ok',
        lineage_signoff: 'ok',
        draft_signoff: 'ok',
        destination_configured: true,
      },
      diff: '--- docs/npcs/jimjar.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-Jimjar\n',
    })
    mocks.fetchLineageStatus.mockResolvedValue(baseStatus({ destination_configured: true }))
    mocks.fetchLineagePlan.mockResolvedValue(retirePlan)
    mocks.previewLineageRemote.mockResolvedValueOnce({
      plan_id: 'p-ret-1',
      preview_sha256: 'pv-ret-1',
      old: { slug: 'jimjar' },
      new: null,
      destination: {
        campaign_id: 'oota',
        remote_alias: 'origin',
        branch_ref: 'refs/heads/main',
        endpoint: 'git@example:oota.git',
      },
      baseline: { revision: 'rev-1' },
    })
    mocks.confirmLineageRemote.mockResolvedValueOnce({
      publication_status: 'confirmed',
      request_id: 'req-rec-1',
      local_reconciliation_pending: true,
      reason: 'local authority update failed after push',
    })
    mocks.retryNpcPublication.mockResolvedValueOnce({
      publication_status: 'confirmed',
      request_id: 'req-rec-1',
      local_reconciliation_pending: false,
      remote_revision: 'rev-3',
    })

    const w = mount(NpcLineage)
    await flushPromises()

    expect(w.get('[data-testid=checks-list]').text()).not.toContain('draft_signoff')
    await w.get('[data-testid=remote-preview-btn]').trigger('click')
    await flushPromises()
    await w.get('[data-testid=remote-confirm-btn]').trigger('click')
    await flushPromises()
    expect(w.find('[data-testid=notice-banner]').exists()).toBe(false)
    expect(w.get('[data-testid=remote-result-card]').text()).toContain('local authority update failed after push')
    expect(w.get('[data-testid=remote-retry-btn]').text()).toContain('req-rec-1')

    await w.get('[data-testid=remote-retry-btn]').trigger('click')
    await flushPromises()
    expect(w.get('[data-testid=notice-banner]').text()).toContain('Recovered remote publication request req-rec-1')
  })

  it('designates remote destination with optional lineage_plan and filters Section 3 without clobbering Section 1', async () => {
    mocks.routeQuery = { plan: 'plan-1' }
    mocks.fetchLineageStatus
      .mockResolvedValueOnce(baseStatus())
      .mockResolvedValueOnce(baseStatus())
      .mockResolvedValueOnce(baseStatus({
        lineage: {},
        retired: [{ plan_id: 'p-ret', slug: 'jimjar', reason: 'duplicate', range: 'ch002-070' }],
      }))
    mocks.fetchLineagePlan.mockResolvedValue(basePlan())
    mocks.designateNpcDestination.mockResolvedValueOnce({
      destination: {
        campaign_id: 'oota',
        remote_alias: 'origin',
        branch_ref: 'refs/heads/main',
        endpoint: 'git@example:oota.git',
      },
      baseline: { revision: 'rev-1' },
      designated: true,
    })

    const w = mount(NpcLineage)
    await flushPromises()

    await w.get('[data-testid=dest-remote-input]').setValue('origin')
    await w.get('[data-testid=dest-branch-input]').setValue('refs/heads/main')
    await w.get('[data-testid=dest-lineage-input]').setValue('plan-1')
    await w.get('[data-testid=dest-submit-btn]').trigger('click')
    await flushPromises()
    expect(mocks.designateNpcDestination).toHaveBeenCalledWith('origin', 'refs/heads/main', 'plan-1')

    await w.get('[data-testid=slug-filter-input]').setValue('jimjar')
    await w.get('[data-testid=slug-filter-btn]').trigger('click')
    await flushPromises()
    expect(mocks.fetchLineageStatus).toHaveBeenLastCalledWith('jimjar')
    expect(w.get('[data-testid=retired-list]').text()).toContain('jimjar')
    // Section 1 saved plans dropdown still retains its options.
    expect(w.get('[data-testid=saved-plan-select]').text()).toContain('plan-1')
  })
})

it('shows a correction refusal, invalidates a changed preview and recovers a saved CLI preview', async () => {
  const preview = {
    preview_sha256: 'a'.repeat(64), head: 'b'.repeat(40), destination: { branch_ref: 'refs/heads/published' },
    cause: { kind: 'gm-ruling', reference: 'Harper Seat' },
    members: [{ slug: 'harper-seat', draft: 'draft.md', approval: { review_id: 'review-1' }, diff: '+Harper Seat' }],
  }
  mocks.reviewCorrection.mockRejectedValueOnce(new Error('harper-seat: custody proof is missing'))
  mocks.reviewCorrection.mockResolvedValueOnce(preview)
  mocks.showCorrection.mockResolvedValueOnce(preview)
  mocks.confirmCorrection.mockResolvedValueOnce({
    publication_status: 'unconfirmed', request_id: 'request-1', local_reconciliation_pending: true,
  })
  mocks.retryNpcPublication.mockResolvedValueOnce({
    publication_status: 'confirmed', request_id: 'request-1', local_reconciliation_pending: false,
  })
  const wrapper = mount(NpcCorrection, { props: { published: [] } })
  const inputs = wrapper.findAll('input')
  const click = async (label: string) => {
    const node = wrapper.findAll('button').find(button => button.text() === label)
    expect(node).toBeDefined()
    await node!.trigger('click')
    await flushPromises()
  }
  await inputs[0].setValue('harper-seat')
  await inputs[1].setValue('draft.md')
  await inputs[2].setValue('Harper Seat')
  await click('Check correction')
  expect(wrapper.get('[role="alert"]').text()).toContain('custody proof is missing')
  await click('Save correction preview')
  await inputs[2].setValue('Changed')
  expect(wrapper.text()).not.toContain('Confirm correction publication')
  await click('Load correction preview')
  await click('Confirm correction publication')
  expect(mocks.confirmCorrection).toHaveBeenCalledWith(preview.preview_sha256)
  expect(wrapper.text()).toContain('Local reconciliation is pending')
  await click('Retry request')
  expect(mocks.retryNpcPublication).toHaveBeenCalledWith('request-1')
  expect(wrapper.text()).toContain('Publication confirmed')
})
