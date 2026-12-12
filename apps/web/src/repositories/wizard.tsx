import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, FileCode2, FolderTree, GitBranch, KeyRound, ScanLine, ShieldCheck, Wrench } from 'lucide-react'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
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

function mapBackendStep(backendStep?: number, hasBuild?: boolean): number {
  if (!backendStep || backendStep <= 1) return 1
  if (hasBuild || backendStep >= 4) return backendStep >= 5 ? 3 : 3
  return 2
}

function scannerHints(report: Detection): string[] {
  const langs = new Set([
    ...report.languages.map(l => l.toLowerCase()),
    ...report.services.map(s => s.language.toLowerCase()),
  ])
  const recommended = ['Semgrep (SAST)', 'Gitleaks (Secrets)', 'Trivy (Dependencies & Config)', 'Syft (SBOM)']
  if (langs.has('python')) recommended.push('Bandit (Python Security)')
  if (langs.has('go')) recommended.push('Gosec (Go Security)')
  if (report.dockerfiles.length > 0) recommended.push('Hadolint (Dockerfile)', 'Grype & Trivy Container', 'OWASP ZAP (Preview DAST)')
  return recommended
}

export function RepositoryWizard() {
  const { projectId } = useParams()
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const [parameters, setParameters] = useSearchParams()
  const [createRecord, setCreateRecord] = useState(false)
  const [fixture, setFixture] = useState('')
  const [configSection, setConfigSection] = useState<'build' | 'variables'>(
    parameters.get('section') === 'variables' ? 'variables' : 'build',
  )
  const detectAttempted = useRef<string>('')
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
  const max = draft?.build || (draft?.step ?? 1) >= 4 ? 4 : draft && draft.step >= 2 ? 2 : 1
  const rawStep = Number(parameters.get('step') || 0)
  const normalizedParam = rawStep >= 8 ? 4 : rawStep >= 5 ? 3 : rawStep >= 2 && rawStep <= 4 ? 2 : rawStep
  const defaultUiStep = draft ? mapBackendStep(draft.step, Boolean(draft.build)) : 1
  const step = parameters.has('step') && normalizedParam >= 1 && normalizedParam <= max ? normalizedParam : defaultUiStep
  const editable = builder(workspace.role)
  const save = useMutation({
    mutationFn: ({ path, method, body }: { path: string; method: string; body: object; after?: 'variables' | 'pipeline' | 'stay' }) =>
      request<Draft>(path, { method, csrf: user.csrf_token, body }),
    onSuccess: (result, action) => {
      client.setQueryData(['onboarding', workspace.id, result.project_id], result)
      for (const domain of ['projects', 'workspace-repositories', 'overview', 'project', 'audit']) {
        void client.invalidateQueries({ queryKey: [domain, workspace.id] })
      }
      if (!projectId) {
        navigate(projectUrl + '/' + result.project_id + '/onboarding?step=2')
      } else if (action.after === 'variables') {
        setConfigSection('variables')
        setParameters({ step: '2', section: 'variables' })
      } else if (action.after === 'pipeline') {
        setParameters({ step: '3' })
      } else if (action.after === 'stay') {
        setParameters({ step: '2' })
      } else if (action.path.endsWith('/detect')) {
        setParameters({ step: '2' })
      } else {
        setParameters({ step: String(mapBackendStep(result.step, Boolean(result.build))) })
      }
    },
  })

  useEffect(() => {
    if (projectId && draft && step === 2 && draft.repository && !draft.detection && !save.isPending) {
      const marker = `${draft.project_id}:${draft.repository.commit_sha}:${draft.revision}`
      if (detectAttempted.current !== marker) {
        detectAttempted.current = marker
        save.mutate({ path: base + '/onboarding/detect', method: 'POST', body: { revision: draft.revision }, after: 'stay' })
      }
    }
  }, [projectId, draft, step, base, save])

  function go(number: number, section?: 'build' | 'variables') {
    save.reset()
    if (section) setConfigSection(section)
    setParameters(section ? { step: String(number), section } : { step: String(number) })
  }
  if (projectId && query.isPending) return <Skeleton />
  if (query.isError) return <Failure error={query.error} retry={() => void query.refetch()} />
  if (!editable) return <Empty icon={GitBranch} title="Project onboarding requires write access"
    detail="Ask a workspace owner or developer to configure this project." />
  if (draft?.archived_at) return <Empty icon={GitBranch} title="Project is archived"
    detail="Restore the project from its settings before resuming onboarding."
    action={<Button asChild variant="outline"><Link to={projectUrl + '/' + draft.project_id}>Project details</Link></Button>} />
  const metadata = draft?.repository
  return <>
    <PageHeading title="Import & deploy" description="Select repository, configure project, customize pipeline graph, and launch."
      actions={projectId ? <Button asChild variant="outline"><Link to={projectUrl + '/' + projectId}><ArrowLeft size={15} /> Project details</Link></Button>
        : <Button variant="outline" onClick={() => setCreateRecord(true)}>Create project record</Button>} />
    <div className="wizard-layout">
      <section className="panel wizard-progress" aria-label="Project onboarding progress">
        <header className="panel-header"><div><h2>Onboarding</h2><p>{draft?.project_name ?? 'New project'}</p></div></header>
        <ol className="onboarding-list">
          {onboarding.map((item, index) => {
            const number = index + 1
            const available = number <= max
            const done = number < max || (number === 1 && Boolean(draft?.repository)) || (number === 2 && Boolean(draft?.build))
            return <li key={item.title} data-current={number === step || undefined}>
              <span className="step-number">{done && number !== step ? <Check size={16} /> : String(number).padStart(2, '0')}</span>
              <div>{available ? <button type="button" aria-current={number === step ? 'step' : undefined}
                disabled={save.isPending} onClick={() => go(number)}>{item.title}</button> : <strong>{item.title}</strong>}
              <small>{number === step ? 'In progress' : done ? 'Ready' : 'Upcoming'}</small></div>
            </li>
          })}
        </ol>
      </section>
      <div className="wizard-main">
        {metadata && <div className="wizard-repo-context"><ProviderIcon provider={metadata.provider} />
          <strong>{metadata.full_name}</strong><span className="tag">{metadata.branch}</span><code title={metadata.commit_sha}>{metadata.commit_sha.slice(0, 12)}</code>
        </div>}
        {step === 1 && <section className="panel">
          <header className="panel-header"><div><h2>1. Select Repository</h2><p>Connect GitHub or GitLab or pick an authorized repository. AI provider setup is optional and never blocks onboarding.</p></div></header>
          {metadata?.provider === 'fixture' ? <Empty title="Synthetic repository" detail="This demonstration uses a pinned, bundled Git commit."
            action={<Button onClick={() => go(2)}>Configure Project<ArrowRight size={16} /></Button>} /> : <div className="panel-form"><RepositoryChoice initial={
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
        {step === 2 && draft && <div className="pipeline-stack">
          <section className="panel">
            <header className="panel-header"><div><h2>2. Configure Project</h2><p>Automatic detection identifies languages, build/test commands, Dockerfiles, and recommended security scanners.</p></div>
              <div className="pipeline-filters">
                <Button size="small" variant={configSection === 'build' ? 'default' : 'outline'} onClick={() => setConfigSection('build')}>
                  <Wrench size={14} /> Detection & Build</Button>
                <Button size="small" variant={configSection === 'variables' ? 'default' : 'outline'} onClick={() => setConfigSection('variables')}>
                  <KeyRound size={14} /> Variables & Secrets</Button>
                <Button size="small" variant="outline" disabled={save.isPending} onClick={() => save.mutate({
                  path: base + '/onboarding/detect', method: 'POST', body: { revision: draft.revision }, after: 'stay',
                })}><ScanLine size={14} /> Re-detect</Button>
              </div>
            </header>
            {save.isPending && !draft.detection ? <div className="panel-form"><Skeleton /><p className="muted">Analyzing repository manifests and recommending scanners at {draft.repository?.commit_sha.slice(0, 12)}…</p></div> : null}
            {save.isError && <div className="panel-form"><Failure error={save.error} retry={() => save.mutate({
              path: base + '/onboarding/detect', method: 'POST', body: { revision: draft.revision }, after: 'stay',
            })} /></div>}
            {configSection === 'build' && draft.detection && <div className="panel-form pipeline-stack">
              <DetectionPanel report={draft.detection} />
              <div className="pipeline-review-grid">
                <div><small>Recommended scanners</small><div className="technology-tags" style={{ marginTop: 6 }}>
                  {scannerHints(draft.detection).map(item => <span className="tag" key={item}><ShieldCheck size={12} /> {item}</span>)}
                </div></div>
              </div>
              <BuildForm key={draft.revision} draft={draft} onBack={() => go(1)}
                busy={save.isPending} error={save.error} onSave={configuration => save.mutate({
                  path: base + '/onboarding/build', method: 'PUT', body: { configuration, revision: draft.revision }, after: 'variables',
                })} />
            </div>}
            {configSection === 'variables' && <div className="panel-form pipeline-stack">
              <EnvironmentsPanel draft={draft} onPublished={() => go(3)} />
              <div className="form-actions">
                <Button type="button" variant="outline" onClick={() => setConfigSection('build')}><ArrowLeft size={15} /> Build settings</Button>
                {draft.build && <Button type="button" onClick={() => go(3)}>Continue to Generate Pipeline<ArrowRight size={16} /></Button>}
              </div>
            </div>}
          </section>
        </div>}
        {step === 3 && draft && <div className="pipeline-stack">
          <section className="panel pipeline-toolbar"><div><h2>3. Generate Pipeline</h2>
            <small className="muted">Drag components from the Stage Library, connect dependencies, inspect GitHub Actions YAML, and save a validated version.</small></div>
            <div className="pipeline-filters">
              <Button size="small" variant="outline" onClick={() => go(2)}><ArrowLeft size={14} /> Project settings</Button>
              <Button size="small" onClick={() => go(4)}>Review & Launch<ArrowRight size={15} /></Button>
            </div>
          </section>
          <Suspense fallback={<Skeleton />}><PipelineBuilder draft={draft} /></Suspense>
          <details className="panel pipeline-fixtures"><summary>Execution policy & security thresholds</summary>
            <div style={{ marginTop: 12 }}><Suspense fallback={<Skeleton />}><PipelinePolicy draft={draft} /></Suspense></div>
          </details>
          <details className="panel pipeline-fixtures"><summary>Deployment targets & protection boundaries</summary>
            <div style={{ marginTop: 12 }}><Suspense fallback={<Skeleton />}><TargetSetup project={draft.project_id} /></Suspense></div>
          </details>
          <div className="form-actions">
            <Button variant="outline" onClick={() => go(2)}><ArrowLeft size={15} /> Back to Configure Project</Button>
            <Button onClick={() => go(4)}>Review & Launch<ArrowRight size={16} /></Button>
          </div>
        </div>}
        {step === 4 && draft && <Suspense fallback={<Skeleton />}><PipelineReview draft={draft} onEditPipeline={() => go(3)} /></Suspense>}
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
