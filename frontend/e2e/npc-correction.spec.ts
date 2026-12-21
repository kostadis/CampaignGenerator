import { expect, test } from '@playwright/test'
import { installAppShellMocks } from './fixtures/appShell'

const digest = 'a'.repeat(64)
const base = '/api/summary-native/npc-lineage'
const preview = {
  preview_sha256: digest,
  destination: { branch_ref: 'refs/heads/published' },
  head: 'b'.repeat(40),
  cause: { kind: 'gm-ruling', reference: 'Harper Seat' },
  members: [{
    slug: 'harper-seat',
    draft: 'docs/npcs/summary_native/ch002-061/draft/npc_harper-seat.md',
    approval: { review_id: 'npc-review-fixture' },
    diff: Array.from({ length: 36 }, () => '+' + 'Harper Seat '.repeat(100)).join('\n'),
  }],
}

for (const [width, height] of [[1280, 720], [1024, 600]]) {
  test(`signed correction preview and confirmation are reachable at ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await installAppShellMocks(page, { catchAll: true })
    await page.route(`**${base}/status*`, route => route.fulfill({ json: {
      lineage: {}, retired: [], published_slugs: [{ slug: 'harper-seat' }], plans: [], destination_configured: true,
    } }))
    await page.route(`**${base}/corrections/preflight`, route => route.fulfill({
      status: 422, json: { error: 'harper-seat: custody proof is missing' },
    }))
    await page.route(`**${base}/corrections/preview`, route => route.fulfill({ json: preview }))
    await page.route(`**${base}/corrections/preview/${digest}`, route => route.fulfill({ json: preview }))
    await page.route(`**${base}/corrections/confirm`, route => {
      expect(route.request().postDataJSON()).toEqual({ preview_sha: digest })
      return route.fulfill({ json: {
        publication_status: 'confirmed', published: true, request_id: 'correction-request',
        local_reconciliation_pending: false,
      } })
    })
    await page.goto('/grounding/npc-lineage')
    await page.getByText('Publish signed dossier corrections', { exact: true }).click()
    await page.getByLabel('Published slug', { exact: true }).fill('harper-seat')
    await page.getByLabel('Campaign-relative draft path').fill(preview.members[0].draft)
    await page.getByLabel('Cause reference').fill('Harper Seat')
    await page.getByRole('button', { name: 'Check correction' }).click()
    await expect(page.getByRole('alert').filter({ hasText: 'custody proof is missing' })).toBeVisible()
    await page.getByRole('button', { name: 'Save correction preview' }).click()
    await expect(page.getByLabel('Saved preview digest')).toHaveValue(digest)
    await page.getByLabel('Cause reference').fill('Changed after preview')
    await expect(page.getByRole('button', { name: 'Confirm correction publication' })).toHaveCount(0)
    await page.getByRole('button', { name: 'Load correction preview' }).click()
    const diff = page.getByLabel('Correction diff for harper-seat')
    await diff.scrollIntoViewIfNeeded()
    await diff.focus()
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('ArrowRight')
    await expect.poll(() => diff.evaluate(el => el.scrollTop > 0 && el.scrollLeft > 0)).toBe(true)
    await page.keyboard.press('Tab')
    const confirm = page.getByRole('button', { name: 'Confirm correction publication' })
    await expect(confirm).toBeFocused()
    await expect(confirm).toBeInViewport()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('status').filter({ hasText: 'Publication confirmed' })).toBeVisible()
  })
}
