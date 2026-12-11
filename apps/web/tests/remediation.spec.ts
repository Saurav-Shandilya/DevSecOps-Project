import { expect, test } from '@playwright/test'
import { randomBytes, randomUUID } from 'node:crypto'
import { mkdirSync } from 'node:fs'

const output = process.env.DEVSECOPS_PHASE6_SCREENSHOTS

test('private Ollama patch, reviewer approval, Git validation, and responsive remediation views', async ({ page, playwright }) => {
  test.skip(process.env.DEVSECOPS_LIVE_REMEDIATION !== '1', 'Requires the private Phase 6 writer, runner and Ollama.')
  test.setTimeout(380_000)
  await page.setViewportSize({ width: 1536, height: 1000 })
  const origin = process.env.DEVSECOPS_TEST_URL ?? 'https://localhost:8443'
  const api = page.request
  const account = { name: 'Remediation operator', email: `phase6-${randomUUID()}@example.com`,
    password: randomBytes(24).toString('base64url') }
  const session = await (await api.post('/api/v1/auth/register', { data: account, headers: { Origin: origin } })).json()
  const headers = { Origin: origin, 'X-CSRF-Token': session.csrf_token }
  async function post(path: string, data: object = {}, method = 'POST', expected = 200) {
    const response = await api.fetch('/api/v1' + path, { method, data, headers, timeout: 65_000 })
    expect(response.status(), await response.text()).toBe(expected)
    return response.json()
  }
  const organization = await post('/organizations', { name: 'Private remediation verification' }, 'POST', 201)
  const root = '/organizations/' + organization.id
  await post(root + '/ai/settings', { revision: 0, enabled: true, agents: ['build'], timeout_seconds: 100,
    deadline_seconds: 215, output_tokens: 256, context_chars: 4800, daily_tokens: 120000 }, 'PUT')
  const fixture = await post(root + '/execution-fixtures/remediation-build/import', {}, 'POST', 201)
  const project = root + '/projects/' + fixture.project_id
  const detection = await post(project + '/onboarding/detect', { revision: fixture.revision })
  const configured = await post(project + '/onboarding/build', {
    revision: detection.revision, configuration: { project_name: 'Private build manifest', framework: 'Node.js',
      root: '.', build: 'npm run build', test: 'node --test', output_directory: 'dist' },
  }, 'PUT')
  const { graph } = await post(project + '/pipeline/preview')
  const version = await post(project + '/pipeline/versions', { revision: configured.revision, graph }, 'POST', 201)
  const run = await post(project + '/executions', { pipeline_version_id: version.id, revision: configured.revision,
    environment: 'testing', environment_revision: 0, skip_variables: true, request_id: randomUUID() }, 'POST', 201)
  await expect.poll(async () => (await (await api.get('/api/v1' + project + '/executions/' + run.id)).json()).status,
    { timeout: 100_000 }).toBe('failed')
  const job = await post(project + '/ai/investigations', { request_id: randomUUID(), run_id: run.id,
    question: 'Investigate the recorded build failure.' }, 'POST', 201)
  await expect.poll(async () => (await (await api.get('/api/v1' + project + '/ai/investigations/' + job.id)).json()).state,
    { timeout: 120_000 }).toBe('completed')
  const proposal = await post(project + '/remediation/proposals', { investigation_id: job.id })
  const storedProposal = '/api/v1' + project + '/remediation/proposals/' + proposal.id
  await expect.poll(async () => (await (await api.get(storedProposal)).json()).state,
    { timeout: 120_000 }).toBe('pending_review')
  const ui = '/workspaces/' + organization.id
  const detail = ui + '/remediation/' + fixture.project_id + '/' + proposal.id
  const screenshot = async (name: string) => {
    if (output) {
      mkdirSync(output, { recursive: true })
      await page.screenshot({ path: output + '/' + name + '.png', animations: 'disabled', fullPage: true })
    }
  }
  await page.goto(ui + '/remediation')
  await expect(page.getByRole('heading', { name: 'Remediation', exact: true })).toBeVisible()
  await expect(page.getByText('Pending approvals', { exact: true })).toBeVisible()
  await expect(page.getByText('Build remediation', { exact: true })).toBeVisible()
  await screenshot('dashboard')
  await page.goto(detail)
  await expect(page.getByRole('heading', { name: 'Proposed changes' })).toBeVisible()
  await expect(page.locator('.monaco-diff-editor')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Download patch' })).toBeVisible()
  await screenshot('monaco-diff')
  await page.goto(ui + '/approvals')
  await expect(page.getByRole('heading', { name: 'Approval Center' })).toBeVisible()
  await page.getByRole('button', { name: /Apply patch/ }).click()
  await expect(page.getByRole('link', { name: 'Open exact patch and evidence' })).toBeVisible()
  await screenshot('approval-center')
  const reviewer = await playwright.request.newContext({ baseURL: origin, ignoreHTTPSErrors: true, extraHTTPHeaders: { Origin: origin } })
  try {
    const email = `phase6-review-${randomUUID()}@example.com`
    const identity = await (await reviewer.post('/api/v1/auth/register', { data: { name: 'Independent reviewer', email,
      password: randomBytes(24).toString('base64url') } })).json()
    const invitation = await post(root + '/invitations', { email, role: 'administrator' }, 'POST', 201)
    const reviewerHeaders = { 'X-CSRF-Token': identity.csrf_token }
    expect((await reviewer.post('/api/v1/invitations/accept', { headers: reviewerHeaders, data: { code: invitation.code } })).status()).toBe(201)
    const stored = await (await api.get('/api/v1' + project + '/remediation/proposals/' + proposal.id)).json()
    const approval = '/api/v1' + project + '/remediation/approvals/' + stored.approval.id
    const approved = await reviewer.post(approval + '/decisions', { headers: reviewerHeaders, data: { action: 'approve' } })
    expect(approved.status(), await approved.text()).toBe(200)
    const applied = await reviewer.post(approval + '/apply', { headers: reviewerHeaders, data: {} })
    expect(applied.status(), await applied.text()).toBe(200)
    expect((await applied.json()).validation_run_id).toBeTruthy()
  } finally {
    await reviewer.dispose()
  }
  await page.goto(detail + '/comparison')
  await expect(page.getByText('Verified', { exact: true }).first()).toBeVisible({ timeout: 120_000 })
  await screenshot('comparison')
  expect((await api.patch('/api/v1/me/preferences', { data: { theme: 'dark' }, headers })).status()).toBe(200)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(detail)
  await expect(page.locator('html')).toHaveClass(/dark/)
  await expect(page.locator('.monaco-diff-editor')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(391)
  await screenshot('proposal-dark-mobile')
})

test('remediation dashboard renders authenticated workspace metrics', async ({ page }) => {
  const origin = process.env.DEVSECOPS_TEST_URL ?? 'https://localhost:8443'
  const registered = await page.request.post('/api/v1/auth/register', {
    headers: { Origin: origin }, data: { name: 'Private dashboard verification', email: `phase6-${randomUUID()}@example.com`,
      password: randomBytes(24).toString('base64url') },
  })
  expect(registered.status()).toBe(201)
  const session = await registered.json()
  const created = await page.request.post('/api/v1/organizations', {
    headers: { Origin: origin, 'X-CSRF-Token': session.csrf_token }, data: { name: 'Remediation qualification' },
  })
  expect(created.status()).toBe(201)
  const organization = await created.json()
  await page.setViewportSize({ width: 1536, height: 950 })
  await page.goto('/workspaces/' + organization.id + '/remediation')
  await expect(page.getByText('Verified fixes', { exact: true })).toBeVisible()
  await expect(page.getByText('Pending approvals', { exact: true })).toBeVisible()
  await expect(page.getByText('No proposals yet')).toBeVisible()
  if (output) {
    mkdirSync(output, { recursive: true })
    await page.screenshot({ path: output + '/dashboard.png', animations: 'disabled', fullPage: true })
  }
})
