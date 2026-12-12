import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Download, GitBranch, Package, Terminal, Workflow } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { projectPath, type Draft, type Items } from '@/repositories/types'
import { PipelineFlow, StatusPill } from './flow'
import { elapsed, terminal, type ExecutionEvent, type LogItem, type Results, type Run } from './types'
import './styles.css'
import { ExecutionSecurity } from '@/scanning/security'
import { InvestigateButton, RunAiAnalysis } from '@/agents/panels'
import { PackageRelease } from '@/delivery/workspace'

const tabs = ['Overview', 'Logs', 'Test results', 'Artifacts', 'Configuration', 'Execution events', 'Security', 'AI analysis'] as const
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
      {lines.length === 0 && <p>{search || stage || level ? 'No log lines match these filters.' : 'No log lines are available yet.'}</p>}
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
  const query = useQuery({ queryKey: ['execution', path], queryFn: () => request<Run>(path) })
  const run = query.data
  const stream = useExecutionEvents(path, run)
  const results = useQuery({ queryKey: ['execution-results', path], enabled: !!run,
    queryFn: () => request<Results>(path + '/results') })
  const action = useMutation({
    mutationFn: (kind: 'cancel' | 'retry' | 'rerun' | 'approve') => request<Run>(path + '/' + kind, {
      method: 'POST', csrf: user.csrf_token, body: { request_id: crypto.randomUUID() },
    }),
    onSuccess: item => {
      if (item.id !== runId) location.assign(workspaceUrl(workspace.id, `/projects/${projectId}/executions/${item.id}`))
      else void client.invalidateQueries({ queryKey: ['execution', path] })
    },
  })
  if (query.error) return <Failure error={query.error} retry={() => void query.refetch()} />
  if (!run) return <Skeleton />
  const stages = run.stages ?? []
  const selected = stages.find(item => item.id === stage)
  const selectedSpec = run.graph?.stages.find(item => item.id === selected?.key)
  const ended = terminal.has(run.status)
  const actions = builder(workspace.role) && !project.data?.archived_at
  return <>
    <PageHeading title={project.data?.project_name ?? run.source.repository}
      description={`Execution ${run.id.slice(0, 12)} · ${run.source.environment}`}
      actions={<div className="pipeline-heading-actions">
        <Button asChild size="small" variant="outline"><Link to={workspaceUrl(workspace.id, '/pipelines')}><ArrowLeft size={15} /> Runs</Link></Button>
        {actions && !ended && <Button size="small" variant="outline" onClick={() => action.mutate('cancel')} disabled={action.isPending}>Cancel execution</Button>}
        {actions && ended && <Button size="small" variant="outline" onClick={() => action.mutate('rerun')} disabled={action.isPending}>Rerun</Button>}
        {actions && ['failed', 'timed_out', 'blocked'].includes(run.status) && stages.some(item => item.attempt_count > 0) &&
          <Button size="small" onClick={() => action.mutate('retry')} disabled={action.isPending}>Retry failed stages</Button>}
        {manager(workspace.role) && run.status === 'waiting_for_approval' &&
          <Button size="small" onClick={() => action.mutate('approve')} disabled={action.isPending}>Approve execution</Button>}
      </div>} />
    <div className="pipeline-run-meta"><StatusPill status={run.status} /><span><GitBranch size={14} /> {run.source.branch}</span>
      <code title={run.source.commit_sha}>{run.source.commit_sha.slice(0, 12)}</code><span>{run.trigger}</span>
      <span>Duration {elapsed(run.started_at, run.completed_at)}</span><span>Stream {stream.stream}</span></div>
    {run.github && <section className="panel pipeline-tab-content pipeline-stack"><header>
      <h2>GitHub Actions</h2><p className="muted">Job and step status synchronizes as GitHub reports it. Job logs are collected after the attempt completes.</p>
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
        <p>Initialization, build, and testing at the pinned commit.</p></div></header>
        {run.graph && <PipelineFlow graph={run.graph} runs={stages} opened={selected?.key}
          select={key => setStage(stages.find(item => item.key === key)?.id ?? '')} />}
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
                <StatusPill status={item.status} unavailable={spec?.adapter === 'unavailable'} /></button>
            })}
          </div>}
          {tab === 'Logs' && <LiveLog path={path} run={run} events={stream.events} stream={stream.stream} stage={stage} select={setStage} />}
          {tab === 'Test results' && <>
            {results.error && <Failure error={results.error} />}
            {results.isPending ? <Skeleton /> : results.data?.tests.length ? results.data.tests.map(report =>
              <div className="pipeline-list-row" key={report.attempt_id}><div><strong>{report.framework}</strong><small>{report.details.join(' · ')}</small></div>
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
          {tab === 'Configuration' && <>
            <div className="pipeline-review-grid"><div><small>Pipeline version</small><code>{run.pipeline_version_id}</code></div>
              <div><small>Configuration version</small><code>{run.configuration_id}</code></div>
              <div><small>Environment</small>{run.source.environment}</div><div><small>Pinned variable versions</small>
                {run.source.variable_versions.map(item => `${item.name} v${item.version}`).join(', ') || 'None'}</div></div>
            <p><Link className="section-link" to={workspaceUrl(workspace.id, `/projects/${projectId}/pipeline`)}>Open pipeline builder</Link></p></>}
          {tab === 'Execution events' && <><h3>Recorded events</h3>{stream.events.filter(item => item.kind !== 'stage.log').map(item =>
            <div key={item.sequence} className="pipeline-list-row"><div><strong>{item.kind}</strong><small>#{item.sequence}</small></div>
              <div>{String(item.data.stage ?? '')}</div><div>{String(item.data.status ?? '')}</div><span>{dateLabel(item.created_at)}</span></div>)}
            <h3>Worker attempts</h3>{results.data?.attempts.map(item => <div className="pipeline-list-row" key={item.id}>
              <div>Attempt {item.number}<small>{stages.find(row => row.id === item.stage_id)?.key}</small></div>
              <div><StatusPill status={item.status} /></div><div>{item.reason}</div><span>{dateLabel(item.created_at)}</span></div>)}</>}
          {tab === 'Security' && <ExecutionSecurity path={path} />}
          {tab === 'AI analysis' && <RunAiAnalysis projectId={projectId} runId={runId} />}
        </div>
      </section>
    </div>
  </>
}
