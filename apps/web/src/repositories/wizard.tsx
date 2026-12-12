import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, FileCode2, FolderTree, GitBranch, ScanLine } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { builder, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, onboarding, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { CreateProject, useWorkspace } from '@/pages'
import { EnvironmentsPanel } from './environment'
import { ProviderIcon, RepositoryChoice } from './provider-picker'
import { projectPath, providers, type Build, type Detection, type Draft, type Service } from './types'

const PipelineBuilder = lazy(() => import('@/pipelines/builder').then(module => ({ default: module.PipelineBuilder })))
const PipelinePolicy = lazy(() => import('@/pipelines/builder').then(module => ({ default: module.PipelinePolicy })))
const PipelineReview = lazy(() => import('@/pipelines/builder').then(module => ({ default: module.PipelineReview })))
const TargetSetup = lazy(() => import('@/delivery/workspace').then(module => ({ default: module.TargetSetup })))

export function RepositoryWizard() {
  const { projectId } = useParams()
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const [parameters, setParameters] = useSearchParams()
  const [createRecord, setCreateRecord] = useState(false)
  const [fixture, setFixture] = useState('')
  const client = useQueryClient()
  const base = projectId ? projectPath(workspace.id, projectId) : ''
  const org = scope(workspace.id)
  const projectUrl = workspaceUrl(workspace.id, '/projects')
  const key = ['onboarding', workspace.id, projectId]
  const query = useQuery({
    queryKey: key, enabled: Boolean(projectId),
    queryFn: () => request<Draft>(base + '/onboarding'),
  })
  const fixtures = useQuery({
    queryKey: ['execution-fixtures', workspace.id], enabled: !projectId,
    queryFn: () => request<{ items: { key: string; name: string }[] }>(org + '/execution-fixtures'),
  })
  const draft = query.data
  const max = draft?.step === 5 ? 8 : draft?.step ?? 1
  const requested = Number(parameters.get('step') || max)
  const step = requested >= 1 && requested <= max && Number.isInteger(requested) && parameters.has('step')
    ? requested : draft?.step ?? 1
  const editable = builder(workspace.role)
  const save = useMutation({
    mutationFn: ({ path, method, body }: { path: string; method: string; body: object }) =>
      request<Draft>(path, { method, csrf: user.csrf_token, body }),
    onSuccess: (result, action) => {
      client.setQueryData(['onboarding', workspace.id, result.project_id], result)
      for (const domain of ['projects', 'workspace-repositories', 'overview', 'project', 'audit']) {
        void client.invalidateQueries({ queryKey: [domain, workspace.id] })
      }
      if (!projectId) navigate(projectUrl + '/' + result.project_id + '/onboarding')
      else setParameters({ step: action.path.endsWith('/detect') ? '2' : String(result.step) })
    },
  })
  function go(number: number) { save.reset(); setParameters({ step: String(number) }) }
  if (projectId && query.isPending) return <Skeleton />
  if (query.isError) return <Failure error={query.error} retry={() => void query.refetch()} />
  if (!editable) return <Empty icon={GitBranch} title="Project onboarding requires write access"
    detail="Ask a workspace owner or developer to configure this project." />
  if (draft?.archived_at) return <Empty icon={GitBranch} title="Project is archived"
    detail="Restore the project from its settings before resuming onboarding."
    action={<Button asChild variant="outline"><Link to={projectUrl + '/' + draft.project_id}>Project details</Link></Button>} />
  const metadata = draft?.repository
  return <>
    <PageHeading title="Import & deploy" description="Connect a repository, approve its configuration, and run build and test jobs."
      actions={projectId ? <Button asChild variant="outline"><Link to={projectUrl + '/' + projectId}><ArrowLeft size={15} /> Project details</Link></Button>
        : <Button variant="outline" onClick={() => setCreateRecord(true)}>Create project record</Button>} />
    <div className="wizard-layout">
      <section className="panel wizard-progress" aria-label="Project onboarding progress">
        <header className="panel-header"><div><h2>Onboarding</h2><p>{draft?.project_name ?? 'New project'}</p></div></header>
        <ol className="onboarding-list">
          {onboarding.map((item, index) => {
            const number = index + 1
            const available = number <= max && number !== 7
            return <li key={item.title} data-current={number === step || undefined}>
              <span className="step-number">{number < (draft?.step ?? 1) ? <Check size={16} /> : String(number).padStart(2, '0')}</span>
              <div>{available ? <button type="button" aria-current={number === step ? 'step' : undefined}
                disabled={save.isPending} onClick={() => go(number)}>{item.title}</button> : <strong>{item.title}</strong>}
              <small>{number === 7 ? `Phase ${item.phase} · Planned` : number < (draft?.step ?? 1) ? 'Saved' : number === step ? 'In progress' : 'Upcoming'}</small></div>
            </li>
          })}
        </ol>
      </section>
      <div className="wizard-main">
        {metadata && <div className="wizard-repo-context"><ProviderIcon provider={metadata.provider} />
          <strong>{metadata.full_name}</strong><span className="tag">{metadata.branch}</span><code title={metadata.commit_sha}>{metadata.commit_sha.slice(0, 12)}</code>
        </div>}
        {step === 1 && <section className="panel">
          <header className="panel-header"><div><h2>Choose a repository</h2><p>Find a public repository or choose one from an authorized connection.</p></div></header>
          {metadata?.provider === 'fixture' ? <Empty title="Synthetic repository" detail="This demonstration uses a pinned, bundled Git commit."
            action={<Button onClick={() => go(2)}>Project detection</Button>} /> : <div className="panel-form"><RepositoryChoice initial={
              metadata ? { ...metadata, provider: metadata.provider } : undefined} saving={save.isPending} error={save.error}
            onSave={selection => {
              const projectName = selection.full_name.split('/').at(-1) ?? selection.full_name
              save.mutate(projectId ? { path: base + '/onboarding/repository', method: 'PUT', body: {
                ...selection, revision: draft?.revision ?? 0,
              } } : { path: org + '/onboarding-drafts', method: 'POST', body: { ...selection, project_name: projectName } })
            }} /></div>}
          {!projectId && fixtures.data?.items.length ? <details className="pipeline-fixtures"><summary>Try a synthetic repository</summary>
            <div className="pipeline-filters"><select aria-label="Demonstration repository" value={fixture}
              onChange={event => setFixture(event.target.value)}><option value="">Choose an example</option>
              {fixtures.data.items.map(item => <option key={item.key} value={item.key}>{item.name}</option>)}</select>
              <Button variant="outline" disabled={!fixture || save.isPending} onClick={() => save.mutate({
                path: org + '/execution-fixtures/' + fixture + '/import', method: 'POST', body: {},
              })}>Import example</Button></div>
          </details> : null}
        </section>}
        {step === 2 && draft && <section className="panel">
          <header className="panel-header"><div><h2>Project detection</h2><p>Inspect manifests and source references at the pinned commit.</p></div></header>
          {draft.detection ? <div className="panel-form">
            <DetectionPanel report={draft.detection} />
            <div className="form-actions"><Button variant="outline" onClick={() => go(1)}><ArrowLeft size={15} /> Back</Button>
              <Button onClick={() => go(3)}>Review build settings<ArrowRight size={16} /></Button></div>
          </div> : <Empty icon={ScanLine} title="Analyze this repository"
            detail="Detection reads source and configuration files without installing dependencies or starting the application."
            action={<Button disabled={save.isPending} onClick={() => save.mutate({
              path: base + '/onboarding/detect', method: 'POST', body: { revision: draft.revision },
            })}>{save.isPending ? 'Analyzing commit…' : 'Analyze repository'}</Button>} />}
          {save.isError && <Failure error={save.error} retry={() => void query.refetch()} />}
        </section>}
        {step === 3 && draft && <section className="panel">
          <header className="panel-header"><div><h2>Build configuration</h2><p>Review suggestions and adapt them to the application you want to deploy.</p></div></header>
          <div className="panel-form"><BuildForm key={draft.revision} draft={draft} onBack={() => go(2)}
            busy={save.isPending} error={save.error} onSave={configuration => save.mutate({
              path: base + '/onboarding/build', method: 'PUT', body: { configuration, revision: draft.revision },
            })} /></div>
        </section>}
        {step === 4 && draft && <EnvironmentsPanel draft={draft} onPublished={() => go(5)} />}
        {step === 5 && draft && <div className="pipeline-stack">
          <section className="panel pipeline-toolbar"><h2>Configuration saved</h2><div className="pipeline-filters">
            <Button size="small" variant="outline" onClick={() => go(4)}>Configure another environment</Button>
            <Button asChild size="small" variant="outline"><Link to={projectUrl + '/' + draft.project_id + '?tab=history'}>
              View configuration history</Link></Button></div></section>
          <Suspense fallback={<Skeleton />}><PipelineBuilder draft={draft} /></Suspense>
          <div className="form-actions"><Button onClick={() => go(6)}>Review execution policy<ArrowRight size={16} /></Button></div>
        </div>}
        {step === 6 && draft && <div className="pipeline-stack"><Suspense fallback={<Skeleton />}><PipelinePolicy draft={draft} /></Suspense>
          <div className="form-actions"><Button variant="outline" onClick={() => go(5)}>Back to pipeline</Button>
            <Button variant="outline" onClick={() => go(7)}>Configure deployment</Button>
            <Button onClick={() => go(8)}>Review and start<ArrowRight size={16} /></Button></div></div>}
        {step === 7 && draft && <div className="pipeline-stack"><Suspense fallback={<Skeleton />}>
          <TargetSetup project={draft.project_id} /></Suspense><div className="form-actions">
          <Button variant="outline" onClick={() => go(6)}>Back to policy</Button>
          <Button onClick={() => go(8)}>Continue to review<ArrowRight size={16} /></Button></div></div>}
        {step === 8 && draft && <Suspense fallback={<Skeleton />}><PipelineReview draft={draft} /></Suspense>}
      </div>
    </div>
    <CreateProject open={createRecord} close={() => setCreateRecord(false)} workspace={workspace} user={user} />
  </>
}

export function DetectionPanel({ report }: { report: Detection }) {
  const structure = new Map<string, string[]>()
  for (const path of report.files) {
    const directory = path.includes('/') ? path.slice(0, path.lastIndexOf('/')) : '.'
    structure.set(directory, [...(structure.get(directory) ?? []), path])
  }
  return <div className="detection-report">
    <div className="detected-head"><div><strong>Detected technologies</strong>
      <p className="muted">{report.monorepo ? `Multiple application roots · ${report.services.length} services` : `${report.services.length} detected services`}</p></div>
      <span className="tag state-good">Pinned commit</span></div>
    <div className="technology-tags">{report.languages.length ? [...new Set([
      ...report.languages, ...report.services.flatMap(service => service.technologies ?? []),
    ])].map(technology => <span className="tag" key={technology}>{technology}</span>) :
      <span className="muted">No supported language markers found in this root.</span>}</div>
    {report.coverage_limited && <div className="warning-block"><p>Some entries exceeded the bounded inspection limits.</p></div>}
    <ul className="service-list">{report.services.map(service => <li key={service.evidence}>
      <span className="project-icon"><FileCode2 size={17} /></span>
      <div><strong>{service.framework}</strong><small>{service.root} · {service.manager || 'No package manager detected'}</small>
        <code>{service.evidence}</code></div>
      <span className="tag">{service.language}</span>
    </li>)}</ul>
    <details className="structure-details">
      <summary><FolderTree size={17} /> Repository structure <span className="tag">{report.files.length} entries</span></summary>
      {!structure.size && <p className="muted field-hint">No inspected source or configuration files in this root.</p>}
      {Array.from(structure).map(([directory, files]) => <details key={directory}>
        <summary>{directory} <span className="muted">{files?.length}</span></summary>
        <ul>{files?.map(path => <li key={path}><code>{path.split('/').at(-1)}</code></li>)}</ul>
      </details>)}
    </details>
    {(report.compose_files.length + report.dockerfiles.length + report.workflows.length > 0) && <dl className="detected-config">
      {([['Dockerfiles', report.dockerfiles], ['Compose', report.compose_files], ['CI workflows', report.workflows]] as const)
        .map(([label, items]) => items.length > 0 && <div key={label}><dt>{label}</dt><dd>{items.map(path => <code key={path}>{path}</code>)}</dd></div>)}
    </dl>}
    <p className="muted field-hint">Evidence shows detected files and technologies. Commands, runtime settings, and ports are suggestions you can edit.</p>
  </div>
}

const buildFields = [
  ['project_name', 'Project name'], ['framework', 'Framework preset'], ['root', 'Application root'],
  ['runtime_version', 'Runtime version'], ['install', 'Install command'], ['build', 'Build command'],
  ['test', 'Test command'], ['start', 'Start command'], ['output_directory', 'Output directory'],
  ['dockerfile', 'Dockerfile path'],
] as const

function buildSuggestion(draft: Draft, service?: Service): Build {
  return {
    project_name: draft.project_name, framework: service?.framework ?? '', root: service?.root ?? draft.repository?.root ?? '.',
    runtime_version: service?.runtime ?? '', install: service?.commands.install ?? '', build: service?.commands.build ?? '',
    test: service?.commands.test ?? '', start: service?.commands.start ?? '', output_directory: service?.output_directory ?? '',
    port: service?.port ?? null, dockerfile: service?.dockerfile ?? '', timeout_seconds: 600,
  }
}

export function BuildForm({ draft, onSave, onBack, busy, error }: {
  draft: Draft; onSave: (configuration: Build) => void; onBack?: () => void; busy: boolean; error: unknown
}) {
  const services = draft.detection?.services ?? []
  const [selected, setSelected] = useState(draft.build ? '' : services[0]?.evidence ?? '')
  const [values, setValues] = useState<Build>(draft.build ?? buildSuggestion(draft, services[0]))
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onSave(values)
  }
  return <form className="stack-form" onSubmit={submit}>
    <details className="structure-details"><summary><FileCode2 size={16} /> Review detection evidence</summary>
      {draft.detection && <DetectionPanel report={draft.detection} />}
    </details>
    {services.length > 0 && <label>Detected application
      <select value={selected} onChange={event => {
        setSelected(event.target.value)
        const service = services.find(item => item.evidence === event.target.value)
        if (service) setValues(current => ({ ...buildSuggestion(draft, service), project_name: current.project_name }))
      }}>
        <option value="">Custom configuration</option>
        {services.map(item => <option key={item.evidence} value={item.evidence}>{item.framework} · {item.root}</option>)}
      </select>
    </label>}
    <div className="field-grid">
      {buildFields.map(([key, title]) => <label key={key}>{title}<input value={values[key]}
        required={key === 'project_name' || key === 'root'} maxLength={key === 'project_name' ? 100 : key === 'install' || key === 'build' || key === 'test' || key === 'start' ? 500 : 250}
        className={['install', 'build', 'test', 'start', 'root', 'dockerfile', 'output_directory'].includes(key) ? 'monospace-input' : undefined}
        onChange={event => setValues(current => ({ ...current, [key]: event.target.value }))} /></label>)}
      <label>Application port<input type="number" min={1} max={65535} value={values.port ?? ''}
        onChange={event => setValues(current => ({ ...current, port: event.target.value ? Number(event.target.value) : null }))} /></label>
      <label>Build timeout (seconds)<input type="number" min={30} max={3600} required value={values.timeout_seconds || ''}
        onChange={event => setValues(current => ({ ...current, timeout_seconds: Number(event.target.value) }))} /></label>
    </div>
    <p className="muted field-hint">Use variable names in commands. Put sensitive values in the next step.</p>
    {error != null && <Failure error={error} />}
    <div className="form-actions">{onBack && <Button type="button" variant="outline" disabled={busy} onClick={onBack}><ArrowLeft size={15} /> Back</Button>}
      <Button disabled={busy}>{busy ? 'Saving…' : 'Save and continue'}<ArrowRight size={16} /></Button></div>
  </form>
}

export function RepositoryBadge({ draft }: { draft: Draft }) {
  if (!draft.repository) return <span className="tag">Awaiting repository</span>
  return <span className="tag"><ProviderIcon provider={draft.repository.provider} size={14} />{draft.repository.provider === 'fixture' ? 'Synthetic example' : providers[draft.repository.provider]}</span>
}
