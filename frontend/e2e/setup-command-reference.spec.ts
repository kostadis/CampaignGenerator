import { expect, test } from '@playwright/test'
import { installAppShellMocks } from './fixtures/appShell'

test('the sheet conversion control stays reachable with the command reference open', async ({ page }) => {
  await installAppShellMocks(page, { catchAll: true })
  const index = Array.from({ length: 76 }, (_, i) => `  tool-${i}  Example command.\n`).join('')
  await page.route('**/api/setup/command-index', route => route.fulfill({
    contentType: 'text/event-stream',
    body: `data: ${JSON.stringify(index)}\n\nevent: done\ndata: {"returncode":0}\n\n`,
  }))
  await page.goto('/setup/dnd-sheet')
  const reference = page.locator('details.command-reference')
  await reference.getByText('Command reference').click()
  await expect(reference.getByLabel('CampaignGenerator commands')).toContainText('tool-75')

  // Scroll in the margin, outside the command list's own scroll area.
  const main = await page.locator('main.app-main').boundingBox()
  if (!main) throw new Error('Setup page is not visible')
  await page.mouse.move(main.x + main.width - 20, main.y + main.height / 2)
  await page.mouse.wheel(0, 650)
  await expect(page.getByRole('button', { name: 'Convert Sheet' })).toBeInViewport({ ratio: 1 })
  await expect(reference).toHaveAttribute('open', '')
})
