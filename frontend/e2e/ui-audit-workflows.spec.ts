import { expect, test, type Page } from '@playwright/test'
import { installAppShellMocks } from './fixtures/appShell'

async function fillQuery(page: Page) {
  await page.goto('/prep/query')
  await page.locator('.path-field input').fill('docs/timeline.md')
  const query = page.getByRole('textbox', { name: 'Query', exact: true })
  await query.fill('Where did the party meet?')
  await expect(query).toHaveAccessibleName('Query')
}

test('Query Summaries scrolls to the run action and its error in a short window', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 430 })
  await installAppShellMocks(page, { catchAll: true })
  await page.route('**/api/prep/run/query?*', route => route.fulfill({
    contentType: 'text/event-stream',
    body: 'data: "Query fixture error"\n\nevent: done\ndata: {"returncode":1}\n\n',
  }))
  await fillQuery(page)

  await page.getByRole('button', { name: 'Show advanced options' }).click()
  const run = page.getByRole('button', { name: 'Run Query' })
  await page.mouse.move(600, 390)
  await page.mouse.wheel(0, 1400)
  await expect(run).toBeInViewport({ ratio: 1 })
  await run.focus()
  await run.press('Enter')
  await expect(page.getByText('Exit code: 1')).toBeVisible()
  await page.mouse.wheel(0, 1400)
  await expect(page.getByText('Query fixture error')).toBeInViewport()
})

test('Settings scrolls to local config and uses the shared wiring action style', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 480 })
  await installAppShellMocks(page, { catchAll: true })
  await page.goto('/settings')
  await page.getByRole('textbox', { name: 'Source checkout' }).fill('/fixture/old')
  const move = page.getByRole('button', { name: 'Move wiring' })
  await expect(move).toBeEnabled()
  await expect(move).toHaveClass(/btn-primary/)
  await move.focus()
  await expect(move).toHaveCSS('outline-style', 'solid')

  const local = page.getByText('local (.campaigngenerator.local.yaml — machine-only)', { exact: true })
  await page.mouse.move(880, 400)
  await page.mouse.wheel(0, 1200)
  await expect(local).toBeInViewport({ ratio: 1 })
  await local.click()
  await expect(page.locator('details[open]').filter({ has: local })).toHaveCount(1)
})

test('streaming output follows the end only when the reader is already there', async ({ page }) => {
  await installAppShellMocks(page, { catchAll: true })
  await page.addInitScript(() => {
    class FixtureEventSource extends EventTarget {
      onmessage?: (event: MessageEvent<string>) => void

      constructor() {
        super()
        Object.defineProperty(window, 'emitFixtureOutput', {
          value: (text: string) => this.onmessage?.(new MessageEvent('message', {
            data: JSON.stringify(text),
          })),
          configurable: true,
        })
      }

      close() {}
    }

    Object.defineProperty(window, 'EventSource', { value: FixtureEventSource })
  })
  await fillQuery(page)
  await page.getByRole('button', { name: 'Run Query' }).click()

  const send = (text: string) => page.evaluate(chunk => {
    (window as Window & { emitFixtureOutput: (chunk: string) => void }).emitFixtureOutput(chunk)
  }, text)
  const output = page.locator('.stream-output')
  const distanceFromEnd = () => output.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)
  await send('Early warning\n' + 'Progress\n'.repeat(60))
  await expect(output).toContainText('Early warning')
  await expect.poll(distanceFromEnd).toBeLessThanOrEqual(2)

  await output.evaluate(el => { el.scrollTop = 0 })
  await send('More progress\n')
  await expect(output).toContainText('More progress')
  await expect.poll(() => output.evaluate(el => el.scrollTop)).toBe(0)

  await output.evaluate(el => { el.scrollTop = el.scrollHeight })
  await send('Final progress\n')
  await expect(output).toContainText('Final progress')
  await expect.poll(distanceFromEnd).toBeLessThanOrEqual(2)
})

test('Ensemble preserves draft diffs and links directly to whole-bundle promotion', async ({ page }) => {
  await installAppShellMocks(page, { catchAll: true })
  await page.route('**/api/ensemble/config', route => route.fulfill({ json: {
    chapters_selected: [], extract: { backend: 'anthropic' }, synthesize: { backend: 'anthropic' },
    paths: { inventory: '', merged_out: 'docs/ensemble/merged.json' }, tuning: {}, merge: {},
    planning: { synth_mode: 'config', npc: [], arc_scores: [], context: [], depth: 'scene', force_include: [] },
  } }))
  await page.route(url => url.pathname === '/api/ensemble/diff', route => route.fulfill({ json: { diff: '+Reviewed draft line' } }))
  await page.goto('/ensemble/synthesize')
  await page.getByRole('button', { name: 'Diff vs live' }).first().click()
  await expect(page.getByText('+Reviewed draft line', { exact: false })).toBeVisible()
  await expect(page.getByRole('button', { name: /Promote/ })).toHaveCount(0)
  await page.getByRole('link', { name: 'Summary-native Promotion', exact: true }).first().click()
  await expect(page).toHaveURL(/\/grounding\/promotion$/)
})
