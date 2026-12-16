import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Cpu, Radio, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { dateLabel, manager, request, scope } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { label, type Profile, type ProfileView } from './data'
import { AiStatus } from './panels'
import { ProviderCatalog } from './catalog'

const numberFields = [
  ['output_tokens', 'Maximum output tokens', 192, 2048], ['context_chars', 'Context character limit', 2000, 16000],
  ['timeout_seconds', 'Request timeout (seconds)', 3, 120], ['retries', 'Correction and rate-limit retries', 0, 2],
  ['deadline_seconds', 'Investigation deadline (seconds)', 15, 300], ['investigation_tokens', 'Investigation token budget', 2048, 50000],
  ['tool_limit', 'Investigation tool limit', 2, 24], ['daily_tokens', 'Daily token limit', 2048, 2000000],
  ['daily_cost_micros', 'Daily cost ceiling (microdollars)', 0, 50000000],
  ['input_price_micros_per_million', 'Input price per million tokens (microdollars)', 0, 100000000],
  ['output_price_micros_per_million', 'Output price per million tokens (microdollars)', 0, 250000000],
  ['retain_days', 'Memory retention (days)', 1, 90],
] as const

function ProviderForm({ current }: { current: ProfileView }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const path = scope(workspace.id) + '/ai/settings'
  const [profile, change] = useState(current.profile)
  const [key, setKey] = useState('')
  const [clear, clearKey] = useState(false)
  const [saved, setSaved] = useState(false)
  const save = useMutation({
    mutationFn: () => request<ProfileView>(path, { method: 'PUT', csrf: user.csrf_token,
      body: { ...profile, revision: current.revision, api_key: key || undefined, clear_key: clear } }),
    onSuccess: value => {
      setKey('')
      setSaved(true)
      client.setQueryData(['ai', workspace.id, 'settings'], value)
    },
  })
  const probe = useMutation({
    mutationFn: () => request<ProfileView['health']>(path + '/probe', { method: 'POST', csrf: user.csrf_token }),
    onSuccess: health => client.setQueryData(['ai', workspace.id, 'settings'], { ...current, health }),
  })
  function set<K extends keyof Profile>(name: K, value: Profile[K]) {
    setSaved(false)
    change(previous => ({ ...previous, [name]: value }))
  }
  return <form className="panel ai-settings" onSubmit={event => { event.preventDefault(); save.mutate() }}>
    <header className="panel-header"><div><h2>Model provider</h2><p>Choose the provider used by investigations in this workspace.</p></div>
      <AiStatus status={current.health.status} /></header>
    <div className="panel-form ai-settings-body">
      <label className="ai-check"><input type="checkbox" checked={profile.enabled} onChange={e => set('enabled', e.target.checked)} />
        Enable investigations</label>
      <div className="ai-form-grid">
        <label>Provider<select value={profile.provider} onChange={e => {
          set('provider', e.target.value); set('endpoint', ''); setKey('')
        }}>
          <option value="gemini">Google Gemini</option><option value="openai">OpenAI</option>
          <option value="anthropic">Anthropic Claude</option><option value="openrouter">OpenRouter</option>
          <option value="groq">Groq</option><option value="deepseek">DeepSeek</option>
          <option value="compatible">OpenAI-compatible endpoint</option>
        </select></label>
        <label>Model<input required value={profile.model} onChange={e => set('model', e.target.value)} list="discovered-models" />
          <datalist id="discovered-models">{current.health.models?.map(model => <option key={model} value={model} />)}</datalist></label>
        <label>API endpoint<input value={profile.endpoint} onChange={e => set('endpoint', e.target.value)}
          placeholder="Use provider default" maxLength={250} /></label>
        <label>API key<input type="password" autoComplete="new-password" maxLength={1024}
          value={key} placeholder={current.has_key ? 'Key configured in vault' : 'Enter a provider key'} onChange={e => setKey(e.target.value)} />
        </label>
      </div>
      <div className="ai-check-grid">
        <label className="ai-check"><input type="checkbox" checked={profile.external_evidence}
          onChange={e => set('external_evidence', e.target.checked)} /> Allow sanitized evidence to reach this provider</label>
        {current.has_key && <label className="ai-check"><input type="checkbox" checked={clear}
          onChange={e => clearKey(e.target.checked)} /> Remove stored key</label>}
      </div>
      <div className="ai-callout"><Radio size={16} /><span>
        {current.health.reason ? label(current.health.reason) : current.health.checked_at
          ? `Tested ${dateLabel(current.health.checked_at)}` : 'Save the model profile to test connectivity.'}
      </span></div>
      <details><summary><strong>Execution and usage limits</strong></summary><div className="ai-form-grid">
        {numberFields.map(([id, name, min, max]) => <label key={id}>{name}
          <input type="number" required min={min} max={max} value={profile[id]}
            onChange={e => set(id, Number(e.target.value))} /></label>)}
      </div></details>
      <details><summary><strong>Routing and notifications</strong></summary><div className="ai-check-grid">
        <label className="ai-check"><input type="checkbox" checked={profile.manual}
          onChange={e => set('manual', e.target.checked)} /> Manual investigations</label>
        <label className="ai-check"><input type="checkbox" checked={profile.automatic}
          onChange={e => set('automatic', e.target.checked)} /> Automatic analysis from pipeline events</label>
        <label>Notifications<select value={profile.notifications} onChange={e => set('notifications', e.target.value)}>
          <option value="activity">Workspace activity</option><option value="off">Off</option></select></label>
      </div><fieldset className="ai-agent-checks"><legend>Enabled agents</legend>
        {['planner', 'code', 'build', 'test', 'security', 'release', 'deployment', 'incident-response'].map(agent =>
          <label className="ai-check" key={agent}><input type="checkbox" checked={profile.agents.includes(agent)}
            onChange={e => set('agents', e.target.checked ? [...profile.agents, agent] : profile.agents.filter(item => item !== agent))} />
            {label(agent)}</label>)}</fieldset></details>
      {(save.error || probe.error) && <Failure error={save.error ?? probe.error} />}
      <div className="ai-button-group">
        <Button disabled={save.isPending}><ShieldCheck size={15} /> Save provider</Button>
        <Button type="button" variant="outline" disabled={!current.profile.enabled || probe.isPending}
          onClick={() => probe.mutate()}>Test connectivity</Button>
        {saved && <span role="status" className="muted">Provider settings saved.</span>}
      </div>
    </div>
  </form>
}

export function AiSettingsPage() {
  const { workspace } = useWorkspace()
  const allowed = manager(workspace.role)
  const query = useQuery({ queryKey: ['ai', workspace.id, 'settings'], enabled: allowed,
    queryFn: () => request<ProfileView>(scope(workspace.id) + '/ai/settings') })
  return <><PageHeading title="AI Providers" description="Manage model access, investigation limits, and workspace routing." />
    {!allowed ? <Empty icon={Cpu} title="Workspace manager access required" detail="Ask an owner or administrator to configure a model." />
      : query.isPending ? <Skeleton /> : query.error ? <Failure error={query.error} />
      : <div className="ai-settings-body"><ProviderCatalog initial={query.data.profile} />
        {!query.data.catalog_default && <details className="panel panel-form"><summary>Existing workspace model</summary>
          <ProviderForm key={query.data.revision} current={query.data} /></details>}</div>}</>
}
