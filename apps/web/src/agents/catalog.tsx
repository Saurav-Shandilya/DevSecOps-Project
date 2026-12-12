import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { manager, request, scope } from '@/api'
import { Failure, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { label, type Profile, type ProfileView } from './data'
import { AiStatus } from './panels'

const providers = {
  ollama: 'Ollama', openai: 'OpenAI', gemini: 'Google Gemini', anthropic: 'Anthropic Claude', deepseek: 'DeepSeek',
  groq: 'Groq', openrouter: 'OpenRouter', 'lm-studio': 'LM Studio', 'azure-openai': 'Azure OpenAI',
  compatible: 'Custom OpenAI-compatible API',
}
const connectionModes = {
  same_host: {
    label: 'Same Host',
    help: 'Ollama or LM Studio runs on the same machine/Compose network as the platform backend.',
    placeholder: 'Leave blank for default (http://ollama:11434)',
  },
  private_network: {
    label: 'Private Network',
    help: 'Model runs on an authorized private server registered in AI_LOCAL_MODEL_ORIGINS.',
    placeholder: 'http://10.0.1.25:11434',
  },
  remote_tunnel: {
    label: 'Remote Local Model',
    help: 'Use an authenticated VPN, SSH tunnel, or private connector from your computer to an approved origin. Never expose unauthenticated Ollama to the public internet.',
    placeholder: 'https://ollama-tunnel.internal:8443',
  },
} as const
const agents = ['planner', 'code', 'build', 'test', 'security', 'release', 'deployment', 'incident-response', 'remediation']
const limits = [
  ['temperature', 'Temperature', 0, 2, 0.1], ['output_tokens', 'Maximum output tokens', 192, 2048, 1],
  ['context_chars', 'Context characters', 2000, 16000, 1], ['timeout_seconds', 'Request timeout (seconds)', 3, 120, 1],
  ['retries', 'Retry limit', 0, 2, 1], ['investigation_tokens', 'Investigation token budget', 2048, 50000, 1],
] as const
const pricing = [
  ['daily_tokens', 'Daily token budget', 2048, 2000000, 1], ['daily_cost_micros', 'Daily cost ceiling (microdollars)', 0, 50000000, 1],
  ['input_price_micros_per_million', 'Input price per million tokens (microdollars)', 0, 100000000, 1],
  ['output_price_micros_per_million', 'Output price per million tokens (microdollars)', 0, 250000000, 1],
] as const
interface Entry extends ProfileView { id: string; label: string }
interface Override { provider_id: string; model?: string; temperature?: number; output_tokens?: number; context_chars?: number
  timeout_seconds?: number; retries?: number; investigation_tokens?: number }
interface Catalog { items: Entry[]; revision: number; routing: { default?: string; fallback?: string; overrides?: Record<string, Override>
  embedding?: { provider_id: string; model: string; dimensions: number } | null } }
interface UsageItem { provider: string; model: string; agent: string; outcome: string; requests: number; input_tokens: number | null
  output_tokens: number | null; average_duration_ms: number | null; estimated_cost_micros: number | null }

function ProviderEditor({ path, initial, entry, close }: { path: string; initial: Profile; entry?: Entry; close: () => void }) {
  const { user } = useWorkspace()
  const client = useQueryClient()
  const [name, setName] = useState(entry?.label ?? '')
  const [profile, setProfile] = useState<Profile>(entry?.profile ?? { ...initial, provider: 'ollama',
    model: 'qwen2.5:1.5b', endpoint: '', connection_mode: 'same_host', enabled: true, external_evidence: false })
  const [key, setKey] = useState('')
  const [clear, setClear] = useState(false)
  const [discovered, setDiscovered] = useState<string[]>(entry?.health.models ?? [])
  const local = profile.provider === 'ollama' || profile.provider === 'lm-studio'
  const mode = profile.connection_mode ?? 'same_host'
  const save = useMutation({ mutationFn: () => request<Entry>(entry ? `${path}/providers/${entry.id}` : `${path}/providers`, {
    method: entry ? 'PUT' : 'POST', csrf: user.csrf_token, body: { label: name, revision: entry?.revision ?? 0,
      profile, api_key: key || undefined, clear_key: clear },
  }), onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }); close() } })
  const discover = useMutation({
    mutationFn: () => request<{ status: string; models: string[]; reason: string | null }>(`${path}/providers/${entry?.id}/discover`, {
      method: 'POST', csrf: user.csrf_token,
    }),
    onSuccess: data => { if (data.models.length) setDiscovered(data.models) },
  })
  return <form className="panel panel-form ai-settings-body" onSubmit={event => { event.preventDefault(); save.mutate() }}>
    <h3>{entry ? `Edit ${entry.label}` : 'Add AI provider'}</h3>
    <div className="ai-form-grid">
      <label>Name<input required maxLength={80} value={name} onChange={event => setName(event.target.value)} /></label>
      <label>Provider<select value={profile.provider} onChange={event => {
        setProfile({ ...profile, provider: event.target.value, endpoint: '', model: '', external_evidence: false, connection_mode: 'same_host' }); setKey('')
      }}>{Object.entries(providers).map(([id, name]) => <option value={id} key={id}>{name}</option>)}</select></label>
      {local && <label>Local AI connection mode<select value={mode} onChange={event =>
        setProfile({ ...profile, connection_mode: event.target.value as Profile['connection_mode'], endpoint: event.target.value === 'same_host' ? '' : profile.endpoint })}>
        {Object.entries(connectionModes).map(([id, info]) => <option key={id} value={id}>{info.label}</option>)}
      </select></label>}
      <label>Model<input required maxLength={120} value={profile.model} list="catalog-models"
        onChange={event => setProfile({ ...profile, model: event.target.value })} /></label>
      <datalist id="catalog-models">{discovered.map(model => <option value={model} key={model} />)}</datalist>
      <label>API endpoint<input placeholder={local ? connectionModes[mode].placeholder : 'Provider default or approved URL'} value={profile.endpoint} maxLength={250}
        onChange={event => setProfile({ ...profile, endpoint: event.target.value })} /></label>
      <label>API credential<input type="password" autoComplete="new-password" value={key} maxLength={1024}
        placeholder={entry?.has_key ? '•••••••• Stored in vault' : 'Enter a credential if required'}
        onChange={event => setKey(event.target.value)} /></label>
    </div>
    {local && <p className="muted">{connectionModes[mode].help}</p>}
    <div className="ai-check-grid">
      <label className="ai-check"><input type="checkbox" checked={profile.enabled}
        onChange={event => setProfile({ ...profile, enabled: event.target.checked })} /> Enabled</label>
      <label className="ai-check"><input type="checkbox" checked={profile.automatic}
        onChange={event => setProfile({ ...profile, automatic: event.target.checked })} /> Automatic investigation routing</label>
      {!local && <label className="ai-check"><input type="checkbox" checked={profile.external_evidence}
        onChange={event => setProfile({ ...profile, external_evidence: event.target.checked })} /> Allow use for projects with hosted AI sharing enabled</label>}
      {entry?.has_key && <label className="ai-check"><input type="checkbox" checked={clear}
        onChange={event => setClear(event.target.checked)} /> Remove stored credential</label>}
    </div>
    <details><summary>Request limits, budgets and pricing</summary><div className="ai-form-grid">{[...limits, ...pricing].map(([id, name, min, max, step]) =>
      <label key={id}>{name}<input type="number" min={min} max={max} step={step} required value={profile[id] ?? 0}
        onChange={event => setProfile({ ...profile, [id]: Number(event.target.value) })} /></label>)}</div></details>
    {(save.error || discover.error) && <Failure error={save.error ?? discover.error} />}
    {discover.data?.reason && <p className="muted">{label(discover.data.reason)}</p>}
    <div className="ai-button-group"><Button disabled={save.isPending}>Save provider</Button>
      {entry && <Button type="button" variant="outline" disabled={discover.isPending} onClick={() => discover.mutate()}>
        {discover.isPending ? 'Discovering…' : 'Discover models'}</Button>}
      <Button type="button" variant="outline" onClick={close}>Cancel</Button></div>
  </form>
}

function RoutingForm({ path, data }: { path: string; data: Catalog }) {
  const { user } = useWorkspace()
  const client = useQueryClient()
  const [primary, setPrimary] = useState(data.routing.default ?? '')
  const [fallback, setFallback] = useState(data.routing.fallback ?? '')
  const [overrides, setOverrides] = useState(data.routing.overrides ?? {})
  const [embedding, setEmbedding] = useState(data.routing.embedding?.provider_id ?? '')
  const [embeddingModel, setEmbeddingModel] = useState(data.routing.embedding?.model ?? '')
  const choices = data.items.filter(item => item.profile.enabled && item.health.capabilities?.includes('structured-json'))
  const save = useMutation({ mutationFn: () => request(`${path}/routing`, { method: 'PUT', csrf: user.csrf_token,
    body: { revision: data.revision, default: primary || null, fallback: fallback || null, overrides } }),
  onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) } })
  const saveEmbedding = useMutation({ mutationFn: () => request(`${path}/embedding`, { method: 'PUT', csrf: user.csrf_token,
    body: { revision: data.revision, provider_id: embedding || null, model: embedding ? embeddingModel : '' } }),
  onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) } })
  function options() { return choices.map(item => <option key={item.id} value={item.id}>{item.label} · {item.profile.model}</option>) }
  return <div className="ai-settings-body">
    <section className="panel"><header className="panel-header"><div><h2>Agent routing</h2>
      <p>Connectivity checks confirm structured responses before providers can be assigned.</p></div></header>
      <form className="panel-form ai-settings-body" onSubmit={event => { event.preventDefault(); save.mutate() }}>
        <div className="ai-form-grid"><label>Workspace default<select value={primary} onChange={event => setPrimary(event.target.value)}>
          <option value="">Existing workspace profile</option>{options()}</select></label>
          <label>Fallback provider<select value={fallback} onChange={event => setFallback(event.target.value)}>
            <option value="">Fallback disabled</option>{options()}</select></label></div>
        <details><summary>Agent model overrides</summary><div className="ai-settings-body">{agents.map(agent => {
          const item = overrides[agent]
          const selectedProvider = choices.find(choice => choice.id === item?.provider_id)
          return <fieldset key={agent} className="ai-form-grid"><legend>{label(agent)} Agent</legend>
            <label>Provider and tested model<select value={item?.provider_id ?? ''} onChange={event => {
              if (event.target.value) setOverrides({ ...overrides, [agent]: { provider_id: event.target.value } })
              else setOverrides(Object.fromEntries(Object.entries(overrides).filter(([key]) => key !== agent)))
            }}><option value="">Workspace default</option>{options()}</select></label>
            {item && <label>Model override<input value={item.model ?? ''} maxLength={120} list={`models-${agent}`}
              placeholder={selectedProvider?.profile.model ?? 'Provider default'}
              onChange={event => setOverrides({ ...overrides,
                [agent]: { ...item, model: event.target.value || undefined },
              })} /></label>}
            {selectedProvider?.health.models?.length ? <datalist id={`models-${agent}`}>
              {selectedProvider.health.models.map(m => <option key={m} value={m} />)}</datalist> : null}
            {item && limits.map(([key, title, min, max, step]) => <label key={key}>{title}<input type="number" min={min}
              max={max} step={step} placeholder="Provider default" value={item[key] ?? ''} onChange={event => setOverrides({ ...overrides,
                [agent]: { ...item, [key]: event.target.value ? Number(event.target.value) : undefined },
              })} /></label>)}
          </fieldset>
        })}</div></details>
        {save.error && <Failure error={save.error} />}<div><Button disabled={save.isPending}>Save agent routing</Button></div>
      </form>
    </section>
    <section className="panel"><header className="panel-header"><div><h2>Embeddings</h2>
      <p>Switching models reindexes eligible memory using the new vector dimensions.</p></div></header>
      <form className="panel-form ai-settings-body" onSubmit={event => { event.preventDefault(); saveEmbedding.mutate() }}>
        <div className="ai-form-grid"><label>Embedding provider<select value={embedding} onChange={event => setEmbedding(event.target.value)}>
          <option value="">Built-in Ollama · all-minilm</option>{data.items.filter(item => item.profile.enabled &&
            ['ollama', 'openai', 'compatible', 'azure-openai', 'lm-studio'].includes(item.profile.provider))
            .map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>
          {embedding && <label>Embedding model<input required value={embeddingModel} maxLength={120}
            onChange={event => setEmbeddingModel(event.target.value)} /></label>}</div>
        {data.routing.embedding && <small>{data.routing.embedding.model} · {data.routing.embedding.dimensions} dimensions</small>}
        {saveEmbedding.error && <Failure error={saveEmbedding.error} />}<div><Button disabled={saveEmbedding.isPending}>Test and save embeddings</Button></div>
      </form>
    </section>
  </div>
}

function Usage({ path }: { path: string }) {
  const query = useQuery({ queryKey: ['ai', path, 'usage'], queryFn: () => request<{ days: number; items: UsageItem[] }>(`${path}/usage`) })
  return <section className="panel"><header className="panel-header"><div><h2>AI usage</h2><p>Last 30 days. Configured rate estimates are separate from provider billing.</p></div></header>
    {query.isPending ? <Skeleton /> : query.error ? <Failure error={query.error} /> : <div className="panel-form">
      {!query.data.items.length ? <p className="muted">No recorded model requests in this period.</p> : <div className="table-scroll"><table>
        <thead><tr>{['Provider and model', 'Agent', 'Outcome', 'Requests', 'Tokens in / out', 'Average duration', 'Estimated cost']
          .map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{query.data.items.map(row => <tr key={[row.provider, row.model, row.agent, row.outcome].join('/')}>
          <td>{label(row.provider)} · {row.model}</td><td>{label(row.agent)}</td><td>{label(row.outcome)}</td><td>{row.requests}</td>
          <td>{row.input_tokens ?? '—'} / {row.output_tokens ?? '—'}</td><td>{Math.round(row.average_duration_ms ?? 0)} ms</td>
          <td>{row.estimated_cost_micros == null ? '—' : `$${(row.estimated_cost_micros / 1e6).toFixed(4)}`}</td>
        </tr>)}</tbody></table></div>}
    </div>}
  </section>
}

export function ProviderCatalog({ initial }: { initial: Profile }) {
  const { workspace, user } = useWorkspace()
  const path = scope(workspace.id) + '/ai'
  const client = useQueryClient()
  const [editing, setEditing] = useState<Entry | 'new'>()
  const query = useQuery({ queryKey: ['ai', path, 'providers'], queryFn: () => request<Catalog>(`${path}/providers`) })
  const action = useMutation({ mutationFn: ({ item, remove }: { item: Entry; remove?: boolean }) =>
    request(`${path}/providers/${item.id}${remove ? '' : '/probe'}`, { method: remove ? 'DELETE' : 'POST', csrf: user.csrf_token }),
  onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) } })
  if (query.isPending) return <Skeleton />
  if (query.error) return <Failure error={query.error} />
  return <div className="ai-settings-body">
    <section className="panel"><header className="panel-header"><div><h2>Connected providers</h2>
      <p>Credentials are stored in the workspace vault.</p></div><Button size="small" onClick={() => setEditing('new')}>Add provider</Button></header>
      <div className="panel-form ai-settings-body">{!query.data.items.length && <p className="muted">No additional providers configured.</p>}
        {query.data.items.map(item => <div key={item.id} className="pipeline-toolbar"><div><strong>{item.label}</strong>
          <p className="muted">{label(item.profile.provider)} · {item.profile.model} · {item.has_key ? 'Credential stored' : 'No credential'}
            {item.profile.connection_mode ? ` · ${connectionModes[item.profile.connection_mode].label}` : ''}</p>
          {item.health.capabilities?.length ? <small>Capabilities: {item.health.capabilities.join(', ')}</small> : item.health.reason && <small>{label(item.health.reason)}</small>}
          {item.health.verification && <small> · {item.health.verification.model_execution_verified ? 'Model execution verified'
            : item.health.verification.connection_verified ? 'Connection verified' : 'Adapter configured'}</small>}</div>
          <div className="ai-button-group">
            <AiStatus status={item.health.status === 'available' ? 'AI provider connected' : item.health.status === 'unavailable' ? 'AI provider unavailable' : item.health.status} />
            <Button size="small" variant="outline" onClick={() => setEditing(item)}>Edit</Button>
            <Button size="small" variant="outline" disabled={!item.profile.enabled || action.isPending}
              onClick={() => action.mutate({ item })}>Test connectivity</Button>
            <Button size="small" variant="outline" disabled={action.isPending} onClick={() => {
              if (window.confirm(`Remove ${item.label} and its stored credential?`)) action.mutate({ item, remove: true })
            }}>Remove</Button></div></div>)}
        {action.error && <Failure error={action.error} />}
      </div></section>
    {editing && <ProviderEditor key={editing === 'new' ? 'new' : editing.id} path={path} initial={initial}
      entry={editing === 'new' ? undefined : editing} close={() => setEditing(undefined)} />}
    <RoutingForm key={query.data.revision} path={path} data={query.data} />
    <Usage path={path} />
  </div>
}

export function ProjectAiSharing({ base, archived }: { base: string; archived: boolean }) {
  const { workspace, user } = useWorkspace()
  const path = base + '/ai/sharing'
  const query = useQuery({ queryKey: ['ai', path], queryFn: () => request<{ allow_external: boolean }>(path) })
  const save = useMutation({ mutationFn: (allow: boolean) => request(path, { method: 'PUT', csrf: user.csrf_token,
    body: { allow_external: allow } }), onSuccess: () => { void query.refetch() } })
  return <section className="panel"><header className="panel-header"><div><h2>Hosted AI data sharing</h2>
    <p>Applies to this project’s bounded evidence, hosted fallback requests and hosted embeddings.</p></div></header>
    <div className="panel-form">{query.error ? <Failure error={query.error} /> : query.data && <label className="ai-check">
      <input type="checkbox" disabled={archived || !manager(workspace.role) || save.isPending} checked={query.data.allow_external}
        onChange={event => save.mutate(event.target.checked)} /> Authorize configured hosted providers for this project</label>}
      {save.error && <Failure error={save.error} />}</div></section>
}
