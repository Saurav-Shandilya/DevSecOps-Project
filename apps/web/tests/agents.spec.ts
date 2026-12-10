import { randomBytes, randomUUID } from 'node:crypto'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

async function capture(page: Page, filename: string) {
  const directory = process.env.DEVSECOPS_PHASE5_SCREENSHOTS
  if (!directory) return
  await mkdir(directory, { recursive: true })
  await page.screenshot({ path: resolve(directory, filename + '.png'), fullPage: true, animations: 'disabled' })
}

test('real Ollama investigation, graph, assistant and responsive themes', async ({ page }) => {
  test.skip(process.env.DEVSECOPS_LIVE_AI !== '1', 'Start the local Ollama model and isolated fixture worker first.')
  test.setTimeout(440_000)
  await page.setViewportSize({ width: 1440, height: 970 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Sam Rivera')
  await page.getByLabel('Email address').fill(`phase5-${randomUUID()}@example.com`)
  await page.getByLabel('Password', { exact: true }).fill(randomBytes(24).toString('base64url'))
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill('Delivery Engineering')
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page.getByRole('link', { name: 'AI Agents', exact: true })).toBeVisible()
  const current = await page.request.get('/api/v1/me').then(response => response.json())
  const org = current.workspaces[0].id as string
  const origin = new URL(page.url()).origin
  async function api(path: string, data?: object, method?: string) {
    const response = await page.request.fetch('/api/v1/organizations/' + org + path, {
      method: method ?? (data ? 'POST' : 'GET'), data,
      headers: { Origin: origin, 'X-CSRF-Token': current.csrf_token },
    })
    expect(response.ok(), path).toBeTruthy()
    return response.json()
  }
  await page.getByRole('link', { name: 'AI Agents', exact: true }).click()
  await page.getByRole('link', { name: 'Provider settings' }).click()
  await page.getByLabel('Enable investigations').check()
  await page.getByRole('button', { name: 'Save provider' }).click()
  await expect(page.getByText('Untested', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Test connectivity' }).click()
  await expect(page.getByText('Available', { exact: true })).toBeVisible({ timeout: 25_000 })
  const initial = await api('/execution-fixtures/build-failure/import', {})
  const project = '/projects/' + initial.project_id
  const detect = await api(project + '/onboarding/detect', { revision: initial.revision })
  const draft = await api(project + '/onboarding/build', { revision: detect.revision, configuration: {
    project_name: 'Build failure fixture', framework: 'Node.js', root: '.', build: 'npm run build',
    test: 'node --test', output_directory: 'dist',
  } }, 'PUT')
  const preview = await api(project + '/pipeline/preview', {})
  const version = await api(project + '/pipeline/versions', { revision: draft.revision, graph: preview.graph })
  const run = await api(project + '/executions', { request_id: randomUUID(), revision: draft.revision,
    pipeline_version_id: version.id, environment_revision: 0, skip_variables: true, environment: 'testing' })
  await expect.poll(async () => (await api(project + '/executions/' + run.id)).status, { timeout: 40_000 }).toBe('failed')
  const root = `/workspaces/${org}`
  await page.goto(root + project + '/executions/' + run.id + '?tab=AI%20analysis')
  await page.getByRole('button', { name: 'Investigate with AI' }).click()
  await expect(page.getByRole('heading', { name: 'Investigation workspace' })).toBeVisible()
  await expect(page.locator('.ai-flow-node').filter({ hasText: 'Build' })).toBeVisible({ timeout: 110_000 })
  await expect(page.getByRole('heading', { name: 'Build agent', exact: true })).toBeVisible({ timeout: 230_000 })
  await expect(page.getByText('Confirmed observations').first()).toBeVisible()
  await page.getByRole('button', { name: 'Auto layout' }).click()
  await expect(page.locator('html')).not.toHaveClass(/dark/)
  await capture(page, 'investigation-orchestration')
  await page.locator('.ai-task').filter({ hasText: 'Build' }).first().click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await capture(page, 'agent-tool-drawer')
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await expect(page.getByRole('button', { name: 'Accept for review' })).toBeVisible({ timeout: 100_000 })
  await page.goto(root + '/agents')
  await expect(page.getByRole('heading', { name: 'Recent investigations' })).toBeVisible()
  await capture(page, 'agents-dashboard')
  await page.goto(root + `/agents/assistant?project=${initial.project_id}&run=${run.id}`)
  await page.getByLabel('Ask about your project').fill('Why did my pipeline fail?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByText('Why did my pipeline fail?', { exact: true }).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Build agent', exact: true })).toBeVisible({ timeout: 230_000 })
  await capture(page, 'contextual-assistant')
  await page.getByRole('button', { name: 'Use dark theme' }).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.setViewportSize({ width: 390, height: 900 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await capture(page, 'assistant-dark-mobile')
})
