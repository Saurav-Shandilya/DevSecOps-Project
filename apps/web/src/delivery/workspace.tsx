import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowUpRight, Boxes, CircleCheck, Clock, Layers2, Server } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl, type Project } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import './styles.css'

type Items<T> = { items: T[] }
type State = 'awaiting_approval' | 'queued' | 'preparing' | 'deploying' | 'verifying' | 'healthy' |
  'failed' | 'blocked' | 'cancelled' | 'rolling_back' | 'rolled_back'
const terminal: State[] = ['healthy', 'failed', 'blocked', 'cancelled', 'rolled_back']
const environments = ['development', 'preview', 'testing', 'staging', 'production']
const states: State[] = ['awaiting_approval', 'queued', 'preparing', 'deploying', 'verifying', ...terminal, 'rolling_back']
type Deployment = {
  id: string; project_id: string; release_id: string; project_name: string; target: string; environment: string
  application_version: string; state: State; reason: string | null; created_at: string; started_at: string | null
  completed_at: string | null; binding_digest: string; configuration_id: string; target_id: string; rollback_of: string | null
  requested_by: string
}
type Service = { name: string; port: number; health_path: string; protocol: string; variables: string[] }
type Target = { id: string; name: string; provider: string; environment: string; require_approval: boolean
  services: Service[]; health_timeout: number; health_interval: number }
type Detail = Deployment & { binding: Record<string, string>; target_configuration: Target
  approval: { reviewer_id: string; decision: string; created_at: string } | null }
type DeliveryEvent = {
  sequence: number; kind: string; created_at: string
  data: { state?: string; reason?: string; endpoint?: string; service?: string; response_status?: number
    outcome?: string; duration_ms?: number; image_id?: string }
}
type Release = { id: string; project_id: string; run_id: string; application_version: string; state: string
  commit_sha: string; created_at: string; provenance_digest: string; policy: { digest: string; blockers: string[] } }
type Provenance = Release & {
  provenance: { repository: string; pipeline_version_id: string; configuration_version_id: string; image_archive_digest: string
    application_digest: string; sbom_ids: string[]; artifacts: { id: string; filename: string; sha256: string }[] }
}
type Metrics = { total: number; successful: number; failed: number; active: number; pending_approvals: number
  rollback_count: number; average_duration_seconds: number | null }
type Configuration = { id: string; number: number; snapshot: { environment: string } }

const words = (value?: string | null) => (value ?? '').replaceAll('_', ' ').replace(/^./, char => char.toUpperCase())
const detailPath = (workspace: string, item: Deployment) => workspaceUrl(workspace, `/deployments/${item.project_id}/${item.id}`)
const releasePath = (workspace: string, item: Release) => workspaceUrl(workspace, `/releases/${item.project_id}/${item.id}`)

function Status({ value }: { value: string }) {
  const tone = ['healthy', 'rolled_back', 'ready', 'passed'].includes(value) ? 'state-good'
    : ['failed', 'blocked'].includes(value) ? 'state-danger' : ''
  return <span className={`tag ${tone}`}>{words(value)}</span>
}

export function useDeliveryMetrics() {
  const { workspace } = useWorkspace()
  return useQuery({ queryKey: ['delivery-metrics', workspace.id],
    queryFn: () => request<Metrics>(scope(workspace.id) + '/deployment-metrics') })
}

function DeploymentRows({ items }: { items: Deployment[] }) {
  const { workspace } = useWorkspace()
  return items.length ? <ul className="delivery-records">{items.map(row => <li key={row.id}><Link to={detailPath(workspace.id, row)}>
    <span className="project-icon"><Layers2 size={17} /></span>
    <span><strong>{row.project_name || row.target}</strong><small>{row.target} · {row.application_version}</small></span>
    <span className="delivery-environment">{words(row.environment)}</span><Status value={row.state} />
    <time dateTime={row.created_at}>{dateLabel(row.created_at)}</time><ArrowUpRight size={15} />
  </Link></li>)}</ul> : <Empty icon={Layers2} title="No deployments found" detail="Deploy a verified release or change the filters." />
}

export function DeploymentsPage() {
  const { workspace } = useWorkspace()
  const [environment, setEnvironment] = useState('')
  const [state, setState] = useState('')
  const [project, setProject] = useState('')
  const org = scope(workspace.id)
  const root = workspaceUrl(workspace.id)
  const metrics = useDeliveryMetrics()
  const projects = useQuery({ queryKey: ['projects', workspace.id], queryFn: () => request<Project[]>(org + '/projects') })
  const filters = new URLSearchParams(Object.entries({ environment, state, project_id: project }).filter(([, value]) => value))
  const history = useQuery({ queryKey: ['deliveries', org, filters.toString()],
    queryFn: () => request<Items<Deployment>>(org + '/deployments?' + filters), refetchInterval: 7000 })
  const data = metrics.data
  const rate = data && data.successful + data.failed > 0
    ? `${Math.round(100 * data.successful / (data.successful + data.failed))}%` : '—'
  return <div className="delivery-workspace">
    <PageHeading title="Deployments" description="Release history and verified rollout outcomes across your environments."
      actions={<Button asChild variant="outline"><Link to={root + '/environments'}><Server size={16} /> Environments</Link></Button>} />
    {metrics.error && <Failure error={metrics.error} />}
    <section className="delivery-metrics" aria-label="Deployment metrics">
      {([['Total deployments', data?.total, Layers2], ['Healthy', data?.successful, CircleCheck],
        ['Failed', data?.failed, Activity], ['Active', data?.active, Activity], ['Awaiting approval', data?.pending_approvals, Clock],
        ['Success rate', rate, CircleCheck], ['Average duration', data?.average_duration_seconds == null
          ? '—' : `${data.average_duration_seconds.toFixed(1)} s`, Clock], ['Rollbacks', data?.rollback_count, Layers2]] as const)
        .map(([label, value, Icon]) => <article className="metric" key={label}><div><Icon size={16} /><span>{label}</span></div>
          <strong>{value ?? '—'}</strong></article>)}
    </section>
    <section className="panel">
      <header className="panel-header"><div><h2>Deployment history</h2></div><Button asChild size="small" variant="outline">
        <Link to={root + '/releases'}>View releases</Link></Button></header>
      <div className="delivery-filters">
        <label>Project<select value={project} onChange={event => setProject(event.target.value)}>
          <option value="">All projects</option>{projects.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label>Environment<select value={environment} onChange={event => setEnvironment(event.target.value)}>
          <option value="">All environments</option>{environments.map(item => <option key={item} value={item}>{words(item)}</option>)}
        </select></label>
        <label>Status<select value={state} onChange={event => setState(event.target.value)}>
          <option value="">All statuses</option>{states.map(item => <option key={item} value={item}>{words(item)}</option>)}
        </select></label>
      </div>
      {history.isPending ? <Skeleton /> : history.error ? <Failure error={history.error} /> : <DeploymentRows items={history.data.items} />}
    </section>
  </div>
}

export function DeploymentApprovals() {
  const { workspace } = useWorkspace()
  const org = scope(workspace.id)
  const pending = useQuery({ queryKey: ['delivery-approvals', org], queryFn: () =>
    request<Items<Deployment>>(org + '/deployments?state=awaiting_approval') })
  if (!pending.data?.items.length) return pending.error && <Failure error={pending.error} />
  return <section className="panel"><header className="panel-header"><div><h2>Deployment approvals</h2></div></header>
    <DeploymentRows items={pending.data.items} /></section>
}

export function TargetSetup({ project }: { project: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const base = scope(workspace.id) + '/projects/' + project
  const targets = useQuery({ queryKey: ['delivery-targets', base], enabled: Boolean(project), queryFn: () =>
    request<Items<Target> & { private_execution_enabled: boolean }>(base + '/deployment-targets') })
  const [show, setShow] = useState(false)
  const [provider, setProvider] = useState('docker')
  const [serviceCount, setServiceCount] = useState(2)
  const create = useMutation({ mutationFn: (body: object) => request<Target>(base + '/deployment-targets',
    { method: 'POST', body, csrf: user.csrf_token }), onSuccess: () => {
    setShow(false); void client.invalidateQueries({ queryKey: ['delivery-targets', base] })
  } })
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const services = Array.from({ length: provider === 'compose' ? serviceCount : 1 }, (_, index) => ({
      name: form.get(`service-${index}`), port: Number(form.get(`port-${index}`)),
      protocol: form.get(`protocol-${index}`), health_path: form.get(`health-${index}`),
      variables: String(form.get(`variables-${index}`) ?? '').split(',').map(name => name.trim()).filter(Boolean),
      memory_mb: Number(form.get(`memory-${index}`)), cpu_millis: Number(form.get(`cpu-${index}`)),
    }))
    create.mutate({ name: form.get('name'), provider, environment: form.get('environment'),
      require_approval: form.has('approve'), health_timeout: Number(form.get('timeout')),
      health_interval: Number(form.get('interval')), services })
  }
  if (!project) return null
  return <section className="panel">
    <header className="panel-header"><div><h2>Infrastructure targets</h2><p>Private runtimes and health requirements for this project.</p></div>
      {manager(workspace.role) && <Button size="small" variant="outline" onClick={() => setShow(!show)}>{show ? 'Close' : 'Add target'}</Button>}
    </header>
    {targets.isPending ? <Skeleton /> : targets.error ? <Failure error={targets.error} /> : <>
      {!targets.data.private_execution_enabled && <p className="delivery-notice" role="status">Private delivery execution is disabled in this workspace installation.</p>}
      {targets.data.items.length ? <ul className="delivery-targets">{targets.data.items.map(target => <li key={target.id}>
        <span className="project-icon"><Server size={16} /></span><div><strong>{target.name}</strong>
          <small>{words(target.environment)} · {words(target.provider)} · {target.services.length} {target.services.length === 1 ? 'service' : 'services'}</small>
          <code>{target.id}</code></div><span className="tag">{target.require_approval ? 'Approval required' : 'Policy controlled'}</span>
      </li>)}</ul> : !show && <Empty icon={Server} title="No targets configured" detail="Pipeline builds and tests remain available." />}
    </>}
    {show && <form className="panel-form stack-form" onSubmit={save}>
      <div className="delivery-form-grid">
        <label>Target name<input name="name" maxLength={80} required /></label>
        <label>Provider<select value={provider} onChange={event => setProvider(event.target.value)}><option value="docker">Local Docker</option>
          <option value="compose">Docker Compose</option></select></label>
        <label>Environment<select name="environment" defaultValue="testing">
          {environments.map(value => <option key={value} value={value} disabled={value === 'production'}>{words(value)}</option>)}
        </select></label>
        <label>Health timeout (seconds)<input name="timeout" type="number" min={5} max={60} defaultValue={25} required /></label>
        <label>Probe interval (seconds)<input name="interval" type="number" min={1} max={10} defaultValue={2} required /></label>
        {provider === 'compose' && <label>Services<select value={serviceCount} onChange={event => setServiceCount(Number(event.target.value))}>
          {[2, 3, 4, 5, 6].map(count => <option key={count}>{count}</option>)}</select></label>}
      </div>
      {Array.from({ length: provider === 'compose' ? serviceCount : 1 }, (_, index) =>
        <fieldset className="delivery-form-grid" key={index}><legend>Service {index + 1}</legend>
          <label>Name<input name={`service-${index}`} pattern="[a-z][a-z0-9-]{0,30}" defaultValue={index ? `service-${index + 1}` : 'app'} required /></label>
          <label>Application port<input name={`port-${index}`} type="number" min={1024} max={65535} defaultValue={8080} required /></label>
          <label>Health protocol<select name={`protocol-${index}`}><option value="http">HTTP</option><option value="tcp">TCP</option></select></label>
          <label>Health path<input name={`health-${index}`} defaultValue="/health" maxLength={150} required /></label>
          <label>Memory (MiB)<input name={`memory-${index}`} type="number" min={32} max={1024} defaultValue={128} required /></label>
          <label>CPU (millicores)<input name={`cpu-${index}`} type="number" min={100} max={2000} defaultValue={250} required /></label>
          <label>Runtime variable names<input name={`variables-${index}`} placeholder="KEY_ONE, KEY_TWO" /></label>
        </fieldset>)}
      <label className="delivery-checkbox"><input type="checkbox" name="approve" defaultChecked /> Require independent approval</label>
      {create.error && <Failure error={create.error} />}
      <div className="form-actions"><Button disabled={create.isPending}>Save target</Button></div>
    </form>}
  </section>
}

export function EnvironmentsPage() {
  const { workspace } = useWorkspace()
  const org = scope(workspace.id)
  const [selected, setSelected] = useState('')
  const projects = useQuery({ queryKey: ['projects', workspace.id], queryFn: () => request<Project[]>(org + '/projects') })
  const project = selected || projects.data?.[0]?.id || ''
  const history = useQuery({ queryKey: ['delivery-environments', org, project], enabled: Boolean(project), queryFn: () =>
    request<Items<Deployment>>(org + '/deployments?project_id=' + project) })
  return <div className="delivery-workspace">
    <PageHeading title="Environments" description="Manage private targets and inspect the latest rollout in each environment." />
    {projects.error && <Failure error={projects.error} />}
    {projects.data?.length ? <section className="panel delivery-filters"><label>Project<select value={project}
      onChange={event => setSelected(event.target.value)}>{projects.data.map(value => <option value={value.id} key={value.id}>{value.name}</option>)}
    </select></label><Button asChild variant="outline" size="small"><Link to={workspaceUrl(workspace.id,
      `/projects/${project}/onboarding?step=4`)}>Runtime variables</Link></Button></section> : null}
    {history.error && <Failure error={history.error} />}
    <section className="delivery-environments" aria-label="Project environments">{environments.map(env => {
      const latest = history.data?.items.find(item => item.environment === env)
      return <article className="panel" key={env}><header><h2>{words(env)}</h2>{env === 'production' && <span className="tag">Protected</span>}</header>
        {latest ? <><Status value={latest.state} /><p>{latest.target} · {latest.application_version}</p>
          <Link className="section-link" to={detailPath(workspace.id, latest)}>Latest deployment <ArrowUpRight size={14} /></Link></>
          : <p className="muted">No rollout recorded.</p>}</article>
    })}</section>
    <TargetSetup project={project} />
  </div>
}

export function ReleasesPage() {
  const { workspace } = useWorkspace()
  const releases = useQuery({ queryKey: ['delivery-releases', workspace.id],
    queryFn: () => request<Items<Release>>(scope(workspace.id) + '/releases') })
  return <div className="delivery-workspace">
    <PageHeading title="Releases" description="Inspect packaged applications and their pinned verification records." />
    <section className="panel"><header className="panel-header"><div><h2>Release history</h2></div></header>
      {releases.isPending ? <Skeleton /> : releases.error ? <Failure error={releases.error} /> :
        releases.data.items.length ? <ul className="delivery-records">{releases.data.items.map(item =>
          <li key={item.id}><Link to={releasePath(workspace.id, item)}><span className="project-icon"><Boxes size={17} /></span>
            <span><strong>Release {item.application_version}</strong><small>{item.commit_sha.slice(0, 12)}</small></span>
            <Status value={item.state} /><time dateTime={item.created_at}>{dateLabel(item.created_at)}</time><ArrowUpRight size={15} />
          </Link></li>)}</ul> : <Empty icon={Boxes} title="No releases packaged"
          detail="Open a finished pipeline execution to package its recorded artifacts." />}
    </section>
  </div>
}

export function PackageRelease({ project, run }: { project: string; run: string }) {
  const { workspace, user } = useWorkspace()
  const [version, setVersion] = useState('')
  const navigate = useNavigate()
  const client = useQueryClient()
  const pack = useMutation({
    mutationFn: () => request<Release>(scope(workspace.id) + `/projects/${project}/releases`, {
      method: 'POST', body: { run_id: run, application_version: version }, csrf: user.csrf_token,
    }), onSuccess: result => {
      void client.invalidateQueries({ queryKey: ['delivery-releases'] })
      navigate(releasePath(workspace.id, result))
    },
  })
  if (!builder(workspace.role)) return null
  return <form className="delivery-filters" onSubmit={event => { event.preventDefault(); pack.mutate() }}>
    <label>Release version<input value={version} onChange={event => setVersion(event.target.value)} maxLength={64}
      pattern="[A-Za-z0-9][A-Za-z0-9.+_-]*" required placeholder="1.0.0" /></label>
    <Button size="small" variant="outline" disabled={pack.isPending}>Package release</Button>
    {pack.error && <Failure error={pack.error} />}
  </form>
}

export function ReleasePage() {
  const { workspace, user } = useWorkspace()
  const { projectId = '', releaseId = '' } = useParams()
  const base = scope(workspace.id) + '/projects/' + projectId
  const root = workspaceUrl(workspace.id)
  const navigate = useNavigate()
  const [target, setTarget] = useState('')
  const [configuration, setConfiguration] = useState('')
  const release = useQuery({ queryKey: ['delivery-release', base, releaseId],
    queryFn: () => request<Provenance>(base + '/releases/' + releaseId) })
  const allowed = builder(workspace.role) && release.data?.state === 'ready'
  const targets = useQuery({ queryKey: ['delivery-targets', base], enabled: allowed,
    queryFn: () => request<Items<Target> & { private_execution_enabled: boolean }>(base + '/deployment-targets') })
  const configurations = useQuery({ queryKey: ['delivery-configurations', base], enabled: allowed,
    queryFn: () => request<Items<Configuration>>(base + '/configuration-versions') })
  const selected = targets.data?.items.find(item => item.id === target)
  const schedule = useMutation({
    mutationFn: () => request<Deployment>(base + '/deployments', { method: 'POST', csrf: user.csrf_token,
      body: { request_id: crypto.randomUUID(), target_id: target, configuration_id: configuration, release_id: releaseId } }),
    onSuccess: row => navigate(detailPath(workspace.id, row)),
  })
  if (release.isPending) return <Skeleton />
  if (release.error) return <Failure error={release.error} />
  const data = release.data
  return <div className="delivery-workspace">
    <PageHeading title={'Release ' + data.application_version} description={data.provenance.repository}
      actions={<Status value={data.state} />} />
    <section className="panel"><header className="panel-header"><div><h2>Provenance</h2></div>
      <Button asChild variant="outline" size="small"><Link to={root + `/projects/${projectId}/executions/${data.run_id}`}>
        Open pipeline <ArrowUpRight size={14} /></Link></Button></header>
      <dl className="delivery-details">
        <div><dt>Commit SHA</dt><dd>{data.commit_sha}</dd></div><div><dt>Provenance checksum</dt><dd>{data.provenance_digest}</dd></div>
        <div><dt>Image archive digest</dt><dd>{data.provenance.image_archive_digest ?? 'Unavailable'}</dd></div>
        <div><dt>Application digest</dt><dd>{data.provenance.application_digest ?? 'Unavailable'}</dd></div>
        <div><dt>Configuration version</dt><dd>{data.provenance.configuration_version_id}</dd></div>
        <div><dt>Pipeline version</dt><dd>{data.provenance.pipeline_version_id}</dd></div>
      </dl>
      {data.policy.blockers.length > 0 && <ul className="delivery-notice">{data.policy.blockers.map(reason =>
        <li key={reason}>{words(reason)}</li>)}</ul>}
    </section>
    <section className="panel"><header className="panel-header"><div><h2>Release artifacts</h2></div></header>
      <ul className="delivery-artifacts">{data.provenance.artifacts.map(artifact => <li key={artifact.id}>
        <a href={`/api/v1${base}/executions/${data.run_id}/artifacts/${artifact.id}`}>{artifact.filename}</a><code>{artifact.sha256}</code>
      </li>)}{data.provenance.sbom_ids.map(id => <li key={id}>
        <a href={`/api/v1${scope(workspace.id)}/security/reports/${id}/download`}>Download SBOM report</a>
      </li>)}</ul>
      {!data.provenance.artifacts.length && <Empty title="No verified artifacts" detail="Check the source pipeline for available output." />}
    </section>
    {allowed && <section className="panel"><header className="panel-header"><div><h2>Request deployment</h2>
      <p>Choose a target and a pinned configuration for its environment.</p></div></header>
      {targets.error && <Failure error={targets.error} />}{configurations.error && <Failure error={configurations.error} />}
      <form className="delivery-filters" onSubmit={event => { event.preventDefault(); schedule.mutate() }}>
        <label>Target<select value={target} onChange={event => { setTarget(event.target.value); setConfiguration('') }} required>
          <option value="">Select target</option>{targets.data?.items.map(item =>
            <option key={item.id} value={item.id}>{item.name} · {words(item.environment)}</option>)}
        </select></label>
        <label>Configuration<select value={configuration} onChange={event => setConfiguration(event.target.value)} required>
          <option value="">Select configuration</option>{configurations.data?.items.filter(item =>
            item.snapshot.environment === selected?.environment).map(item =>
            <option key={item.id} value={item.id}>Version {item.number}</option>)}
        </select></label>
        <Button disabled={schedule.isPending || !target || !configuration || !targets.data?.private_execution_enabled}>Request deployment</Button>
        {schedule.error && <Failure error={schedule.error} />}
      </form>
      {targets.data && !targets.data.private_execution_enabled && <p className="delivery-notice">Private delivery execution is disabled.</p>}
    </section>}
  </div>
}

const tabs = ['Overview', 'Logs', 'Infrastructure', 'Configuration', 'Health checks', 'Release artifacts', 'Approvals',
  'AI analysis', 'Rollback history'] as const

export function DeploymentPage() {
  const { workspace, user } = useWorkspace()
  const { projectId = '', deploymentId = '' } = useParams()
  const org = scope(workspace.id)
  const base = org + `/projects/${projectId}/deployments/${deploymentId}`
  const root = workspaceUrl(workspace.id)
  const client = useQueryClient()
  const navigate = useNavigate()
  const [tab, setTab] = useState<(typeof tabs)[number]>('Overview')
  const [eventSearch, setEventSearch] = useState('')
  const [restore, setRestore] = useState('')
  const [databaseReviewed, setDatabaseReviewed] = useState(false)
  const detail = useQuery({ queryKey: ['delivery-detail', base], queryFn: () => request<Detail>(base),
    refetchInterval: query => query.state.data && terminal.includes(query.state.data.state) ? false : 5000 })
  const history = useQuery({ queryKey: ['delivery-events', base], queryFn: async () => {
    let after = 0
    const events: DeliveryEvent[] = []
    while (true) {
      const page = await request<Items<DeliveryEvent>>(base + '/events?after=' + after)
      events.push(...page.items)
      if (page.items.length < 100) return events
      after = events.at(-1)!.sequence
    }
  } })
  const previous = useQuery({ queryKey: ['deliveries', org, projectId], enabled: tab === 'Rollback history',
    queryFn: () => request<Items<Deployment>>(org + '/deployments?project_id=' + projectId) })
  const active = detail.data && !terminal.includes(detail.data.state)
  useEffect(() => {
    if (!active) return
    const source = new EventSource('/api/v1' + base + '/stream')
    const refresh = () => {
      void client.invalidateQueries({ queryKey: ['delivery-detail', base] })
      void client.invalidateQueries({ queryKey: ['delivery-events', base] })
    }
    source.onmessage = refresh
    source.addEventListener('finished', () => { source.close(); refresh() })
    source.addEventListener('access-ended', () => { source.close(); refresh() })
    return () => source.close()
  }, [active, base, client])
  const action = useMutation({ mutationFn: async (value: 'approve' | 'reject' | 'cancel' | 'rollback') => {
    const path = value === 'approve' || value === 'reject' ? 'review' : value
    const body = path === 'review' ? { decision: value, binding_digest: detail.data?.binding_digest }
      : path === 'rollback' ? { request_id: crypto.randomUUID(), restore_deployment_id: restore,
        database_compatibility_reviewed: databaseReviewed } : {}
    return request<Deployment>(base + '/' + path, { method: 'POST', body, csrf: user.csrf_token })
  }, onSuccess: result => {
    for (const key of [['delivery-detail', base], ['delivery-events', base], ['deliveries'], ['delivery-approvals'], ['delivery-metrics']])
      void client.invalidateQueries({ queryKey: key })
    if (result.id !== deploymentId) navigate(detailPath(workspace.id, result))
  } })
  const investigate = useMutation({
    mutationFn: async () => {
      const row = await request<Release>(org + `/projects/${projectId}/releases/${detail.data?.release_id}`)
      return request<{ id: string }>(org + `/projects/${projectId}/ai/investigations`, { method: 'POST', csrf: user.csrf_token,
        body: { request_id: crypto.randomUUID(), run_id: row.run_id, intent: 'readiness', deployment_id: deploymentId } })
    }, onSuccess: job => navigate(root + `/agents/${projectId}/${job.id}`),
  })
  if (detail.isPending) return <Skeleton />
  if (detail.error) return <Failure error={detail.error} />
  const row = detail.data
  const events = history.data ?? []
  const checks = events.filter(event => event.kind === 'deployment.health')
  const previousHealthy = previous.data?.items.filter(item => item.target_id === row.target_id &&
    ['healthy', 'rolled_back'].includes(item.state) && Date.parse(item.created_at) < Date.parse(row.created_at))
  const duration = row.completed_at && row.started_at
    ? `${Math.max(0, (Date.parse(row.completed_at) - Date.parse(row.started_at)) / 1000).toFixed(1)} s` : '—'
  return <div className="delivery-workspace">
    <PageHeading title={row.project_name} description={`Deployment ${row.id} · ${words(row.environment)}`}
      actions={<><Status value={row.state} />{['awaiting_approval', 'queued', 'preparing'].includes(row.state) &&
        (row.requested_by === user.id || manager(workspace.role)) && <Button variant="outline" size="small"
          onClick={() => action.mutate('cancel')} disabled={action.isPending}>Cancel deployment</Button>}</>} />
    {row.reason && <p className="delivery-notice" role="status">{words(row.reason)}</p>}
    {action.error && <Failure error={action.error} />}
    <section className="panel">
      <nav aria-label="Deployment details" className="delivery-tabs">{tabs.map(value =>
        <button type="button" aria-current={tab === value ? 'page' : undefined} key={value} onClick={() => setTab(value)}>{value}</button>)}</nav>
      {tab === 'Overview' && <><dl className="delivery-details"><div><dt>Provider</dt><dd>{words(row.target_configuration.provider)}</dd></div>
        <div><dt>Target</dt><dd>{row.target}</dd></div><div><dt>Release</dt><dd>{row.application_version}</dd></div>
        <div><dt>Commit SHA</dt><dd>{row.binding.commit_sha}</dd></div><div><dt>Duration</dt><dd>{duration}</dd></div>
      </dl><div className="delivery-pane"><h2>Deployment timeline</h2><EventList events={events} /></div></>}
      {tab === 'Logs' && <div className="delivery-pane">
        <div className="delivery-filters"><label>Search delivery events<input value={eventSearch} onChange={event => setEventSearch(event.target.value)} /></label>
          <Button variant="outline" size="small" onClick={() => {
            const output = URL.createObjectURL(new Blob([events.map(event => JSON.stringify(event)).join('\n')], { type: 'text/plain' }))
            const anchor = document.createElement('a'); anchor.href = output; anchor.download = `deployment-${row.id}.jsonl`
            anchor.click(); URL.revokeObjectURL(output)
          }} disabled={!events.length}>Download events</Button></div>
        <p className="muted">Sanitized execution events. Application stdout is disabled in the private profile.</p>
        <EventList events={events.filter(event => JSON.stringify(event).toLowerCase().includes(eventSearch.toLowerCase()))} />
      </div>}
      {tab === 'Infrastructure' && <div className="delivery-pane"><h2>{row.target}</h2>
        <p>{words(row.target_configuration.provider)} · {words(row.environment)} · Private Docker network</p>
        <ul className="delivery-artifacts">{row.target_configuration.services.map(service =>
          <li key={service.name}>{service.name} · Port {service.port} · {service.protocol.toUpperCase()} {service.health_path}</li>)}</ul>
      </div>}
      {tab === 'Configuration' && <dl className="delivery-details">
        <div><dt>Configuration version</dt><dd>{row.configuration_id}</dd></div>
        <div><dt>Configuration checksum</dt><dd>{row.binding.configuration_digest}</dd></div>
        {row.target_configuration.services.map(service => <div key={service.name}><dt>{service.name} variable bindings</dt>
          <dd>{service.variables.join(', ') || 'None'}</dd></div>)}
      </dl>}
      {tab === 'Health checks' && <div className="delivery-pane"><h2>Verification results</h2>{checks.length ?
        <ul className="delivery-timeline">{checks.map(check => <li key={check.sequence}>
          <Status value={check.data.outcome ?? 'unverified'} /><strong>{check.data.service}</strong>
          <code>{check.data.endpoint}</code><small>{check.data.response_status ?? words(check.data.reason)} · {check.data.duration_ms} ms</small>
          <time dateTime={check.created_at}>{dateLabel(check.created_at)}</time>
        </li>)}</ul> : <Empty title="No health checks recorded" detail="A worker must start the release and probe the application." />}</div>}
      {tab === 'Release artifacts' && <div className="delivery-pane"><h2>Verified release</h2>
        <Link className="section-link" to={root + `/releases/${projectId}/${row.release_id}`}>Open release {row.application_version}<ArrowUpRight size={15} /></Link>
      </div>}
      {tab === 'Approvals' && <div className="delivery-pane"><h2>Deployment approval</h2>
        {row.approval ? <p>{words(row.approval.decision)} · {dateLabel(row.approval.created_at)}</p>
          : <p className="muted">{row.state === 'awaiting_approval' ? 'Waiting for an independent administrator.' : 'No decision recorded.'}</p>}
        <p><strong>Binding checksum</strong> <code>{row.binding_digest}</code></p>
        {row.state === 'awaiting_approval' && manager(workspace.role) && row.requested_by !== user.id &&
          <div className="form-actions"><Button variant="outline" onClick={() => action.mutate('reject')} disabled={action.isPending}>Reject</Button>
            <Button onClick={() => action.mutate('approve')} disabled={action.isPending}>Approve deployment</Button></div>}
      </div>}
      {tab === 'AI analysis' && <div className="delivery-pane"><h2>Deployment investigation</h2>
        <p>Ask the Deployment Agent to review the recorded rollout and health evidence.</p>{builder(workspace.role) &&
          <Button onClick={() => investigate.mutate()} disabled={investigate.isPending}>Investigate deployment</Button>}
        {investigate.error && <Failure error={investigate.error} />}
      </div>}
      {tab === 'Rollback history' && <div className="delivery-pane"><h2>Restore a verified release</h2>
        {row.rollback_of && <p>Rollback of <Link to={root + `/deployments/${projectId}/${row.rollback_of}`}>{row.rollback_of}</Link></p>}
        {previous.error && <Failure error={previous.error} />}
        {previousHealthy?.length && manager(workspace.role) && ['healthy', 'rolled_back', 'failed'].includes(row.state) ?
          <form className="stack-form" onSubmit={event => { event.preventDefault(); action.mutate('rollback') }}>
            <label>Previous healthy deployment<select value={restore} onChange={event => setRestore(event.target.value)} required>
              <option value="">Select deployment</option>{previousHealthy.map(item => <option key={item.id} value={item.id}>
                {item.application_version} · {dateLabel(item.created_at)}</option>)}
            </select></label>
            <label className="delivery-checkbox"><input type="checkbox" required checked={databaseReviewed}
              onChange={event => setDatabaseReviewed(event.target.checked)} /> Database compatibility reviewed</label>
            <Button disabled={!restore || !databaseReviewed || action.isPending}>Request rollback</Button>
          </form> : <p className="muted">No eligible rollback for this deployment.</p>}
      </div>}
      {history.error && <Failure error={history.error} />}
    </section>
  </div>
}

function EventList({ events }: { events: DeliveryEvent[] }) {
  return events.length ? <ol className="delivery-timeline">{events.map(event => <li key={event.sequence}>
    <span className="project-icon"><Activity size={15} /></span>
    <strong>{words(event.data.state || event.kind.split('.').at(-1))}</strong>
    <small>{event.data.service || words(event.data.reason)} {event.data.response_status ?? ''}</small>
    <time dateTime={event.created_at}>{dateLabel(event.created_at)}</time>
  </li>)}</ol> : <p className="muted">No matching execution events.</p>
}
