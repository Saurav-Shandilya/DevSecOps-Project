import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Download, FileSearch, Package, ShieldAlert, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { InvestigateButton } from '@/agents/panels'
import { FindingReview, RelatedRemediation } from '@/remediation/panels'
import './styles.css'

export const severities = ['critical', 'high', 'medium', 'low', 'info', 'unknown'] as const
export const scanners = ['semgrep', 'bandit', 'gosec', 'gitleaks', 'trivy', 'grype', 'hadolint', 'syft',
  'trivy-image', 'grype-image', 'zap', 'snyk']
type Severity = typeof severities[number]
type Tab = 'findings' | 'reports' | 'dependencies' | 'secrets' | 'sbom' | 'policy'

export interface SecurityOverview {
  severity: Record<Severity, number>; reports: Record<string, number>; categories: Record<string, number>; total: number
}
interface Finding {
  id: string
  project_id: string
  project_name?: string
  scanner: string
  rule: string
  category: string
  severity: Severity
  file: string
  line: number | null
  cwe: string[]
  advisories: string[]
  package: string
  installed: string
  fixed: string
  remediation: string
  disposition?: string
  triage_state: 'open' | 'in_review'
  assignee_id: string | null
  first_seen_at: string
  last_seen_at: string
  observations?: { report_id: string; run_id: string; scanner: string; commit_sha: string; created_at: string }[]
}
interface Report {
  id: string
  name: string
  project_id: string
  project_name?: string
  run_id: string
  scanner: string
  status: 'completed' | 'incomplete' | 'unavailable' | 'failed'
  version: string
  ruleset: string
  image_digest: string
  subject_digest: string
  report_digest: string
  database_updated_at: string | null
  commit_sha: string
  detail: string | null
  counts: Record<string, number>
  component_count: number
  created_at: string
  components?: { name: string; version: string; purl: string; type: string }[]
  findings?: Finding[]
}
type Page<T> = { items: T[]; next_cursor: string | null }

export function useSecurityOverview() {
  const { workspace } = useWorkspace()
  return useQuery({ queryKey: ['security-overview', workspace.id],
    queryFn: () => request<SecurityOverview>(scope(workspace.id) + '/security/overview') })
}

function Pill({ label }: { label: string }) {
  return <span className="security-pill" data-level={label}>{label.replaceAll('_', ' ')}</span>
}

function ReportRows({ items }: { items: Report[] }) {
  const { workspace } = useWorkspace()
  const root = workspaceUrl(workspace.id, '/security')
  if (!items.length) return <Empty icon={FileSearch} title="No scanner reports yet"
    detail="Run a project pipeline with selected scanners. Completed, incomplete, and unavailable results appear here." />
  return <div className="security-records">{items.map(item => <div key={item.id} className="security-row security-report-row">
    <div><Link className="section-link" to={root + '?tab=reports&report=' + item.id}>{item.name}</Link>
      <small>{item.project_name ?? 'Current project'} · {dateLabel(item.created_at)}</small></div>
    <div><Pill label={item.status} /><small>{item.detail ?? (item.version ? `Version ${item.version}` : 'Version unavailable')}</small></div>
    <div>{item.scanner === 'syft' ? `${item.component_count} components` :
      `${Object.values(item.counts).reduce((total, number) => total + number, 0)} findings`}</div>
    <Button size="small" variant="outline" asChild><a download href={'/api/v1' + scope(workspace.id) + '/security/reports/' + item.id + '/download'}>
      <Download size={14} /> JSON</a></Button>
  </div>)}</div>
}

export function ExecutionSecurity({ path }: { path: string }) {
  const query = useQuery({ queryKey: ['execution-security', path], queryFn: () => request<Page<Report>>(path + '/security') })
  if (query.isPending) return <Skeleton />
  if (query.error) return <Failure error={query.error} retry={() => void query.refetch()} />
  return <ReportRows items={query.data?.items ?? []} />
}

function FindingDetails({ id }: { id: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const base = scope(workspace.id)
  const key = ['security-finding', workspace.id, id]
  const query = useQuery({ queryKey: key, queryFn: () => request<Finding>(base + '/security/findings/' + id) })
  const review = useMutation({
    mutationFn: () => request<Finding>(base + '/projects/' + query.data?.project_id + '/security/findings/' + id + '/review',
      { method: 'POST', csrf: user.csrf_token }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: key })
      void client.invalidateQueries({ queryKey: ['security-findings', workspace.id] })
    },
  })
  if (query.isPending) return <Skeleton />
  if (query.error || !query.data) return <Failure error={query.error} />
  const item = query.data
  return <section className="panel security-detail" aria-label="Finding details">
    <header className="panel-header"><div><h2>{item.rule}</h2><p>{item.scanner} · {item.category}</p></div><Pill label={item.severity} /></header>
    <div className="panel-form security-detail-body">
      <p>{item.remediation}</p>
      <dl><dt>Location</dt><dd>{item.file ? <code>{item.file}{item.line ? ':' + item.line : ''}</code> : 'Unavailable'}</dd>
        <dt>Identifiers</dt><dd>{[...item.advisories, ...item.cwe].join(', ') || 'Unavailable'}</dd>
        <dt>Installed version</dt><dd>{item.package ? item.package + ' ' + item.installed : 'Not a dependency finding'}</dd>
        <dt>Fixed version</dt><dd>{item.fixed || 'Unavailable from scanner'}</dd>
        <dt>Review state</dt><dd>{item.triage_state.replaceAll('_', ' ')}</dd></dl>
      {builder(workspace.role) && item.assignee_id !== user.id && <Button size="small" variant="outline" disabled={review.isPending}
        onClick={() => review.mutate()}>Assign to me for review</Button>}
      {review.error && <Failure error={review.error} />}
      <InvestigateButton projectId={item.project_id} findingId={item.id} runId={item.observations?.[0]?.run_id} />
      <RelatedRemediation project={item.project_id} finding={item.id} />
      <FindingReview project={item.project_id} finding={item.id} />
      <h3>Recorded observations</h3>
      {item.observations?.map(observation => <div key={observation.report_id} className="security-observation">
        <Link className="section-link" to={workspaceUrl(workspace.id, '/security?tab=reports&report=' + observation.report_id)}>
          {observation.scanner} report <ArrowRight size={13} /></Link>
        <small><code>{observation.commit_sha.slice(0, 12)}</code> · {dateLabel(observation.created_at)}</small></div>)}
    </div>
  </section>
}

function ReportDetails({ id }: { id: string }) {
  const { workspace } = useWorkspace()
  const base = scope(workspace.id) + '/security/reports/' + id
  const query = useQuery({ queryKey: ['security-report', workspace.id, id], queryFn: () => request<Report>(base) })
  if (query.isPending) return <Skeleton />
  if (query.error || !query.data) return <Failure error={query.error} />
  const report = query.data
  return <section className="panel">
    <header className="panel-header"><div><h2>{report.name} report</h2><p>{dateLabel(report.created_at)} · <code>{report.commit_sha.slice(0, 12)}</code></p></div>
      <Button size="small" variant="outline" asChild><a href={'/api/v1' + base + '/download'} download><Download size={15} /> Download JSON</a></Button></header>
    <div className="panel-form security-detail-body">
      <Pill label={report.status} />{report.detail && <p>{report.detail}</p>}
      <dl><dt>Scanner version</dt><dd>{report.version || 'Unavailable'}</dd>
        <dt>Ruleset</dt><dd><code>{report.ruleset || 'Unavailable'}</code></dd>
        <dt>Database updated</dt><dd>{report.database_updated_at ? dateLabel(report.database_updated_at) : 'No database timestamp'}</dd>
        <dt>Input report SHA-256</dt><dd><code>{report.report_digest}</code></dd>
        <dt>Scanner image</dt><dd><code>{report.image_digest || 'Unavailable'}</code></dd>
        {report.subject_digest && <><dt>Scan subject digest</dt><dd><code>{report.subject_digest}</code></dd></>}</dl>
      <Link className="section-link" to={workspaceUrl(workspace.id, `/projects/${report.project_id}/executions/${report.run_id}`)}>
        Open execution <ArrowRight size={14} /></Link>
      {!!report.findings?.length && <div className="security-records">{report.findings.slice(0, 40).map(item =>
        <div className="security-row" key={item.id}><Link className="section-link"
          to={workspaceUrl(workspace.id, '/security?finding=' + item.id)}>{item.rule}</Link>
          <Pill label={item.severity} /><span>{item.package || item.file}</span></div>)}</div>}
      {!!report.components?.length && <div className="security-records" aria-label="SBOM components">
        {report.components.slice(0, 50).map((item, index) => <div className="security-row" key={item.name + index}>
          <strong>{item.name}</strong><code>{item.version}</code><small>{item.purl || item.type}</small></div>)}</div>}
    </div>
  </section>
}

interface Controls {
  revision: number; required_scanners: string[]; severity_threshold: Severity | null
  require_source_security: boolean; require_container_security: boolean
}

function WorkspacePolicy() {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const path = scope(workspace.id) + '/security/policy'
  const key = ['workspace-security-policy', workspace.id]
  const query = useQuery({ queryKey: key, queryFn: () => request<Controls>(path) })
  const [draft, setDraft] = useState<Controls>()
  const current = draft ?? query.data
  const save = useMutation({
    mutationFn: (policy: Controls) => request<Controls>(path, { method: 'PUT', csrf: user.csrf_token, body: policy }),
    onSuccess: result => { client.setQueryData(key, result); setDraft(undefined); void client.invalidateQueries() },
  })
  if (query.error) return <Failure error={query.error} />
  if (!current) return <Skeleton />
  return <form className="panel-form security-detail-body" onSubmit={event => { event.preventDefault(); save.mutate(current) }}>
    <h2>Workspace security policy</h2>
    <p className="muted">All project pipelines inherit these minimum requirements. Unavailable required checks block packaging.</p>
    <fieldset disabled={!manager(workspace.role) || save.isPending} className="security-policy-controls">
      <label className="checkbox-field"><input type="checkbox" checked={current.require_source_security}
        onChange={event => setDraft({ ...current, require_source_security: event.target.checked })} /> Require source scanning</label>
      <label className="checkbox-field"><input type="checkbox" checked={current.require_container_security}
        onChange={event => setDraft({ ...current, require_container_security: event.target.checked })} /> Require image vulnerability coverage</label>
      <label>Severity threshold<select value={current.severity_threshold ?? ''} onChange={event => setDraft({
        ...current, severity_threshold: (event.target.value || null) as Severity | null,
      })}><option value="">Record findings only</option>{severities.slice(0, 4).map(level =>
        <option value={level} key={level}>{level} or higher</option>)}</select></label>
      <fieldset><legend>Required scanners</legend><div className="security-scanner-checks">
        {scanners.map(scanner => <label key={scanner} className="checkbox-field"><input type="checkbox"
          checked={current.required_scanners.includes(scanner)} onChange={event => setDraft({
            ...current, required_scanners: event.target.checked ? [...current.required_scanners, scanner] :
              current.required_scanners.filter(item => item !== scanner),
          })} />{scanner}</label>)}
      </div></fieldset>
    </fieldset>
    {save.error && <Failure error={save.error} />}
    {save.isSuccess && !draft && <small role="status">Workspace policy saved.</small>}
    {manager(workspace.role) && <div className="form-actions"><Button disabled={!draft || save.isPending}>Save workspace policy</Button></div>}
  </form>
}

const tabs: { id: Tab; title: string }[] = [
  { id: 'findings', title: 'Findings' }, { id: 'reports', title: 'Scan reports' },
  { id: 'dependencies', title: 'Dependencies' }, { id: 'secrets', title: 'Secrets' }, { id: 'sbom', title: 'SBOM' },
  { id: 'policy', title: 'Policy' },
]

export function SecurityCenter() {
  const { workspace } = useWorkspace()
  const [params, navigate] = useSearchParams()
  const tab = tabs.find(item => item.id === params.get('tab'))?.id ?? 'findings'
  const activeFinding = params.get('finding')
  const activeReport = params.get('report')
  const project = params.get('project')
  const [search, setSearch] = useState('')
  const [queryTerm, setQuery] = useState('')
  const [severity, setSeverity] = useState('')
  const [disposition, setDisposition] = useState('')
  const [scanner, setScanner] = useState('')
  const [cursor, setCursor] = useState('')
  const [sort, setSort] = useState('recent')
  const category = tab === 'dependencies' ? 'dependency' : tab === 'secrets' ? 'secret' : ''
  const reports = tab === 'reports' || tab === 'sbom'
  const base = scope(workspace.id) + '/security'
  const filters = new URLSearchParams()
  if (project) filters.set('project_id', project)
  if (cursor) filters.set('before', cursor)
  if (reports && tab === 'sbom') filters.set('scanner', 'syft')
  else if (scanner) filters.set('scanner', scanner)
  if (!reports) {
    filters.set('sort', sort)
    if (queryTerm) filters.set('q', queryTerm)
    if (severity) filters.set('severity', severity)
    if (disposition) filters.set('disposition', disposition)
    if (category) filters.set('category', category)
  }
  const overview = useQuery({ queryKey: ['security-overview', workspace.id, project],
    queryFn: () => request<SecurityOverview>(base + '/overview' + (project ? '?project_id=' + project : '')) })
  const reportList = useQuery({ queryKey: ['security-reports', workspace.id, filters.toString()], enabled: reports && !activeReport,
    queryFn: () => request<Page<Report>>(base + '/reports?' + filters) })
  const findingList = useQuery({ queryKey: ['security-findings', workspace.id, filters.toString()], enabled: tab !== 'policy' && !reports && !activeFinding,
    queryFn: () => request<Page<Finding>>(base + '/findings?' + filters) })
  function linkFor(next: Record<string, string>) {
    return { ...(project ? { project } : {}), ...next }
  }
  function switchTab(id: Tab) {
    setCursor(''); setScanner(''); setSeverity(''); setDisposition(''); setSearch(''); setQuery('')
    navigate(linkFor({ tab: id }))
  }
  const next = reports ? reportList.data?.next_cursor : findingList.data?.next_cursor
  return <>
    <PageHeading title="Security Center" description="Recorded scanner coverage, findings, and component inventories."
      actions={<Button variant="outline" asChild><Link to={workspaceUrl(workspace.id, '/pipelines')}><ShieldCheck size={15} /> View pipelines</Link></Button>} />
    {overview.isPending && <Skeleton />}
    {overview.error && <Failure error={overview.error} />}
    {overview.data && <section className="measurements security-metrics" aria-label="Security findings by severity">
      {severities.slice(0, 4).map(level => <button className="metric" key={level} type="button" onClick={() => {
        switchTab('findings'); setSeverity(level)
      }}><div><ShieldAlert size={15} /><span>{level}</span></div><strong>{overview.data.severity[level]}</strong>
        <small>Distinct findings</small></button>)}
    </section>}
    <section className="panel security-surface">
      <nav className="pipeline-tabs" role="tablist" aria-label="Security views">{tabs.map(item => <button key={item.id} type="button"
        role="tab" aria-selected={tab === item.id} onClick={() => switchTab(item.id)}>{item.title}</button>)}</nav>
      {tab === 'policy' ? <WorkspacePolicy /> : activeFinding ? <FindingDetails id={activeFinding} /> : activeReport ? <ReportDetails id={activeReport} /> : <>
        <form className="pipeline-toolbar" onSubmit={event => { event.preventDefault(); setCursor(''); setQuery(search) }}>
          <div className="pipeline-filters">
            {!reports && <><input aria-label="Search findings" placeholder="Search rule, package, or file" value={search}
              maxLength={100} onChange={event => setSearch(event.target.value)} />
              <Button size="small" variant="outline">Search</Button>
              <select aria-label="Severity" value={severity} onChange={event => { setSeverity(event.target.value); setCursor('') }}>
                <option value="">All severities</option>{severities.map(level => <option key={level}>{level}</option>)}
              </select>
              <select aria-label="Finding disposition" value={disposition}
                onChange={event => { setDisposition(event.target.value); setCursor('') }}>
                <option value="">All dispositions</option><option value="open">Open</option>
                <option value="verified_resolution">Verified resolution</option><option value="false_positive">False positive</option>
                <option value="risk_acceptance">Risk accepted</option><option value="temporary_suppression">Temporarily suppressed</option>
                <option value="reopen">Reopened</option>
              </select>
              <select aria-label="Sort findings" value={sort} onChange={event => { setSort(event.target.value); setCursor('') }}>
                <option value="recent">Most recent</option><option value="severity">Highest severity</option></select></>}
            {tab !== 'sbom' && <select aria-label="Scanner" value={scanner} onChange={event => { setScanner(event.target.value); setCursor('') }}>
              <option value="">All scanners</option>{scanners.map(id => <option key={id}>{id}</option>)}</select>}
          </div>
          {overview.data && <small className="muted">{overview.data.reports.completed ?? 0} completed reports</small>}
        </form>
        {reports ? <>{reportList.isPending && <Skeleton />}{reportList.error && <Failure error={reportList.error} />}
          {reportList.data && <ReportRows items={reportList.data.items} />}</> : <>
          {findingList.isPending && <Skeleton />}{findingList.error && <Failure error={findingList.error} />}
          {findingList.data?.items.length ? <div className="security-records">{findingList.data.items.map(item =>
            <div className="security-row" key={item.id}><div><Link className="section-link"
              to={'?' + new URLSearchParams(linkFor({ tab, finding: item.id }))}>{item.rule}</Link>
              <small>{item.package || item.file || item.category}{item.installed ? ' · ' + item.installed : ''}</small></div>
              <Pill label={item.severity} /><div><span>{item.project_name}</span><small>{item.scanner}</small></div>
              <span>{(item.disposition && item.disposition !== 'open' ? item.disposition : item.triage_state)
                .replaceAll('_', ' ')}</span></div>)}</div>
            : findingList.isSuccess && <Empty icon={category === 'dependency' ? Package : ShieldCheck} title="No findings match"
              detail="Scan a project or change your filters to view recorded findings." />}
        </>}
        {(next || cursor) && <div className="pipeline-toolbar">
          <Button size="small" variant="outline" disabled={!cursor} onClick={() => setCursor('')}>First page</Button>
          <Button size="small" variant="outline" disabled={!next} onClick={() => setCursor(next ?? '')}>Next page</Button>
        </div>}
      </>}
    </section>
  </>
}
