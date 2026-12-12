import { randomBytes, randomUUID } from 'node:crypto'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const screenshots = process.env.DEVSECOPS_BYO_SCREENSHOTS

async function capture(page: Page, name: string) {
  if (!screenshots) return
  await mkdir(screenshots, { recursive: true })
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    window.scrollTo(0, 0)
  })
  await page.screenshot({ path: resolve(screenshots, name + '.png'), fullPage: true, animations: 'disabled' })
}

async function prepareWorkspace(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/')
  await page.getByRole('button', { name: 'Create an account' }).click()
  await page.getByLabel('Full name').fill('Morgan Chen')
  await page.getByLabel('Email address').fill(`byo-${randomUUID()}@example.com`)
  await page.getByLabel('Password', { exact: true }).fill(randomBytes(24).toString('base64url'))
  await page.getByRole('button', { name: 'Create account' }).click()
  await page.getByLabel('Workspace name').fill('BYO GitHub Ops')
  await page.getByRole('button', { name: 'Create workspace' }).click()
  await expect(page.getByRole('heading', { name: 'Overview', exact: true })).toBeVisible()
}

test('Go 1.22 runtime validates cleanly and BYO AI + GitHub workflow views render without errors', async ({ page }) => {
  test.setTimeout(120_000)
  const pageErrors: string[] = []
  page.on('pageerror', err => pageErrors.push(err.message))
  await prepareWorkspace(page)

  // 1. Verify Go 1.22 runtime saves and builds canonical graph without runtime_version_unavailable
  await page.getByRole('link', { name: 'Import & deploy' }).click()
  await page.getByText('Try a synthetic repository').click()
  await page.getByLabel('Demonstration repository').selectOption('go')
  await page.getByRole('button', { name: 'Import example' }).click()
  await page.getByRole('button', { name: 'Analyze repository' }).click()
  await page.getByRole('button', { name: 'Review build settings' }).click()
  await page.getByLabel('Runtime version').fill('1.22')
  await page.getByRole('button', { name: 'Save and continue' }).click()
  await expect(page.getByRole('heading', { name: 'Variables', exact: true })).toBeVisible()
  await page.getByLabel('Environment', { exact: true }).selectOption('testing')
  await page.getByRole('button', { name: 'Skip variables and save' }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline configuration' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByRole('button', { name: /Build ·/ }).click()
  await expect(page.getByRole('region', { name: 'Stage configuration' })).toContainText('golang:1.22-bookworm')
  await page.getByRole('button', { name: 'Validate and save' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Pipeline version 1 saved.' })).toBeVisible()
  await capture(page, 'pipeline-go-122-builder')

  // 2. Verify AI Providers (10 providers, 3 local connection modes, live Ollama probe & agent routing)
  await page.getByRole('link', { name: 'AI Agents', exact: true }).click()
  await page.getByRole('link', { name: 'Provider settings' }).click()
  await expect(page.getByRole('heading', { name: 'Connected providers' })).toBeVisible()
  await page.getByRole('button', { name: 'Add provider' }).click()
  await expect(page.getByLabel('Local AI connection mode')).toBeVisible()
  await page.getByLabel('Local AI connection mode').selectOption('remote_tunnel')
  await expect(page.getByText(/authenticated VPN, SSH tunnel, or private connector/i)).toBeVisible()
  await page.getByLabel('Local AI connection mode').selectOption('same_host')
  await page.getByLabel('Name').fill('Local Ollama')
  await page.getByRole('combobox', { name: 'Model' }).fill('qwen2.5:1.5b')
  await page.getByRole('button', { name: 'Save provider' }).click()
  await expect(page.getByText('Local Ollama').first()).toBeVisible()
  await page.getByRole('button', { name: 'Test connectivity' }).last().click()
  await expect(page.getByText('AI provider connected')).toBeVisible({ timeout: 45_000 })
  await expect(page.getByText(/Model execution verified/i)).toBeVisible()
  await page.getByRole('button', { name: 'Edit' }).last().click()
  await capture(page, 'ai-providers-modes')
  await page.getByRole('button', { name: 'Cancel' }).click()

  await expect(page.getByRole('heading', { name: 'Agent routing' })).toBeVisible()
  await page.getByRole('heading', { name: 'Agent routing' }).scrollIntoViewIfNeeded()
  if (screenshots) await page.screenshot({ path: resolve(screenshots, 'ai-agent-routing.png'), fullPage: true, animations: 'disabled' })

  // 3. Verify Environments & Deployments workspace protection status
  await page.getByRole('link', { name: 'Environments', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Production' })).toBeVisible()
  await capture(page, 'deployment-authorization')

  expect(pageErrors).toEqual([])
})
