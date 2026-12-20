import { expect, test } from '@playwright/test'
import { installAppShellMocks } from './fixtures/appShell'

for (const [width, height] of [[1280, 720], [1024, 600]]) {
  test(`roster import reports valid and renamed exports at ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await installAppShellMocks(page, { catchAll: true })
    await page.route('**/api/setup/selection/resolved*', route => route.fulfill({ json: {
      model: 'claude-sonnet-4-6',
      backend: 'anthropic',
      model_origin: 'platform',
      backend_origin: 'platform',
      compatible: true,
      batch: false,
      batch_origin: 'platform',
    } }))
    await page.route('**/api/config/path-status?*', route => route.fulfill({ json: { exists: true } }))
    const original = `imports/${'long-folder/'.repeat(12)}account_67390528.pdf`
    const renamed = 'imports/Renamed.pdf'
    const unknown = 'imports/account_123.pdf'
    const roster = 'config/party.yaml'
    const destination = 'docs/party/Orsik.md'
    const refusal = 'REFUSED Renamed.pdf: use the original D&D Beyond export filename.'
    const missingMapping = 'REFUSED account_123.pdf: D&D Beyond ID 123 has no mapping in config/party.yaml.'
    const calls: URLSearchParams[] = []
    await page.route('**/api/setup/command-index', route => route.fulfill({
      contentType: 'text/event-stream',
      body: 'data: "dnd_sheet  Convert a character sheet."\n\nevent: done\ndata: {"returncode":0}\n\n',
    }))
    await page.route('**/api/setup/run/dnd-sheet?*', route => {
      calls.push(new URL(route.request().url()).searchParams)
      const messages = `Matched roster entry: Orsik (${original} -> ${destination})\n`
        + `${refusal}\n${missingMapping}\nSaved to: ${destination}\n`
      return route.fulfill({
        contentType: 'text/event-stream',
        body: `data: ${JSON.stringify(messages)}\n\nevent: done\ndata: {"returncode":1}\n\n`,
      })
    })

    await page.goto('/setup/dnd-sheet')
    const reference = page.locator('details.command-reference')
    await reference.getByText('Command reference').click()
    const pdfs = page.getByRole('textbox', { name: 'PDF files' })
    await pdfs.fill(original)
    await page.getByRole('textbox', { name: /Output file/ }).fill('scratch.md')
    await page.getByRole('textbox', { name: /Party config/ }).fill(roster)
    await pdfs.fill(`${original}\n${renamed}\n${unknown}`)

    const guidance = page.getByRole('link', { name: 'Party Document' })
    const main = page.locator('main.app-main')
    const box = await main.boundingBox()
    if (!box) throw new Error('Setup page is not visible')
    await page.mouse.move(box.x + box.width - 24, box.y + box.height / 2)
    await page.mouse.wheel(0, 780)
    await expect(guidance).toBeInViewport()
    await expect(page.getByText('account_67390528.pdf', { exact: true }).last()).toBeVisible()
    await expect(page.getByRole('status')).toContainText('single-file output is inactive')

    await guidance.focus()
    const convert = page.getByRole('button', { name: 'Convert Sheet' })
    for (let i = 0; i < 12 && !(await convert.evaluate(el => el === document.activeElement)); i++) {
      await page.keyboard.press('Tab')
    }
    await expect(convert).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(page.getByText('Exit code: 1')).toBeVisible()
    const output = page.getByLabel('Run output')
    await expect(output).toContainText(refusal)
    await expect(output).toContainText(missingMapping)
    await expect(output).toContainText(`Saved to: ${destination}`)
    await page.keyboard.press('Tab')
    await expect(page.getByRole('button', { name: 'Clear' })).toBeFocused()
    await page.keyboard.press('Tab')
    await expect(output).toBeFocused()
    await expect(output).toBeInViewport()
    await expect(reference).toHaveAttribute('open', '')
    expect(calls).toHaveLength(1)
    expect(calls[0].getAll('pdfs')).toEqual([original, renamed, unknown])
    expect(calls[0].get('party_config')).toBe(roster)
    expect(calls[0].has('output')).toBe(false)
    expect(calls[0].has('output_dir')).toBe(false)
  })
}
