import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Bot, Check, ChevronRight, ExternalLink, GitBranch, KeyRound, LockKeyhole, ShieldCheck, Sparkles,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { manager, request, scope, workspaceUrl, type User, type Workspace } from './api'
import { Failure, PageHeading, Skeleton } from './components/shared'
import { Button } from './components/ui/button'
import { ProviderIcon } from './repositories/provider-picker'
import { providers as sourceProviders, type Connection, type Items, type Provider } from './repositories/types'
import { AiStatus } from './agents/panels'
import { label, type AiOverview, type Profile, type ProfileView } from './agents/data'

interface CatalogSummary {
  items: { id: string; label: string; revision: number; profile: Profile; has_key: boolean; health: ProfileView['health'] }[]
  revision: number
  routing: { default?: string | null }
}

const aiProviders = [
  { id: 'gemini', name: 'Google Gemini', defaultModel: 'gemini-2.5-flash', keyUrl: 'https://aistudio.google.com/apikey', keyLabel: 'Google AI Studio' },
  { id: 'openai', name: 'OpenAI', defaultModel: 'gpt-4o-mini', keyUrl: 'https://platform.openai.com/api-keys', keyLabel: 'OpenAI API Keys' },
  { id: 'anthropic', name: 'Anthropic Claude', defaultModel: 'claude-sonnet-4-5', keyUrl: 'https://console.anthropic.com/settings/keys', keyLabel: 'Anthropic Console' },
  { id: 'groq', name: 'Groq', defaultModel: 'llama-3.3-70b-versatile', keyUrl: 'https://console.groq.com/keys', keyLabel: 'Groq Console' },
  { id: 'deepseek', name: 'DeepSeek', defaultModel: 'deepseek-chat', keyUrl: 'https://platform.deepseek.com/api_keys', keyLabel: 'DeepSeek Platform' },
  { id: 'openrouter', name: 'OpenRouter', defaultModel: 'openai/gpt-4o-mini', keyUrl: 'https://openrouter.ai/keys', keyLabel: 'OpenRouter Keys' },
  { id: 'compatible', name: 'Custom OpenAI-compatible API', defaultModel: 'gpt-4o-mini', keyUrl: '', keyLabel: '' },
] as const

export function useWorkspaceSetup(workspace: Workspace) {
  const isManager = manager(workspace.role)
  const root = scope(workspace.id)
  const connections = useQuery({
    queryKey: ['connections', workspace.id],
    queryFn: () => request<Items<Connection>>(root + '/connections'),
  })
  const aiOverview = useQuery({
    queryKey: ['ai', workspace.id, 'overview'],
    queryFn: () => request<AiOverview>(root + '/ai/overview'),
  })
  const aiCatalog = useQuery({
    queryKey: ['ai', workspace.id, 'providers'],
    enabled: isManager,
    queryFn: () => request<CatalogSummary>(root + '/ai/providers'),
  })
  const aiSettings = useQuery({
    queryKey: ['ai', workspace.id, 'settings'],
    enabled: isManager,
    queryFn: () => request<ProfileView>(root + '/ai/settings'),
  })

  const connectedProviders = connections.data?.items.filter(item => item.status === 'connected') ?? []
  const hasSourceProvider = connectedProviders.length > 0
  const verifiedCatalogProvider = aiCatalog.data?.items.find(
    item => item.profile.enabled && item.health.status === 'available',
  )
  const verifiedSettingsProvider = Boolean(
    aiSettings.data?.profile.enabled && aiSettings.data?.health.status === 'available',
  )
  const hasAiProvider = isManager
    ? Boolean(verifiedSettingsProvider || verifiedCatalogProvider)
    : Boolean(aiOverview.data?.enabled)
  const isLoading = connections.isPending || aiOverview.isPending || (isManager && (aiCatalog.isPending || aiSettings.isPending))
  const error = connections.error ?? aiOverview.error ?? (isManager ? (aiCatalog.error ?? aiSettings.error) : undefined)

  return {
    isLoading,
    error,
    hasSourceProvider,
    hasAiProvider,
    isComplete: hasSourceProvider && hasAiProvider,
    connectedProviders,
    aiSettings: aiSettings.data,
    aiCatalog: aiCatalog.data,
    refetch: () => {
      void connections.refetch()
      void aiOverview.refetch()
      if (isManager) {
        void aiCatalog.refetch()
        void aiSettings.refetch()
      }
    },
  }
}

export function WorkspaceSetupGate({ workspace, user, setup }: {
  workspace: Workspace
  user: User
  setup: ReturnType<typeof useWorkspaceSetup>
}) {
  const client = useQueryClient()
  const isManager = manager(workspace.role)
  const [activeStep, setActiveStep] = useState<1 | 2>(setup.hasSourceProvider ? 2 : 1)
  const [sourceProvider, setSourceProvider] = useState<Provider>('github')
  const [sourceError, setSourceError] = useState<unknown>()
  const [sourceBusy, setSourceBusy] = useState(false)

  const initialAi = setup.aiSettings?.profile
  const initialAiId = initialAi?.enabled && aiProviders.some(item => item.id === initialAi.provider)
    ? initialAi.provider
    : 'gemini'
  const [aiProvider, setAiProvider] = useState<string>(initialAiId)
  const [aiEndpoint, setAiEndpoint] = useState<string>(initialAi?.enabled ? initialAi.endpoint : '')
  const [aiKey, setAiKey] = useState('')
  const [aiProbeHealth, setAiProbeHealth] = useState<ProfileView['health'] | null>(
    setup.aiSettings?.profile.enabled ? setup.aiSettings.health : null,
  )
  const [aiProbeError, setAiProbeError] = useState<string>(
    setup.aiSettings?.profile.enabled && setup.aiSettings.health.status !== 'available' && setup.aiSettings.health.reason
      ? label(setup.aiSettings.health.reason)
      : '',
  )

  const needsEndpoint = aiProvider === 'compatible'
  const selectedAiMeta = aiProviders.find(item => item.id === aiProvider) ?? aiProviders[0]
  const aiModel = selectedAiMeta.defaultModel

  async function submitSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const inputs = new FormData(form)
    setSourceBusy(true)
    setSourceError(undefined)
    try {
      const key = inputs.get('private_key')
      const privateKey = sourceProvider === 'github' && key instanceof File ? await key.text() : ''
      const target = String(inputs.get('installation_target') ?? '').trim()
      const isNumericId = /^\d{1,20}$/.test(target)
      const body = sourceProvider === 'github' ? {
        provider: sourceProvider,
        label: sourceProviders[sourceProvider],
        app_id: String(inputs.get('app_id') ?? '').trim(),
        installation_id: isNumericId ? target : undefined,
        installation_repository: !isNumericId && target ? target : undefined,
        private_key: privateKey,
      } : {
        provider: sourceProvider,
        label: sourceProviders[sourceProvider],
        token: String(inputs.get('token') ?? '').trim(),
      }
      await request(scope(workspace.id) + '/connections', { method: 'POST', csrf: user.csrf_token, body })
      form.reset()
      await client.invalidateQueries({ queryKey: ['connections', workspace.id] })
      await client.invalidateQueries({ queryKey: ['overview', workspace.id] })
      setActiveStep(2)
    } catch (failure) {
      setSourceError(failure)
    } finally {
      setSourceBusy(false)
    }
  }

  const saveAi = useMutation({
    mutationFn: async () => {
      const root = scope(workspace.id)
      const baseProfile: Profile = setup.aiSettings?.profile ?? {
        enabled: true,
        provider: aiProvider,
        model: aiModel,
        endpoint: '',
        connection_mode: 'same_host',
        external_evidence: true,
        output_tokens: 512,
        context_chars: 6000,
        timeout_seconds: 45,
        retries: 1,
        deadline_seconds: 140,
        investigation_tokens: 24000,
        daily_tokens: 100000,
        daily_cost_micros: 0,
        input_price_micros_per_million: 0,
        output_price_micros_per_million: 0,
        tool_limit: 15,
        automatic: false,
        manual: true,
        agents: ['planner', 'code', 'build', 'test', 'security', 'release', 'deployment', 'incident-response'],
        notifications: 'activity',
        retain_days: 30,
      }
      const nextProfile: Profile = {
        ...baseProfile,
        enabled: true,
        provider: aiProvider,
        model: aiModel,
        endpoint: needsEndpoint ? aiEndpoint.trim() : '',
        connection_mode: 'same_host',
        external_evidence: true,
      }

      if (setup.aiSettings?.catalog_default) {
        const created = await request<{ id: string }>(root + '/ai/providers', {
          method: 'POST',
          csrf: user.csrf_token,
          body: {
            label: selectedAiMeta.name,
            revision: 0,
            profile: nextProfile,
            api_key: aiKey.trim() || undefined,
            clear_key: false,
          },
        })
        const health = await request<ProfileView['health']>(`${root}/ai/providers/${created.id}/probe`, {
          method: 'POST',
          csrf: user.csrf_token,
        })
        setAiProbeHealth(health)
        setAiProbeError(health.status !== 'available' && health.reason ? label(health.reason) : '')
        return health
      }

      const saved = await request<ProfileView>(root + '/ai/settings', {
        method: 'PUT',
        csrf: user.csrf_token,
        body: {
          ...nextProfile,
          revision: setup.aiSettings?.revision ?? 0,
          api_key: aiKey.trim() || undefined,
          clear_key: false,
        },
      })
      const health = await request<ProfileView['health']>(root + '/ai/settings/probe', {
        method: 'POST',
        csrf: user.csrf_token,
      })
      setAiProbeHealth(health)
      setAiProbeError(health.status !== 'available' && health.reason ? label(health.reason) : '')
      client.setQueryData(['ai', workspace.id, 'settings'], { ...saved, health })
      return health
    },
    onSuccess: async () => {
      setAiKey('')
      await client.invalidateQueries({ queryKey: ['ai', workspace.id] })
      await client.invalidateQueries({ queryKey: ['overview', workspace.id] })
    },
  })

  if (setup.isLoading) return <Skeleton />
  if (setup.error) return <Failure error={setup.error} retry={setup.refetch} />

  return <div className="setup-gate">
    <PageHeading
      title="Workspace setup"
      description="Connect GitHub or GitLab and an AI API provider to unlock the dashboard."
    />

    <div className="panel setup-stepper" role="region" aria-label="Workspace setup steps">
      <button type="button" className={activeStep === 1 ? 'setup-step setup-step-active' : 'setup-step'}
        onClick={() => setActiveStep(1)}>
        <span className={setup.hasSourceProvider ? 'delivery-icon complete' : 'delivery-icon current'}>
          {setup.hasSourceProvider ? <Check size={15} /> : <GitBranch size={15} />}
        </span>
        <div>
          <strong>1. Connect GitHub or GitLab</strong>
          <small>{setup.hasSourceProvider ? `${setup.connectedProviders[0].label} connected` : 'Source credentials'}</small>
        </div>
        <span className={setup.hasSourceProvider ? 'tag state-good' : 'tag'}>{setup.hasSourceProvider ? 'Done' : 'Required'}</span>
      </button>

      <ChevronRight size={16} className="muted setup-step-arrow" />

      <button type="button" className={activeStep === 2 ? 'setup-step setup-step-active' : 'setup-step'}
        onClick={() => setActiveStep(2)}>
        <span className={setup.hasAiProvider ? 'delivery-icon complete' : 'delivery-icon current'}>
          {setup.hasAiProvider ? <Check size={15} /> : <Bot size={15} />}
        </span>
        <div>
          <strong>2. Connect AI API Provider</strong>
          <small>{setup.hasAiProvider ? 'API key verified' : 'Provider API key'}</small>
        </div>
        <span className={setup.hasAiProvider ? 'tag state-good' : 'tag'}>{setup.hasAiProvider ? 'Done' : 'Required'}</span>
      </button>
    </div>

    {!isManager ? <section className="panel">
      <div className="panel-form">
        <div className="warning-block">
          <LockKeyhole size={17} />
          <span>Dashboard features are locked until a workspace Owner or Administrator completes setup. You can still view <Link className="section-link" to={workspaceUrl(workspace.id, '/team')}>Team</Link> or <Link className="section-link" to={workspaceUrl(workspace.id, '/account')}>My profile</Link>.</span>
        </div>
      </div>
    </section> : <>
      {activeStep === 1 && <section className="panel">
        <header className="panel-header">
          <div>
            <h2>1. Connect GitHub or GitLab</h2>
            <p>Enter only your repository provider credentials.</p>
          </div>
          {setup.hasSourceProvider && <Button type="button" size="small" onClick={() => setActiveStep(2)}>
            Next: AI Provider <ChevronRight size={15} />
          </Button>}
        </header>

        <div className="panel-form pipeline-stack">
          {setup.hasSourceProvider && <div className="ai-callout">
            <Check size={16} />
            <span>Connected: <strong>{setup.connectedProviders.map(c => c.label).join(', ')}</strong>.</span>
          </div>}

          <div className="provider-switch" aria-label="Source provider">
            {(['github', 'gitlab'] as const).map(item =>
              <Button type="button" key={item} variant="outline" aria-pressed={sourceProvider === item}
                onClick={() => { setSourceProvider(item); setSourceError(undefined) }}>
                <ProviderIcon provider={item} />{sourceProviders[item]}
              </Button>)}
          </div>

          <div className="setup-guide">
            {sourceProvider === 'github' ? <>
              <h3><KeyRound size={15} /> Quick steps to get GitHub App credentials</h3>
              <ol className="setup-steps">
                <li>
                  Create a GitHub App at{' '}
                  <a className="section-link" href="https://github.com/settings/apps/new" target="_blank" rel="noreferrer">
                    github.com/settings/apps/new <ExternalLink size={12} />
                  </a>{' '}
                  (uncheck <strong>Webhook → Active</strong> unless using a public callback).
                </li>
                <li>
                  Set <strong>Repository permissions</strong> to: <strong>Metadata</strong> (Read-only),{' '}
                  <strong>Contents</strong>, <strong>Workflows</strong>, <strong>Pull requests</strong>,{' '}
                  <strong>Actions</strong>, <strong>Environments</strong>, <strong>Secrets</strong>, and{' '}
                  <strong>Variables</strong> (all <strong>Read and write</strong>) — plus <strong>Webhooks</strong> (Read and write) if using webhooks.
                </li>
                <li>Click <strong>Create GitHub App</strong>, copy the <strong>App ID</strong>, and click <strong>Generate a private key</strong> to download the <code>.pem</code> file.</li>
                <li>Click <strong>Install App</strong> on your repositories, then copy the <strong>Installation ID</strong> from the URL (or enter <code>owner/repo</code>).</li>
              </ol>
            </> : <>
              <h3><KeyRound size={15} /> Quick steps to get a GitLab token</h3>
              <ol className="setup-steps">
                <li>
                  Create a Personal Access Token at{' '}
                  <a className="section-link" href="https://gitlab.com/-/user_settings/personal_access_tokens" target="_blank" rel="noreferrer">
                    GitLab Access Tokens <ExternalLink size={12} />
                  </a>{' '}
                  with <code>read_api</code> scope.
                </li>
                <li>Paste the token below and click <strong>Verify and connect</strong>.</li>
              </ol>
            </>}
          </div>

          <form className="stack-form" onSubmit={submitSource} key={sourceProvider}>
            {sourceProvider === 'github' ? <>
              <div className="field-grid">
                <label>App ID<input name="app_id" inputMode="numeric" pattern="[0-9]{1,20}" placeholder="e.g. 6154452" required /></label>
                <label>Installation ID or owner/repo<input name="installation_target" placeholder="e.g. 12345678 or user/repo" required maxLength={250} /></label>
              </div>
              <label>App private key (.pem)<input type="file" name="private_key" accept=".pem" required /></label>
            </> : <>
              <label>GitLab access token<input name="token" type="password" autoComplete="off" maxLength={1024} minLength={10} placeholder="glpat-..." required /></label>
            </>}
            {sourceError != null && <Failure error={sourceError} />}
            <div className="form-actions">
              <Button disabled={sourceBusy}>{sourceBusy ? 'Verifying…' : 'Verify and connect'}</Button>
            </div>
          </form>
        </div>
      </section>}

      {activeStep === 2 && <section className="panel">
        <header className="panel-header">
          <div>
            <h2>2. Connect AI API Provider</h2>
            <p>Select your AI provider and paste your API key.</p>
          </div>
          {aiProbeHealth && <AiStatus status={aiProbeHealth.status} />}
        </header>

        <div className="panel-form pipeline-stack">
          <div className="setup-guide">
            <h3><Sparkles size={15} /> Quick steps</h3>
            <ol className="setup-steps">
              <li>
                {selectedAiMeta.keyUrl ? <>
                  Get an API key from{' '}
                  <a className="section-link" href={selectedAiMeta.keyUrl} target="_blank" rel="noreferrer">
                    {selectedAiMeta.keyLabel} <ExternalLink size={12} />
                  </a>.
                </> : <>Add your HTTPS base origin to <code>AI_APPROVED_ORIGINS</code> in <code>.env</code>.</>}
              </li>
              <li>Paste your API key below and click <strong>Connect AI &amp; unlock</strong>.</li>
            </ol>
          </div>

          <form className="stack-form" onSubmit={event => { event.preventDefault(); saveAi.mutate() }}>
            <label>Provider
              <select value={aiProvider} onChange={event => {
                setAiProvider(event.target.value)
                setAiEndpoint('')
                setAiKey('')
                setAiProbeError('')
              }}>
                {aiProviders.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            </label>

            {needsEndpoint && <label>API endpoint<input required maxLength={250} value={aiEndpoint}
              placeholder="https://your-endpoint.example.com/v1"
              onChange={event => setAiEndpoint(event.target.value)} /></label>}

            <label>API key<input type="password" autoComplete="new-password" maxLength={1024}
              required={!setup.aiSettings?.has_key || setup.aiSettings.profile.provider !== aiProvider}
              value={aiKey}
              placeholder={setup.aiSettings?.has_key && setup.aiSettings.profile.provider === aiProvider
                ? 'Key stored (leave blank to keep)'
                : 'Paste your API key'}
              onChange={event => setAiKey(event.target.value)} /></label>

            {saveAi.isError && <Failure error={saveAi.error} />}
            {aiProbeError && <div className="warning-block">
              <ShieldCheck size={16} />
              <span>Verification failed: <strong>{aiProbeError}</strong>. Check your API key and try again.</span>
            </div>}

            <div className="form-actions">
              <Button type="button" variant="outline" onClick={() => setActiveStep(1)}>Back</Button>
              <Button disabled={saveAi.isPending}>
                {saveAi.isPending ? 'Verifying…' : 'Connect AI & unlock'}
              </Button>
            </div>
          </form>
        </div>
      </section>}
    </>}
  </div>
}
