import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, CircleAlert, Download, GitBranch, Plus, Workflow } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, builder, manager, request, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { environmentNames, projectPath, type Build, type Draft, type Environment, type Items, type Service, type Variables } from '@/repositories/types'
import { PipelineFlow } from './flow'
import { GitHubWorkflowReview, useGitHubWorkflows } from './github'
import type { Graph, Policy, Provider, Run, Stage, Version } from './types'
import './styles.css'

const YamlEditor = lazy(() => import('./editor').then(module => ({ default: module.YamlEditor })))
const VersionDiff = lazy(() => import('./editor').then(module => ({ default: module.VersionDiff })))
const human = { memory_mb: 'Memory (MiB)', storage_mb: 'Workspace (MiB)', cpus: 'CPU cores', processes: 'Process limit' }

function StageSettings({ stage, graph, editable, update }: {
  stage: Stage; graph: Graph; editable: boolean; update: (value: Graph) => void
}) {
  function patch(values: Partial<Stage>) {
    update({ stages: graph.stages.map(item => item.id === stage.id ? { ...item, ...values } : item) })
  }
  return <section className="panel pipeline-node-detail" aria-label="Stage configuration">
    <div className="pipeline-details-title"><h3>{stage.name}</h3><p className="muted">{stage.service} · {stage.optional ? 'Optional' : 'Mandatory'}</p></div>
    {stage.selection_reason && <p className="muted">{stage.selection_reason}</p>}
    {stage.reason ? <p className="pipeline-pending">{stage.reason}</p> : <form onSubmit={event => event.preventDefault()}>
      {stage.runtime_image && <small>Runtime image <code>{stage.runtime_image}</code></small>}
      {stage.commands.length > 0 && <pre className="monospace-input">{stage.commands.join('\n')}</pre>}
      <fieldset disabled={!editable || stage.adapter === 'unavailable'} className="pipeline-stack">
        <label>Stage name<input value={stage.name} onChange={event => patch({ name: event.target.value })} maxLength={90} /></label>
        <div className="form-grid">
          <label>Timeout (seconds)<input type="number" min={5} max={3600} value={stage.timeout_seconds}
            onChange={event => patch({ timeout_seconds: Number(event.target.value) })} /></label>
          <label>Retries<input type="number" min={0} max={3} value={stage.retries}
            onChange={event => patch({ retries: Number(event.target.value) })} /></label>
        </div>
        <label>Execution condition<select value={stage.condition} onChange={event => patch({ condition: event.target.value as Stage['condition'] })}>
          <option value="on_success">Dependencies succeeded</option><option value="always">Dependencies completed</option>
        </select></label>
        <label>Dependencies<select multiple value={stage.dependencies} onChange={event => patch({
          dependencies: Array.from(event.target.selectedOptions, option => option.value),
        })}>{graph.stages.filter(item => item.id !== stage.id).map(item => <option key={item.id} value={item.id}>
          {item.name} · {item.service}</option>)}</select></label>
        {(stage.adapter === 'build' || stage.adapter === 'test') && <label>Variable names
          <input placeholder="NAME, ANOTHER_NAME" defaultValue={stage.variables.join(', ')}
            key={stage.id + stage.variables.join(':')} onBlur={event => patch({
              variables: event.target.value.split(/[\s,]+/).filter(Boolean),
            })} /><small>Build jobs use build scope. Tests use runtime scope.</small></label>}
        <label className="checkbox-field"><input type="checkbox" checked={stage.approval}
          onChange={event => patch({ approval: event.target.checked })} /> Require approval</label>
        <div className="form-grid">{(Object.keys(human) as (keyof typeof human)[]).map(key =>
          <label key={key}>{human[key]}<input type="number" min={1} step={key === 'cpus' ? .25 : 1}
            value={stage.resources[key]} onChange={event => patch({
              resources: { ...stage.resources, [key]: Number(event.target.value) },
            })} /></label>)}</div>
        {stage.optional && <Button type="button" variant="outline" onClick={() => update({
          stages: graph.stages.filter(item => item.id !== stage.id).map(item => ({
            ...item, dependencies: item.dependencies.filter(key => key !== stage.id),
          })),
        })}>Remove optional stage</Button>}
      </fieldset>
    </form>}
  </section>
}

function ServiceEditor({ service, approved, change }: { service: Service; approved?: Build; change: (value?: Build) => void }) {
  const initial = { project_name: service.name, framework: service.framework, root: service.root,
    runtime_version: service.runtime, ...service.commands, output_directory: service.output_directory,
    port: service.port, dockerfile: service.dockerfile, timeout_seconds: 600 }
  return <div className="pipeline-node-detail">
    <label className="checkbox-field"><input type="checkbox" checked={Boolean(approved)}
      onChange={event => change(event.target.checked ? initial : undefined)} /><strong>{service.name}</strong>
      <code>{service.root}</code><span className="muted">{service.framework}</span></label>
    {approved && <div className="form-grid">
      <label>Runtime version<input value={approved.runtime_version} maxLength={250}
        onChange={event => change({ ...approved, runtime_version: event.target.value })} /></label>
      {(['install', 'build', 'test', 'output_directory'] as const).map(field =>
        <label key={field}>{field.replace('_', ' ')}<input value={approved[field]}
          onChange={event => change({ ...approved, [field]: event.target.value })} /></label>)}
    </div>}
  </div>
}

function GraphWorkspace({ draft, initialServices, start, preview, refresh }: {
  draft: Draft; initialServices: Build[]; start: Graph; preview: { services: Service[]; primary_root: string }
  refresh: (value: Build[]) => void
}) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const editable = builder(workspace.role) && !draft.archived_at
  const [graph, setGraph] = useState(start)
  const [services, setServices] = useState(initialServices)
  const [selected, setSelected] = useState(graph.stages[0]?.id)
  const [provider, setProvider] = useState<Provider>('github')
  const [yaml, setYaml] = useState<{ path: string; text: string }>()
  const [copy, updateCopy] = useState('')
  const [message, setMessage] = useState('')
  const [compare, setCompare] = useState<Version>()
  const [optionalSequence, setOptionalSequence] = useState(1)
  const versions = useQuery({ queryKey: ['pipeline-versions', base], queryFn: () => request<Items<Version>>(base + '/pipeline/versions') })
  const save = useMutation({
    mutationFn: () => request<Version>(base + '/pipeline/versions', { method: 'POST', csrf: user.csrf_token,
      body: { revision: draft.revision, graph, services } }),
    onSuccess: value => {
      setMessage(`Pipeline version ${value.number} saved.`)
      void client.invalidateQueries({ queryKey: ['pipeline-versions', base] })
    },
  })
  const render = useMutation({
    mutationFn: (validation: boolean) => request<{ path: string; text: string }>(base + '/pipeline/export', {
      method: 'POST', csrf: user.csrf_token, body: { graph, provider, services, ...(validation ? { text: yaml?.text } : {}) },
    }),
    onSuccess: (response, validated) => {
      if (!validated) setYaml(response)
      updateCopy(validated ? 'YAML validated against the pipeline.' : '')
    },
  })
  const active = graph.stages.find(stage => stage.id === selected) ?? graph.stages[0]
  const other = preview.services.filter(item => item.root !== preview.primary_root)
  function add() {
    const id = `package-${crypto.randomUUID().slice(0, 6)}-${optionalSequence}`
    const release = graph.stages.find(stage => stage.id === 'release')
    if (!release) return
    setOptionalSequence(optionalSequence + 1)
    setGraph({ stages: [...graph.stages, { ...release, id, name: 'Additional artifact gate', optional: true,
      dependencies: ['release'], condition: 'on_success', position: null }] })
    setSelected(id)
  }
  return <div className="pipeline-stack">
    {other.length > 0 && <details className="panel pipeline-fixtures"><summary>Additional detected services</summary>
      {other.map(service => <ServiceEditor key={service.root} service={service}
        approved={services.find(item => item.root === service.root)}
        change={value => setServices([...services.filter(item => item.root !== service.root), ...(value ? [value] : [])])} />)}
      <Button variant="outline" onClick={() => refresh(services)}>Apply service configuration</Button>
    </details>}
    <div className="pipeline-grid pipeline-builder-layout">
      <section className="panel">
        <header className="panel-header"><div><h2>Pipeline configuration</h2>
          <p>Build and test can run in parallel after initialization.</p></div>{editable && <Button variant="outline" size="small" onClick={add}><Plus size={14} /> Add stage</Button>}</header>
        <PipelineFlow graph={graph} editable={editable} select={setSelected} opened={active.id}
          change={value => { setGraph(value); setMessage('') }} />
        <div className="pipeline-toolbar">
          <div className="pipeline-filters">{graph.stages.map(stage => <button type="button" className="tag" key={stage.id}
            aria-pressed={active.id === stage.id} onClick={() => setSelected(stage.id)}>{stage.name}{stage.service !== 'Workspace' ? ` · ${stage.service}` : ''}</button>)}</div>
          {editable && <Button size="small" onClick={() => save.mutate()} disabled={save.isPending}>
            <Check size={15} />{save.isPending ? 'Validating…' : 'Validate and save'}</Button>}
        </div>
        {message && <p className="pipeline-tab-content" role="status">{message}</p>}
        {save.error && <Failure error={save.error} />}
      </section>
      <StageSettings key={active.id} graph={graph} stage={active} editable={editable}
        update={value => { setGraph(value); setMessage('') }} />
    </div>
    {draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected' &&
      <GitHubWorkflowReview base={base} versionId={versions.data?.items[0]?.id} />}
    <section className="panel">
      <header className="panel-header"><div><h2>Workflow YAML</h2><p>Export the executable jobs for an isolated provider runner.</p></div></header>
      <div className="pipeline-toolbar"><div className="pipeline-filters">
        <select aria-label="Workflow provider" value={provider} onChange={event => {
          setProvider(event.target.value as Provider); setYaml(undefined); render.reset()
        }}><option value="github">GitHub Actions</option><option value="gitlab">GitLab CI</option></select>
        <Button size="small" variant="outline" onClick={() => render.mutate(false)} disabled={render.isPending}>Generate YAML</Button>
      </div>{yaml && <code>{yaml.path}</code>}</div>
      {render.error && <Failure error={render.error} />}
      {yaml && <>
        <Suspense fallback={<Skeleton />}><YamlEditor value={yaml.text}
          onChange={text => { setYaml({ ...yaml, text }); updateCopy('') }} dark={user.theme === 'dark'} /></Suspense>
        <div className="pipeline-toolbar"><div className="pipeline-filters">
          <Button size="small" variant="outline" onClick={() => render.mutate(true)} disabled={render.isPending}>Validate YAML</Button>
          <Button size="small" variant="outline" onClick={() => { void navigator.clipboard.writeText(yaml.text)
            .then(() => updateCopy('Copied to clipboard.'), () => updateCopy('Clipboard access unavailable.')) }}>Copy</Button>
          <Button size="small" variant="outline" onClick={() => {
            const url = URL.createObjectURL(new Blob([yaml.text], { type: 'text/yaml' }))
            const link = Object.assign(document.createElement('a'), { href: url, download: yaml.path.split('/').at(-1) ?? 'pipeline.yml' })
            link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
          }}><Download size={15} /> Download</Button>
        </div><small role="status">{copy}</small></div>
      </>}
    </section>
    <section className="panel"><header className="panel-header"><div><h2>Pipeline versions</h2><p>Compare saved graphs and restore a version as a new draft.</p></div></header>
      <div className="pipeline-tab-content pipeline-stack">
        {versions.isPending && <Skeleton />}
        {versions.error && <Failure error={versions.error} />}
        {versions.data?.items.length === 0 && <p className="muted">Save a valid graph to create the first version.</p>}
        {versions.data?.items.map(item => <div key={item.id} className="pipeline-toolbar">
          <div><strong>Version {item.number}</strong> <code>{item.digest.slice(0, 12)}</code></div><div className="pipeline-filters">
            <Button size="small" variant="outline" onClick={() => setCompare(compare?.id === item.id ? undefined : item)}>
              {compare?.id === item.id ? 'Close comparison' : 'Compare'}</Button>
            {editable && <Button size="small" variant="outline" onClick={() => {
              setGraph(item.graph); setServices(item.service_configurations.slice(1))
              setMessage(`Version ${item.number} loaded. Validate and save to apply it.`)
            }}>Restore to editor</Button>}</div></div>)}
        {compare && <Suspense fallback={<Skeleton />}><VersionDiff original={JSON.stringify(compare.graph, null, 2)}
          modified={JSON.stringify(graph, null, 2)} dark={user.theme === 'dark'} /></Suspense>}
      </div>
    </section>
  </div>
}

export function PipelineBuilder({ draft }: { draft: Draft }) {
  const { workspace, user } = useWorkspace()
  const base = projectPath(workspace.id, draft.project_id)
  const versions = useQuery({ queryKey: ['pipeline-versions', base], queryFn: () => request<Items<Version>>(base + '/pipeline/versions') })
  const first = versions.data?.items[0]
  const [override, setOverride] = useState<Build[] | null>(null)
  const extra = override ?? first?.service_configurations.slice(1) ?? []
  const preview = useQuery({
    queryKey: ['pipeline-preview', base, draft.revision, extra], enabled: !!draft.build && !versions.isPending,
    queryFn: () => request<{ graph: Graph; services: Service[]; primary_root: string }>(base + '/pipeline/preview', {
      method: 'POST', csrf: user.csrf_token, body: { services: extra },
    }),
  })
  if (!draft.build) return <Empty icon={Workflow} title="Approve build configuration first"
    detail="Pipeline generation uses the commands and application root you select during onboarding." />
  if (preview.isPending) return <Skeleton />
  if (preview.error instanceof ApiError && preview.error.code === 'runtime_version_unavailable') {
    const editable = builder(workspace.role) && !draft.archived_at
    const field = preview.error.issues.find(issue => issue.code === 'runtime_version_unavailable')?.field
    const index = field?.match(/^services\.(\d+)\.runtime_version$/)?.[1]
    const service = index === undefined ? undefined : extra[Number(index)]
    if (service) return <div className="pipeline-stack">
      <Failure error={preview.error} />
      <section className="panel">
        <header className="panel-header"><div><h2>{service.project_name} runtime</h2><code>{service.root}</code></div></header>
        {editable && <form className="pipeline-tab-content stack-form" key={service.root} onSubmit={event => {
          event.preventDefault()
          const runtimeVersion = new FormData(event.currentTarget).get('runtime_version')
          if (typeof runtimeVersion === 'string') {
            setOverride(extra.map(item => item.root === service.root ? { ...item, runtime_version: runtimeVersion } : item))
          }
        }}>
          <label>Runtime version<input name="runtime_version" defaultValue={service.runtime_version} maxLength={250} /></label>
          <div className="form-actions"><Button>Apply service configuration</Button></div>
        </form>}
      </section>
    </div>
    return <Failure error={preview.error} action={editable &&
      <Button asChild variant="outline" size="small"><Link to={workspaceUrl(workspace.id, `/projects/${draft.project_id}/onboarding?step=3`)}>
        Edit build settings</Link></Button>} />
  }
  if (preview.error) return <Failure error={preview.error} retry={() => void preview.refetch()} />
  const matches = first && preview.data.graph.stages.every(stage => first.graph.stages.some(item =>
    item.id === stage.id && item.root === stage.root && item.adapter === stage.adapter &&
    item.runtime_image === stage.runtime_image && item.commands.join('\0') === stage.commands.join('\0')))
  return <GraphWorkspace key={JSON.stringify(override)} draft={draft} initialServices={extra}
    start={override ? preview.data.graph : matches ? first.graph : preview.data.graph} preview={preview.data}
    refresh={value => setOverride([...value])} />
}

const policyChecks = [
  ['require_tests', 'Require tests for every service'],
  ['require_approval', 'Require administrator approval before execution'],
  ['stop_on_failure', 'Stop scheduling dependent work after a failure'],
  ['require_source_security', 'Require completed source security scans'],
  ['require_container_security', 'Require an image vulnerability report'],
] as const

export function PipelinePolicy({ draft }: { draft: Draft }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const key = ['pipeline-policy', base]
  const query = useQuery({ queryKey: key, queryFn: () => request<{ number: number; policy: Policy }>(base + '/pipeline/policy') })
  const [values, setValues] = useState<Policy>()
  const rules = values ?? query.data?.policy
  const save = useMutation({
    mutationFn: (policy: Policy) => request<{ number: number; policy: Policy }>(base + '/pipeline/policy', {
      method: 'PUT', body: policy, csrf: user.csrf_token,
    }),
    onSuccess: data => { client.setQueryData(key, data); setValues(undefined) },
  })
  if (query.error) return <Failure error={query.error} />
  if (!rules) return <Skeleton />
  const editable = manager(workspace.role) && !draft.archived_at
  return <section className="panel">
    <header className="panel-header"><div><h2>Execution policy</h2>
      <p>{query.data?.number ? `Saved policy v${query.data.number}` : 'Workspace defaults'} · Only workspace managers can update this policy.</p></div></header>
    <form onSubmit={event => { event.preventDefault(); save.mutate(rules) }} className="panel-form">
      <fieldset className="pipeline-policy" disabled={!editable || save.isPending}>
        {policyChecks.map(([key, name]) => <label className="flex items-center gap-2" key={key}>
          <input type="checkbox" checked={rules[key]} onChange={event => setValues({ ...rules, [key]: event.target.checked })} />{name}</label>)}
        <label>Block at severity<select value={rules.severity_threshold ?? ''} onChange={event => setValues({
          ...rules, severity_threshold: (event.target.value || null) as Policy['severity_threshold'],
        })}><option value="">Record findings only</option>
          <option value="low">Low or higher</option><option value="medium">Medium or higher</option>
          <option value="high">High or higher</option><option value="critical">Critical</option></select></label>
        <div className="form-grid"><label>Concurrent project runs<input type="number" min={1} max={8} value={rules.max_concurrent_runs}
          onChange={event => setValues({ ...rules, max_concurrent_runs: Number(event.target.value) })} /></label>
          <label>Automatic retries per stage<input type="number" min={0} max={3} value={rules.max_retries}
            onChange={event => setValues({ ...rules, max_retries: Number(event.target.value) })} /></label></div>
      </fieldset>
      {(rules.require_source_security || rules.require_container_security) && <p className="pipeline-pending">
        Missing or incomplete required scan coverage blocks packaging.</p>}
      {editable && <Button disabled={!values || save.isPending}>Save execution policy</Button>}
      {save.error && <Failure error={save.error} />}
      {save.isSuccess && !values && <small role="status">Policy saved.</small>}
    </form>
  </section>
}

export function PipelineReview({ draft }: { draft: Draft }) {
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const [environment, setEnvironment] = useState<Environment>('testing')
  const [versionId, setVersion] = useState('')
  const [workflowId, setWorkflow] = useState('')
  const [executionProvider, setExecutionProvider] = useState(draft.repository?.execution_provider ?? 'local')
  const githubConnected = draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected'
  const workflows = useGitHubWorkflows(base, !!githubConnected)
  const [skip, setSkip] = useState(false)
  const [requestId] = useState(() => crypto.randomUUID())
  const versions = useQuery({ queryKey: ['pipeline-versions', base], queryFn: () => request<Items<Version>>(base + '/pipeline/versions') })
  const chosen = versions.data?.items.find(item => item.id === versionId) ?? versions.data?.items[0]
  const synchronized = workflows.data?.items.filter(item => item.pipeline_version_id === chosen?.id && item.sync.status !== 'review') ?? []
  const workflow = synchronized.find(item => item.id === workflowId) ?? synchronized[0]
  const managed = executionProvider === 'github-actions'
  const rules = useQuery({ queryKey: ['pipeline-policy', base], queryFn: () => request<{ number: number; policy: Policy }>(base + '/pipeline/policy') })
  const variables = useQuery({ queryKey: ['pipeline-review-variables', base, environment],
    queryFn: () => request<Variables>(base + '/environments/' + environment + '/variables') })
  const delivery = useQuery({ queryKey: ['delivery-targets', base], queryFn: () =>
    request<{ items: { id: string; name: string; environment: string; require_approval: boolean }[] }>(base + '/deployment-targets') })
  const start = useMutation({
    mutationFn: () => request<Run>(base + '/executions', {
      method: 'POST', csrf: user.csrf_token, body: { pipeline_version_id: chosen?.id, request_id: requestId,
        revision: draft.revision, environment, environment_revision: variables.data?.revision, skip_variables: skip,
        execution_provider: executionProvider, ...(managed ? { github_workflow_id: workflow?.id } : {}) },
    }),
    onSuccess: data => {
      void client.invalidateQueries({ queryKey: ['onboarding', workspace.id, draft.project_id] })
      navigate(workspaceUrl(workspace.id, `/projects/${draft.project_id}/executions/${data.id}`))
    },
  })
  const state = variables.data
  const issue = variables.error ?? versions.error ?? rules.error
  if (issue) return <Failure error={issue} />
  if (!state || versions.isPending || rules.isPending) return <Skeleton />
  const required = state.missing_required
  const envNames = state.items.filter(item => item.configured && !item.deleted && !item.revoked)
  const allowSkip = !state.items.some(item => !item.deleted && (item.configured || item.required))
  return <section className="panel">
    <header className="panel-header"><div><h2>Review and start</h2><p>Review the configuration for the pinned commit before starting execution.</p></div></header>
    <div className="panel-form pipeline-stack">
      {!chosen && <p className="pipeline-pending">Save a validated pipeline version before starting execution.</p>}
      <div className="form-grid">
        <label>Execution environment<select value={environment} onChange={event => {
          setEnvironment(event.target.value as Environment); setSkip(false); start.reset()
        }}>{Object.entries(environmentNames).filter(([name]) => name !== 'production' || manager(workspace.role))
          .map(([name, label]) => <option key={name} value={name}>{label}</option>)}</select></label>
        <label>Pipeline version<select value={chosen?.id ?? ''} onChange={event => setVersion(event.target.value)}>
          {!chosen && <option value="">No saved pipeline</option>}
          {versions.data?.items.map(item => <option key={item.id} value={item.id}>Version {item.number}</option>)}</select></label>
      </div>
      {githubConnected && <div className="form-grid"><label>Execution provider<select value={executionProvider}
        onChange={event => setExecutionProvider(event.target.value as typeof executionProvider)}>
        <option value="github-actions">GitHub Actions</option><option value="local">Local isolated runner</option>
      </select></label>{managed && <label>Reviewed workflow<select value={workflow?.id ?? ''} onChange={event => setWorkflow(event.target.value)}>
        {!workflow && <option value="">No synchronized workflow</option>}
        {synchronized.map(item => <option value={item.id} key={item.id}>{item.digest.slice(0, 12)} · {item.branch}</option>)}
      </select></label>}</div>}
      {managed && !workflow && <p className="pipeline-pending">Generate, approve, and synchronize a workflow from the pipeline builder.</p>}
      <div className="pipeline-review-grid">
        <div><small>Repository and branch</small><strong>{draft.repository?.full_name}</strong><br />{draft.repository?.branch}</div>
        <div><small>Pinned commit</small><code>{draft.repository?.commit_sha}</code></div>
        <div><small>Build configuration</small><strong>{draft.build?.framework || 'Custom'}</strong><br />
          <code>{draft.build?.build || 'No build command'}</code></div>
        <div><small>Variable readiness</small><strong>{envNames.length} configured</strong><br />{envNames.map(item => item.name).join(', ')}</div>
        <div><small>Deployment targets</small>{delivery.error ? 'Targets unavailable' :
          delivery.data?.items.filter(target => target.environment === environment).map(target =>
            <p key={target.id}>{target.name}{target.require_approval ? ' · Independent approval required' : ''}</p>)
          ?? 'Loading targets'}</div>
        <div><small>Approval policy</small>{rules.data?.policy.require_approval || chosen?.graph.stages.some(item => item.approval)
          ? 'Administrator approval required' : 'Standard execution'}</div>
        <div><small>Worker profile</small>{managed ? workflow?.runner.kind ?? 'GitHub Actions' : draft.repository?.provider === 'fixture' ? 'Trusted synthetic fixture' : 'Isolated gVisor runner'}</div>
      </div>
      {required.length > 0 && <p className="pipeline-pending"><CircleAlert size={15} /> Configure required variables: {required.join(', ')}</p>}
      {allowSkip && <label className="flex items-center gap-2"><input type="checkbox" checked={skip}
        onChange={event => setSkip(event.target.checked)} /> This environment does not require variables</label>}
      {chosen && <ul className="pipeline-review-grid">{chosen.graph.stages.map(stage => <li key={stage.id}>
        <strong>{stage.name} · {stage.service}</strong><br /><small>{stage.adapter === 'unavailable' ? stage.reason : stage.selection_reason ?? stage.tools.join(', ')}</small></li>)}</ul>}
      {managed && environment === 'production' && <p className="pipeline-pending">GitHub production runs require an enrolled deployment authorization boundary.</p>}
      {start.error && <Failure error={start.error} />}
      <div className="form-actions"><Button onClick={() => start.mutate()} disabled={
        !chosen || managed && (!workflow || environment === 'production') || !!required.length || !state.items.some(item => !item.deleted) && !skip || start.isPending || !builder(workspace.role)
      }>{start.isPending ? 'Queuing execution…' : 'Start DevSecOps Pipeline'}<ArrowRight size={16} /></Button></div>
    </div>
  </section>
}

export function ProjectPipelinePage() {
  const { projectId = '' } = useParams()
  const { workspace } = useWorkspace()
  const base = projectPath(workspace.id, projectId)
  const draft = useQuery({ queryKey: ['onboarding', workspace.id, projectId], queryFn: () => request<Draft>(base + '/onboarding') })
  if (draft.error) return <Failure error={draft.error} />
  if (!draft.data) return <Skeleton />
  return <><PageHeading title="Pipeline builder" description={draft.data.project_name}
    actions={<Button asChild variant="outline"><Link to={workspaceUrl(workspace.id, `/projects/${projectId}/onboarding?step=5`)}>
      <GitBranch size={15} /> Project onboarding</Link></Button>} />
    <PipelineBuilder draft={draft.data} /></>
}
