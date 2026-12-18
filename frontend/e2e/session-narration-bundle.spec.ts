import { expect, test } from '@playwright/test'
import {
  bundlePartial,
  bundleSuccess,
  bundleUnreconcilable,
  bundleZeroWritePartial,
  installSessionNarrationBundleMocks,
  openReadySessionEditor,
} from './fixtures/sessionNarrationBundle'

test('shows ordered narrator and replacement scope before spending tokens', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page)
  await openReadySessionEditor(page)

  await expect(page.getByRole('button', { name: 'Narrate', exact: true })).toBeVisible()
  await page.getByRole('button', { name: /Narrate all in one call/ }).click()

  const dialog = page.getByRole('dialog', { name: 'Narrate all in one call' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('3 scenes in plan order · 48,000 token total ceiling')
  const rows = dialog.getByRole('listitem')
  await expect(rows).toHaveCount(3)
  await expect(rows.nth(0)).toContainText('The First Door')
  await expect(rows.nth(0)).toContainText('Alice')
  await expect(rows.nth(0)).toContainText('new')
  await expect(rows.nth(1)).toContainText('A Name in the Ledger')
  await expect(rows.nth(1)).toContainText('Bob')
  await expect(rows.nth(1)).toContainText('will replace')
  await expect(rows.nth(2)).toContainText('Rain on the Quay')
  expect(mocks.bundleRequests).toEqual([])
})

test('cancel closes the confirmation without making a bundle request', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page)
  await openReadySessionEditor(page)

  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Narrate all in one call' })).toBeHidden()
  expect(mocks.bundleRequests).toEqual([])
})

test('materializes every displayed index and shows report-derived success', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page, bundleSuccess)
  await openReadySessionEditor(page)
  const initialSceneRequests = mocks.sceneRequests.count

  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Narrate 3 in one call' }).click()

  await expect(page.getByText('Bundled narration complete — 3/3 scenes written.')).toBeVisible()
  await expect(page.getByText(/\$ sd_narrate --batch-scenes --scene 1 2 3/)).toBeVisible()
  await expect.poll(() => mocks.bundleRequests.length).toBe(1)
  const request = new URL(mocks.bundleRequests[0])
  expect(request.searchParams.getAll('scene')).toEqual(['1', '2', '3'])
  await expect.poll(() => mocks.sceneRequests.count).toBeGreaterThan(initialSceneRequests)
})

test('saves a dirty raw scene before launching the bundle', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page, bundleSuccess)
  await openReadySessionEditor(page)

  await page.getByText('The First Door', { exact: true }).click()
  const editor = page.locator('textarea.editor-ta')
  await editor.fill('- edited reviewed source\n')
  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Narrate 3 in one call' }).click()
  await expect(page.getByText('Bundled narration complete — 3/3 scenes written.')).toBeVisible()

  expect(mocks.mutations.indexOf('save')).toBeGreaterThanOrEqual(0)
  expect(mocks.mutations.indexOf('save')).toBeLessThan(mocks.mutations.indexOf('bundle'))
})

test('partial completion names recovery scenes and keeps current-scene narration available', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page, bundlePartial)
  await openReadySessionEditor(page)
  const initialSceneRequests = mocks.sceneRequests.count

  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Narrate 3 in one call' }).click()

  await expect(page.getByText(/Bundled narration partial — 1\/3 written/)).toBeVisible()
  await expect(page.getByText(/Scene 2 — A Name in the Ledger/)).toBeVisible()
  await expect(page.getByText(/Scene 3 — Rain on the Quay/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Narrate', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /Narrate all in one call/ })).toBeEnabled()
  await expect.poll(() => mocks.sceneRequests.count).toBeGreaterThan(initialSceneRequests)
})

test('unreconcilable completion has distinct no-write status and leaves recovery actions', async ({ page }) => {
  await installSessionNarrationBundleMocks(page, bundleUnreconcilable)
  await openReadySessionEditor(page)

  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Narrate 3 in one call' }).click()

  await expect(page.getByText(/Bundled response could not be reconciled — no bundle output was written/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Narrate', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /Narrate all in one call/ })).toBeEnabled()
})

test('zero-write partial remains a recoverable partial outcome', async ({ page }) => {
  await installSessionNarrationBundleMocks(page, bundleZeroWritePartial)
  await openReadySessionEditor(page)

  await page.getByRole('button', { name: /Narrate all in one call/ }).click()
  await page.getByRole('button', { name: 'Narrate 3 in one call' }).click()

  await expect(page.getByText(/Bundled narration partial — 0\/3 written/)).toBeVisible()
  await expect(page.getByText(/Scene 1 — The First Door/)).toBeVisible()
  await expect(page.getByText(/Scene 3 — Rain on the Quay/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Narrate', exact: true })).toBeVisible()
})

test('drawer distinguishes sequential, bundled, and provider batch controls', async ({ page }) => {
  await installSessionNarrationBundleMocks(page)
  await openReadySessionEditor(page)

  await page.getByRole('button', { name: 'Config ⚙', exact: true }).click()
  await expect(page.getByText('Content bundling and provider Message Batches are separate choices.')).toBeVisible()
  await expect(page.locator('#narrate-batch-token-limit')).toHaveValue('48000')
  await expect(page.getByText('Per-scene output cap for sequential narration.')).toBeVisible()
})

for (const [width, height] of [[1280, 720], [1024, 600]]) {
  test(`editor actions and wizard navigation stay reachable at ${width}×${height}`, async ({ page }) => {
    await installSessionNarrationBundleMocks(page)
    await page.route('**/api/editor/scene-roster', route => route.fulfill({ json: { scenes: [] } }))
    await page.route(url => url.pathname === '/api/editor/activity', route => route.fulfill({ json: { entries: [] } }))
    await page.setViewportSize({ width, height })
    await openReadySessionEditor(page)

    const wizard = page.getByRole('navigation', { name: 'Workflow steps' })
    await expect(wizard.getByRole('button', { name: 'Prev' })).toBeInViewport({ ratio: 1 })
    await expect(wizard.getByRole('button', { name: 'Next' })).toBeInViewport({ ratio: 1 })
    const steps = wizard.locator('button.step')
    await expect(steps).toHaveCount(7)
    await steps.first().focus()
    for (const step of await steps.all()) {
      await expect(step).toBeFocused()
      await expect(step).toBeInViewport({ ratio: 1 })
      await page.keyboard.press('Tab')
    }
    const plan = wizard.getByRole('button', { name: 'Plan & Check' })
    await plan.focus()
    await plan.press('Enter')
    await expect(page).toHaveURL(/stage=plan/)
    await expect(plan).toHaveAttribute('aria-current', 'step')

    const toolbar = page.locator('.editor-global-header')
    for (const action of ['Check Consistency', 'Compare Voice', 'Plan & Check', 'Assemble →', 'Config ⚙']) {
      await expect(toolbar.getByRole('button', { name: action, exact: true })).toBeInViewport({ ratio: 1 })
    }
    const sceneActions = page.getByRole('group', { name: 'Scene actions' })
    await expect(sceneActions.getByRole('checkbox', { name: 'Reviewed' })).toBeInViewport({ ratio: 1 })
    await expect(sceneActions.getByRole('button', { name: 'Open narration in Typora' })).toBeInViewport({ ratio: 1 })
    const config = toolbar.getByRole('button', { name: 'Config ⚙' })
    await config.click()
    await expect(page.getByRole('heading', { name: 'Config', exact: true })).toBeVisible()
    await page.getByTitle('Close drawer').click()
    await toolbar.getByRole('button', { name: 'Assemble →' }).click()
    await expect(page).toHaveURL(/\/workflow\/editor\/review$/)
    await expect(page.getByRole('heading', { name: 'Review & Assemble' })).toBeVisible()
  })
}

test('bundled confirmation contains keyboard focus and returns it on Escape', async ({ page }) => {
  const mocks = await installSessionNarrationBundleMocks(page)
  await openReadySessionEditor(page)
  const trigger = page.getByRole('button', { name: /Narrate all in one call/ })
  await trigger.focus()
  await trigger.press('Enter')

  const dialog = page.getByRole('dialog', { name: 'Narrate all in one call' })
  const dismiss = dialog.getByRole('button', { name: 'Cancel bundled narration' })
  await expect(dismiss).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('list', { name: 'Bundled narration scene scope' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: 'Cancel', exact: true })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(dialog.getByRole('button', { name: 'Narrate 3 in one call' })).toBeFocused()
  await page.keyboard.press('Tab')
  // The browser may briefly focus its own chrome at a native dialog's tab boundary.
  const behindDialog = await page.evaluate(() => document.querySelector('#app')!.contains(document.activeElement))
  expect(behindDialog).toBe(false)
  await page.keyboard.press('Escape')
  await expect(dialog).toBeHidden()
  await expect(trigger).toBeFocused()
  expect(mocks.bundleRequests).toEqual([])
})
