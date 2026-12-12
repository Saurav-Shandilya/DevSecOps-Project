import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowUpRight, Download, GitBranch, Package, ShieldAlert, Sparkles, Terminal, Workflow } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { projectPath, type Draft, type Items } from '@/repositories/types'
import { PipelineFlow, StatusPill, type NodeMetrics } from './flow'
import { elapsed, terminal, type ExecutionCompare, type ExecutionEvent, type LogItem, type Results, type Run } from './types'
import './styles.css'
import { ExecutionSecurity } from '@/scanning/security'
import { InvestigateButton, RunAiAnalysis } from '@/agents/panels'
import { aiPath, detailUrl, label as aiLabel, type Investigation } from '@/agents/data'
import { PackageRelease } from '@/delivery/workspace'

const tabs = ['Overview', 'Logs', 'Test results', 'Artifacts', 'Configuration', 'Execution events', 'Security', 'AI analysis', 'Compare'] as const
type Tab = typeof tabs[number]
type Stream = 'connecting' | 'live' | 'reconnecting' | 'closed'

function useExecutionEvents(path: string, run: Run | undefined) {
  const client = useQueryClient()
  const [events, setEvents] = useState<ExecutionEvent[]>([])
  const [stream, setStream] = useState<Stream>('connecting')
  const cursor = useRef(0)
  const ready = run !== undefined
  const finished = run !== undefined && terminal.has(run.status)
  useEffect(() => {
    if (!ready) return
    let channel: EventSource | undefined
    function disconnect() {
      channel?.close()
      channel = undefined
      setStream('reconnecting')
    }
    function connect() {
      if (channel) return
      channel = new EventSource('/api/v1' + path + '/stream?after=' + cursor.current)
      channel.onopen = () => setStream('live')
      channel.onerror = () => setStream('reconnecting')
      channel.addEventListener('access-ended', () => { setStream('closed'); channel?.close() })
      channel.onmessage = (message: MessageEvent<string>) => {
        const value = JSON.parse(message.data) as ExecutionEvent
        if (value.sequence <= cursor.current) return
        cursor.current = value.sequence
        setEvents(current => [...current.slice(-1199), value])
        if (value.kind === 'run.status' || value.kind === 'stage.status' || value.kind.startsWith('github.')) {
          void client.invalidateQueries({ queryKey: ['execution', path] })
        }
        if (value.kind === 'stage.scan') void client.invalidateQueries({ queryKey: ['execution-security', path] })
        if (value.kind === 'stage.tests' || value.kind === 'stage.artifact' || value.kind === 'run.status') {
          void client.invalidateQueries({ queryKey: ['execution-results', path] })
        }
      }
    }
    connect()
    window.addEventListener('offline', disconnect)
    window.addEventListener('online', connect)
    return () => {
      channel?.close()
      window.removeEventListener('offline', disconnect)
      window.removeEventListener('online', connect)
    }
  }, [ready, path, client])
  const history = useQuery({
    queryKey: ['event-history', path], enabled: finished,
    queryFn: () => request<{ items: ExecutionEvent[] }>(path + '/events?limit=100'),
  })
  return { events: [...new Map([...(history.data?.items ?? []), ...events].map(item => [item.sequence, item])).values()]
    .sort((a, b) => a.sequence - b.sequence), stream }
}

export function RunRows({ runs }: { runs: Run[] }) {
  const { workspace } = useWorkspace()
  return <div>{runs.map(run => <div className="pipeline-list-row" key={run.id}>
    <div><Link className="section-link" to={workspaceUrl(workspace.id, `/projects/${run.project_id}/executions/${run.id}`)}>
      {run.project_name ?? run.source.repository}</Link><small>{run.trigger} · {dateLabel(run.created_at)}</small></div>
    <div><strong>{run.source.branch}</strong><code>{run.source.commit_sha.slice(0, 12)}</code></div>
    <div><StatusPill status={run.status} /></div><span>{elapsed(run.started_at, run.completed_at)}</span>
  </div>)}</div>
}

export function WorkspacePipelines() {
  const { workspace } = useWorkspace()
  const [cursor, setCursor] = useState<string>()
  const query = useQuery({ queryKey: ['workspace-pipelines', workspace.id, cursor],
    queryFn: () => request<Items<Run>>(scope(workspace.id) + '/executions' + (cursor ? '?before=' + cursor : '')) })
  return <><PageHeading title="Pipelines" description="Track builds, tests, and artifacts across your workspace."
    actions={builder(workspace.role) && <Button asChild><Link to={workspaceUrl(workspace.id, '/import')}><GitBranch size={16} /> Import repository</Link></Button>} />
    <section className="panel"><header className="panel-header"><div><h2>Execution history</h2>
      <p>Runs are listed by creation time.</p></div></header>
      {query.isPending && <Skeleton />}
      {query.error && <Failure error={query.error} retry={() => void query.refetch()} />}
      {query.data?.items.length ? <RunRows runs={query.data.items} /> : query.isSuccess && <Empty icon={Workflow} title="No pipeline executions yet"
        detail="Open an imported project to generate a pipeline and run its approved build and test commands."
        action={<Button asChild variant="outline"><Link to={workspaceUrl(workspace.id, '/projects')}>Browse projects</Link></Button>} />}
      {(query.data?.next_cursor || cursor) && <div className="pipeline-toolbar">
        <Button variant="outline" disabled={!cursor} onClick={() => setCursor(undefined)}>Newest runs</Button>
        <Button variant="outline" disabled={!query.data?.next_cursor} onClick={() => setCursor(query.data?.next_cursor ?? undefined)}>Older runs</Button>
      </div>}
    </section>
  </>
}

function LiveLog({ path, run, events, stream, stage, select }: {
  path: string; run: Run; events: ExecutionEvent[]; stream: Stream; stage: string; select: (id: string) => void
}) {
  const terminalNode = useRef<HTMLDivElement>(null)
  const [search, setSearch] = useState('')
  const [level, setLevel] = useState('')
  const [scroll, setScroll] = useState(true)
  const [expanded, setExpanded] = useState(false)
  const [cursor, setCursor] = useState(0)
  const [older, setOlder] = useState<LogItem[]>([])
  const history = useQuery({ queryKey: ['execution-logs', path, cursor],
    queryFn: () => request<{ items: LogItem[]; next_cursor: number | null }>(path + '/logs?after=' + cursor) })
  const received: LogItem[] = events.filter(event => event.kind === 'stage.log').map(event => ({
    sequence: event.sequence, created_at: event.created_at, stage_id: String(event.data.stage_id),
    attempt_id: String(event.data.attempt_id), level: String(event.data.level), text: String(event.data.text),
  }))
  const lines = [...new Map([...older, ...(history.data?.items ?? []), ...received].map(item => [item.sequence, item])).values()]
    .filter(line => (!stage || line.stage_id === stage) && (!level || line.level === level) &&
      line.text.toLowerCase().includes(search.toLowerCase())).sort((a, b) => a.sequence - b.sequence)
  const count = lines.length
  useEffect(() => {
    if (scroll && terminalNode.current) terminalNode.current.scrollTop = terminalNode.current.scrollHeight
  }, [count, scroll])
  return <div className="pipeline-stack">
    <div className="pipeline-filters">
      <input aria-label="Search logs" placeholder="Search logs" value={search} onChange={event => setSearch(event.target.value)} />
      <select aria-label="Stage logs" value={stage} onChange={event => select(event.target.value)}>
        <option value="">All stages</option>{run.stages?.map(item => <option key={item.id} value={item.id}>
          {run.graph?.stages.find(spec => spec.id === item.key)?.name ?? item.key}</option>)}</select>
      <select aria-label="Log level" value={level} onChange={event => setLevel(event.target.value)}>
        <option value="">All levels</option><option value="info">Info</option><option value="error">Error</option></select>
      <Button size="small" variant="outline" onClick={() => setScroll(!scroll)}>{scroll ? 'Pause scrolling' : 'Resume scrolling'}</Button>
      <Button size="small" variant="outline" onClick={() => setExpanded(!expanded)}>{expanded ? 'Collapse terminal' : 'Expand terminal'}</Button>
      <Button asChild size="small" variant="outline"><a href={'/api/v1' + path + '/logs/download'} download><Download size={14} /> Logs</a></Button>
    </div>
    {history.error && <Failure error={history.error} />}
    <div ref={terminalNode} className="pipeline-terminal" data-expanded={expanded} tabIndex={0} aria-label="Execution logs">
      {lines.map(line => <p key={line.sequence} data-level={line.level}>
        <time dateTime={line.created_at}>{new Date(line.created_at).toLocaleTimeString()}</time>{line.text}</p>)}
      {lines.length === 0 && <p>{search || stage || level ? 'No log lines match these filters.'
        : run.github ? (run.github.logs_status === 'delayed' ? 'Delayed logs: GitHub Actions emits archived logs after job completion.'
          : run.github.logs_status === 'unavailable' ? 'Unavailable provider logs.'
          : 'No synchronized GitHub log lines yet.') : 'No log lines are available yet.'}</p>}
    </div>
    <div className="pipeline-toolbar"><small className="muted">Stream {stream} · {lines.length} visible lines</small>
      {history.data?.next_cursor && <Button size="small" variant="outline" onClick={() => {
        if (!history.data?.next_cursor) return
        setOlder([...older, ...history.data.items]); setCursor(history.data.next_cursor)
      }}>Load next log page</Button>}</div>
  </div>
}

export function ExecutionPage() {
  const { projectId = '', runId = '' } = useParams()
  return <ExecutionDetail key={runId} projectId={projectId} runId={runId} />
}

function ComparePane({ base, runId }: { base: string; runId: string }) {
  const [otherId, setOtherId] = useState('')
  const runs = useQuery({ queryKey: ['project-executions', base], queryFn: () => request<Items<Run>>(base + '/executions') })
  const candidates = runs.data?.items.filter(item => item.id !== runId) ?? []
  const targetId = otherId || candidates[0]?.id || ''
  const diff = useQuery({
    queryKey: ['execution-compare', base, runId, targetId],
    enabled: Boolean(targetId),
    queryFn: () => request<ExecutionCompare>(`${base}/executions/compare?base_id=${targetId}&target_id=${runId}`),
  })
  if (runs.isPending) return <Skeleton />
  if (!candidates.length) return <Empty title="No prior runs to compare" detail="Run this pipeline again to compare durations, stage outcomes, tests, and findings." />
  return <div className="pipeline-stack">
    <label>Compare against execution<select value={targetId} onChange={e => setOtherId(e.target.value)}>
      {candidates.map(item => <option key={item.id} value={item.id}>
        {item.id.slice(0, 8)} · {item.status} · {item.source.commit_sha.slice(0, 8)} · {dateLabel(item.created_at)}</option>)}
    </select></label>
    {diff.isPending && <Skeleton />}
    {diff.error && <Failure error={diff.error} />}
    {diff.data && <>
      <div className="pipeline-review-grid">
        <div><small>Baseline ({diff.data.base.id.slice(0, 8)})</small><StatusPill status={diff.data.base.status} />
          <p>{diff.data.base.passed} passed · {diff.data.base.failed} failed · {diff.data.base.findings} findings</p></div>
        <div><small>Current ({diff.data.target.id.slice(0, 8)})</small><StatusPill status={diff.data.target.status} />
          <p>{diff.data.target.passed} passed · {diff.data.target.failed} failed · {diff.data.target.findings} findings</p></div>
      </div>
      <div>{diff.data.stages.map(row => (
        <div className="pipeline-list-row" key={row.key}>
          <div><strong>{row.key}</strong></div>
          <div>{row.base_status ?? 'none'} → {row.target_status ?? 'none'}</div>
          <div>{row.delta_seconds != null ? `${row.delta_seconds >= 0 ? '+' : ''}${row.delta_seconds.toFixed(1)}s` : '—'}</div>
          <small>{row.target_seconds != null ? `${row.target_seconds.toFixed(1)}s` : '—'}</small>
        </div>
      ))}</div>
    </>}
  </div>
}

function ExecutionDetail({ projectId, runId }: { projectId: string; runId: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [parameters] = useSearchParams()
  const requestedTab = parameters.get('tab') as Tab | null
  const [tab, setTab] = useState<Tab>(requestedTab && tabs.includes(requestedTab) ? requestedTab : 'Overview')
  const [stage, setStage] = useState('')
  const base = projectPath(workspace.id, projectId)
  const path = base + '/executions/' + runId
  const project = useQuery({ queryKey: ['onboarding', workspace.id, projectId], queryFn: () => request<Draft>(base + '/onboarding') })
  const query = useQuery({
    queryKey: ['execution', path],
    queryFn: () => request<Run>(path),
    refetchInterval: res => res.state.data && !terminal.has(res.state.data.status) ? 8000 : false,
  })
  const run = query.data
  const stream = useExecutionEvents(path, run)
  const results = useQuery({ queryKey: ['execution-results', path], enabled: !!run,
    queryFn: () => request<Results>(path + '/results') })
  const security = useQuery({
    queryKey: ['execution-security', path], enabled: !!run,
    queryFn: () => request<{ items: { id: string; scanner: string; counts: Record<string, number>; status: string }[] }>(path + '/security'),
  })
  const investigations = useQuery({
    queryKey: ['ai', workspace.id, projectId, 'run', runId], enabled: !!run,
    queryFn: () => request<Items<Investigation>>(aiPath(workspace.id, projectId) + '/investigations?run_id=' + runId),
  })
  const action = useMutation({
    mutationFn: (kind: 'cancel' | 'retry' | 'rerun' | 'approve') => request<Run>(path + '/' + kind, {
      method: 'POST', csrf: user.csrf_token, body: { request_id: crypto.randomUUID() },
    }),
    onSuccess: item => {
      if (item.id !== runId) location.assign(workspaceUrl(workspace.id, `/projects/${projectId}/executions/${item.id}`))
      else void client.invalidateQueries({ queryKey: ['execution', path] })
    },
  })

  const metricsByStage = useMemo<Record<string, NodeMetrics>>(() => {
    const out: Record<string, NodeMetrics> = {}
    for (const s of run?.stages ?? []) {
      const stageTests = results.data?.tests.filter(t => t.stage_id === s.id) ?? []
      const stageArtifacts = results.data?.artifacts.filter(a => a.stage_id === s.id) ?? []
      const spec = run?.graph?.stages.find(g => g.id === s.key)
      const scanReport = spec?.scanner ? security.data?.items.find(r => r.scanner === spec.scanner) : undefined
      const findings = scanReport ? Object.values(scanReport.counts ?? {}).reduce((a, b) => a + b, 0) : 0
      out[s.id] = {
        tests: stageTests.length ? {
          passed: stageTests.reduce((a, b) => a + b.passed, 0),
          failed: stageTests.reduce((a, b) => a + b.failed, 0),
          skipped: stageTests.reduce((a, b) => a + b.skipped, 0),
        } : undefined,
        artifacts: stageArtifacts.length,
        findings,
      }
    }
    return out
  }, [run, results.data, security.data])

  if (query.error) return <Failure error={query.error} retry={() => void query.refetch()} />
  if (!run) return <Skeleton />
  const stages = run.stages ?? []
  const selected = stages.find(item => item.id === stage) ?? stages[0]
  const selectedSpec = run.graph?.stages.find(item => item.id === selected?.key)
  const selectedMetrics = selected ? metricsByStage[selected.id] : undefined
  const selectedJob = selectedSpec && run.github?.jobs ? run.github.jobs[selectedSpec.id] : undefined
  const ended = terminal.has(run.status)
  const actions = builder(workspace.role) && !project.data?.archived_at
  const latestInv = investigations.data?.items[0]
  const caps = run.capabilities

  return <>
    <PageHeading title={project.data?.project_name ?? run.source.repository}
      description={`Execution ${run.id.slice(0, 12)} · ${run.source.environment}`}
      actions={<div className="pipeline-heading-actions">
        <Button asChild size="small" variant="outline"><Link to={workspaceUrl(workspace.id, '/pipelines')}><ArrowLeft size={15} /> Runs</Link></Button>
        {run.github?.url && <Button asChild size="small" variant="outline"><a href={run.github.url} target="_blank" rel="noreferrer">
          Open in GitHub <ArrowUpRight size={14} /></a></Button>}
        {actions && (caps ? caps.cancel : !ended) && <Button size="small" variant="outline" onClick={() => action.mutate('cancel')} disabled={action.isPending}>Cancel execution</Button>}
        {actions && (caps ? caps.rerun : ended) && <Button size="small" variant="outline" onClick={() => action.mutate('rerun')} disabled={action.isPending}>Rerun workflow</Button>}
        {actions && (caps ? caps.retry_failed : ['failed', 'timed_out', 'blocked'].includes(run.status) && stages.some(item => item.attempt_count > 0)) &&
          <Button size="small" onClick={() => action.mutate('retry')} disabled={action.isPending}>
            {run.github ? 'Rerun failed jobs' : 'Retry failed stages'}</Button>}
        {manager(workspace.role) && run.status === 'waiting_for_approval' &&
          <Button size="small" onClick={() => action.mutate('approve')} disabled={action.isPending}>Approve execution</Button>}
      </div>} />
    <div className="pipeline-run-meta"><StatusPill status={run.status} /><span><GitBranch size={14} /> {run.source.branch}</span>
      <code title={run.source.commit_sha}>{run.source.commit_sha.slice(0, 12)}</code><span>{run.trigger}</span>
      <span>Duration {elapsed(run.started_at, run.completed_at)}</span><span>Stream {stream.stream}</span>
      {!ended && <span className="tag">Execution active</span>}
      {ended && (results.data?.artifacts.length || results.data?.tests.length) ? <span className="tag state-good">Reports available</span> : null}
      {run.status === 'waiting_for_approval' && <span className="tag">Approval required</span>}
      {run.status === 'blocked' && <span className="tag">Deployment blocked</span>}</div>
    {run.github && <section className="panel pipeline-tab-content pipeline-stack"><header>
      <h2>GitHub Actions</h2><p className="muted">
        {run.github.logs_status === 'available' ? 'Available logs synchronized from GitHub Actions.'
          : run.github.logs_status === 'delayed' ? 'Delayed logs: GitHub Actions provides job logs only after the attempt completes.'
          : run.github.logs_status === 'unavailable' ? 'Unavailable provider information: GitHub job logs could not be retrieved or have expired.'
          : 'Awaiting GitHub Actions job status and delayed log collection.'}
        {run.github.rate_limited_until ? ` · Rate-limit backoff until ${dateLabel(run.github.rate_limited_until)}` : ''}
      </p>
      {run.github.url ? <a className="section-link" href={run.github.url} target="_blank" rel="noreferrer">
        Run {run.github.run_id} · Attempt {run.github.attempt ?? 'pending'}</a> : <p>Awaiting a GitHub run ID.</p>}</header>
      {Object.entries(run.github.jobs).map(([key, job]) => <details key={key}><summary>
        <strong>{run.graph?.stages.find(item => item.id === key)?.name ?? key}</strong> · {job.conclusion ?? job.status}
      </summary><small>Runner {job.runner_name ?? 'pending'}{job.runner_group_name && ` · ${job.runner_group_name}`}
        {' · '}{elapsed(job.started_at, job.completed_at)}</small><ul>{job.steps.map(step => <li key={step.number}>
          {step.name} · {step.conclusion ?? step.status}</li>)}</ul></details>)}
    </section>}
    {action.error && <Failure error={action.error} />}
    {run.failure && <p className="pipeline-pending">{run.failure}</p>}
    <div className="pipeline-stack">
      <section className="panel"><header className="panel-header"><div><h2>Execution graph</h2>
        <p>Immutable graph captured at execution time (v{run.pipeline_version_id.slice(0, 8)}). Click any node to inspect details.</p></div></header>
        <div className="execution-monitor-grid">
          {run.graph && <PipelineFlow graph={run.graph} runs={stages} metricsByStage={metricsByStage}
            opened={selected?.key} select={key => setStage(stages.find(item => item.key === key)?.id ?? '')} />}
          {selected && selectedSpec && (
            <aside className="panel-form pipeline-node-detail" aria-label="Selected stage execution details">
              <div className="pipeline-details-title">
                <div><h3>{selectedSpec.name}</h3>
                  <small className="muted">{selectedSpec.service} · Phase {selectedSpec.phase}</small></div>
                <StatusPill status={selected.status} unavailable={selectedSpec.adapter === 'unavailable'} findings={selectedMetrics?.findings ?? 0} />
              </div>
              <dl className="property-list" style={{ marginBottom: 10 }}>
                <div><dt>Duration</dt><dd>{elapsed(selected.started_at, selected.completed_at)}</dd></div>
                <div><dt>Attempts</dt><dd>{selected.attempt_count}</dd></div>
                <div><dt>Runner</dt><dd>{selectedJob?.runner_name ?? (run.github ? 'GitHub Actions' : 'Isolated worker')}</dd></div>
                <div><dt>Dependencies</dt><dd>{selectedSpec.dependencies.join(', ') || 'None'}</dd></div>
              </dl>
              {selected.failure && <div className="error-block" style={{ marginBottom: 10 }}>{selected.failure}</div>}
              {selectedJob && selectedJob.steps.length > 0 && (
                <details style={{ marginBottom: 10 }} open><summary style={{ fontSize: 12, fontWeight: 600 }}>GitHub steps ({selectedJob.steps.length})</summary>
                  <ul style={{ margin: '6px 0 0 16px', fontSize: 12 }}>{selectedJob.steps.map(st =>
                    <li key={st.number}>{st.name} · <strong>{st.conclusion ?? st.status}</strong></li>)}</ul>
                </details>
              )}
              {selectedMetrics?.tests && (
                <p className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  Tests: {selectedMetrics.tests.passed} passed, {selectedMetrics.tests.failed} failed, {selectedMetrics.tests.skipped} skipped
                </p>
              )}
              {(selectedMetrics?.findings ?? 0) > 0 && (
                <p className="pipeline-pending" style={{ marginBottom: 8 }}>
                  <ShieldAlert size={13} /> {selectedMetrics?.findings} security finding(s) recorded
                </p>
              )}
              {latestInv && (
                <p style={{ fontSize: 12, marginBottom: 8 }}>
                  AI investigation: <Link className="section-link" to={detailUrl(workspace.id, latestInv)}>
                    {aiLabel(latestInv.state)} <ArrowUpRight size={13} /></Link>
                </p>
              )}
              <div className="pipeline-filters" style={{ marginTop: 8 }}>
                <Button size="small" variant="outline" onClick={() => { setStage(selected.id); setTab('Logs') }}><Terminal size={13} /> View logs</Button>
                {selectedSpec.adapter === 'test' && <Button size="small" variant="outline" onClick={() => setTab('Test results')}>View test report</Button>}
                {selectedSpec.adapter === 'scan' && <Button size="small" variant="outline" onClick={() => setTab('Security')}>View findings</Button>}
                {(selectedMetrics?.artifacts ?? 0) > 0 && <Button size="small" variant="outline" onClick={() => setTab('Artifacts')}>View artifacts</Button>}
                {(['failed', 'blocked', 'timed_out'].includes(selected.status) || selectedSpec.adapter === 'scan' || (selectedMetrics?.findings ?? 0) > 0) && (
                  <InvestigateButton projectId={projectId} runId={runId} question={`Investigate the ${selectedSpec.name} stage.`} />
                )}
                {manager(workspace.role) && run.status === 'waiting_for_approval' && (
                  <Button size="small" onClick={() => action.mutate('approve')} disabled={action.isPending}>Request / Approve</Button>
                )}
                <Button size="small" variant="outline" onClick={() => setTab('AI analysis')}><Sparkles size={13} /> Remediation</Button>
              </div>
              {caps?.rerun_stage_reason && (
                <p className="muted" style={{ fontSize: 11, marginTop: 10 }}>{caps.rerun_stage_reason}</p>
              )}
            </aside>
          )}
        </div>
        <div className="pipeline-toolbar"><div className="pipeline-filters">
          <Button size="small" variant="outline" onClick={() => { setStage(''); setTab('Logs') }}><Terminal size={15} /> Open logs</Button>
          {selectedSpec && <Button size="small" variant="outline" onClick={() => setTab('Logs')}>{selectedSpec.name} logs</Button>}
          {selectedSpec && selected && (['failed', 'blocked', 'timed_out'].includes(selected.status) ||
            selectedSpec.adapter === 'scan' && selected.status === 'skipped') &&
            <InvestigateButton projectId={projectId} runId={runId}
              question={`Investigate the ${selectedSpec.name} stage.`} />}
        </div>{selected && <span>{selected.failure ?? `${selected.attempt_count} attempts · ${elapsed(selected.started_at, selected.completed_at)}`}</span>}</div>
      </section>
      <section className="panel"><nav className="pipeline-tabs" aria-label="Execution details" role="tablist">
        {tabs.map(label => <button key={label} type="button" role="tab" aria-selected={tab === label}
          onClick={() => setTab(label)}>{label}</button>)}</nav>
        <div className="pipeline-tab-content" role="tabpanel" aria-label={tab}>
          {tab === 'Overview' && <div className="pipeline-stages-list">
            {stages.map(item => {
              const spec = run.graph?.stages.find(value => value.id === item.key)
              return <button key={item.id} type="button" onClick={() => setStage(item.id)} aria-pressed={item.id === stage}>
                <strong>{spec?.name ?? item.key}</strong><small>{spec?.service} · {item.attempt_count} attempts</small>
                <StatusPill status={item.status} unavailable={spec?.adapter === 'unavailable'} findings={metricsByStage[item.id]?.findings ?? 0} /></button>
            })}
          </div>}
          {tab === 'Logs' && <LiveLog path={path} run={run} events={stream.events} stream={stream.stream} stage={stage} select={setStage} />}
          {tab === 'Test results' && <>
            {results.error && <Failure error={results.error} />}
            {results.isPending ? <Skeleton /> : results.data?.tests.length ? results.data.tests.map(report =>
              <div className="pipeline-list-row" key={report.attempt_id}><div><strong>{report.framework}</strong>
                <small>{report.details.join(' · ')}{report.coverage?.line_percent != null ? ` · Coverage ${report.coverage.line_percent}% (${report.coverage.format})` : ''}</small></div>
                <div>{report.passed} passed</div><div>{report.failed} failed</div><span>{report.skipped} skipped</span></div>) :
              <Empty title="No parsed test reports" detail={run.graph?.stages.some(item => item.adapter === 'test')
                ? 'A supported report appears here when a test job produces it.' : 'This pipeline has no configured test commands.'} />}</>}
          {tab === 'Artifacts' && <>
            {ended && <PackageRelease project={projectId} run={runId} />}
            {results.error && <Failure error={results.error} />}
            {results.isPending ? <Skeleton /> : results.data?.artifacts.length ? results.data.artifacts.map(file =>
              <div className="pipeline-list-row" key={file.id}><div><strong>{file.filename}</strong><small><code>{file.sha256}</code></small></div>
                <div>{file.size.toLocaleString()} bytes</div><div>{file.kind.replaceAll('_', ' ')}</div>
                <Button variant="outline" size="small" asChild><a href={'/api/v1' + path + '/artifacts/' + file.id} download>
                  <Download size={14} /> Download</a></Button></div>) :
              <Empty icon={Package} title="No artifacts available" detail="Build outputs and supported test reports appear when a worker collects them." />}</>}
          {tab === 'Configuration' && <div className="pipeline-stack">
            <div className="pipeline-review-grid"><div><small>Pipeline version</small><code>{run.pipeline_version_id}</code></div>
              <div><small>Configuration version</small><code>{run.configuration_id}</code></div>
              <div><small>Environment</small>{run.source.environment}</div><div><small>Pinned variable versions</small>
                {run.source.variable_versions.map(item => `${item.name} v${item.version}`).join(', ') || 'None'}</div></div>
            {run.workflow_yaml && <details open><summary>Executed GitHub Actions YAML</summary>
              <pre className="monospace-input" style={{ marginTop: 8 }}>{run.workflow_yaml}</pre></details>}
            <p><Link className="section-link" to={workspaceUrl(workspace.id, `/projects/${projectId}/pipeline`)}>Open pipeline builder</Link></p></div>}
          {tab === 'Execution events' && <><h3>Recorded events</h3>{stream.events.filter(item => item.kind !== 'stage.log').map(item =>
            <div key={item.sequence} className="pipeline-list-row"><div><strong>{item.kind}</strong><small>#{item.sequence}</small></div>
              <div>{String(item.data.stage ?? '')}</div><div>{String(item.data.status ?? '')}</div><span>{dateLabel(item.created_at)}</span></div>)}
            <h3>Worker attempts</h3>{results.data?.attempts.map(item => <div className="pipeline-list-row" key={item.id}>
              <div>Attempt {item.number}<small>{stages.find(row => row.id === item.stage_id)?.key}</small></div>
              <div><StatusPill status={item.status} /></div><div>{item.reason}</div><span>{dateLabel(item.created_at)}</span></div>)}</>}
          {tab === 'Security' && <ExecutionSecurity path={path} />}
          {tab === 'AI analysis' && <RunAiAnalysis projectId={projectId} runId={runId} />}
          {tab === 'Compare' && <ComparePane base={base} runId={runId} />}
        </div>
      </section>
    </div>
  </>
}
