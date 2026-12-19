import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertCircle, ArrowLeft, ArrowUpRight, Bot, CheckCircle2, Download, FileWarning,
  GitBranch, Package, Play, RefreshCw, ShieldAlert, Sparkles, Terminal, Workflow, Wrench,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ApiError, builder, dateLabel, manager, request, scope, workspaceUrl, type Role } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { projectPath, type Draft, type Items } from '@/repositories/types'
import { PipelineFlow, StatusPill, type NodeMetrics } from './flow'
import { elapsed, terminal, type ExecutionCompare, type ExecutionEvent, type LogItem, type Results, type Run, type StageRun, type Status } from './types'
import './styles.css'
import { ExecutionSecurity } from '@/scanning/security'
import { AiStatus, RunAiAnalysis } from '@/agents/panels'
import {
  aiPath, detailUrl, finalStates, label as aiLabel, useInvestigation, useStartInvestigation, type Investigation,
} from '@/agents/data'
import { detailUrl as remediationDetailUrl, label as remediationLabel, projectPath as remediationProjectPath, type ItemList as RemediationList, type Proposal } from '@/remediation/data'
import { PackageRelease } from '@/delivery/workspace'

const tabs = ['Overview', 'Logs', 'Test results', 'Artifacts', 'Configuration', 'Execution events', 'Security', 'AI analysis', 'Compare'] as const
type Tab = typeof tabs[number]
type Stream = 'connecting' | 'live' | 'reconnecting' | 'closed'

const githubConclusions: Record<string, Status> = {
  success: 'succeeded',
  failure: 'failed',
  cancelled: 'canceled',
  timed_out: 'timed_out',
  skipped: 'skipped',
}

function resolveStageStatus(stage: StageRun, job?: NonNullable<Run['github']>['jobs'][string]): Status {
  if (!job) return stage.status
  if (job.status === 'completed' && job.conclusion) {
    return githubConclusions[job.conclusion] ?? 'failed'
  }
  if (job.status === 'in_progress') return 'running'
  return stage.status
}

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
  const filterKey = `${stage}|${level}`
  const [logPage, setLogPage] = useState<{ key: string; cursor: number; older: LogItem[] }>({
    key: filterKey,
    cursor: 0,
    older: [],
  })
  const cursor = logPage.key === filterKey ? logPage.cursor : 0
  const older = logPage.key === filterKey ? logPage.older : []
  const history = useQuery({
    queryKey: ['execution-logs', path, stage, level, cursor],
    queryFn: () => {
      const params = new URLSearchParams({ after: String(cursor) })
      if (stage) params.set('stage', stage)
      if (level) params.set('level', level)
      return request<{ items: LogItem[]; next_cursor: number | null }>(`${path}/logs?${params.toString()}`)
    },
  })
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
        <option value="">All stages</option>{run.stages?.filter(item =>
          run.graph?.stages.find(spec => spec.id === item.key)?.adapter !== 'unavailable').map(item =>
          <option key={item.id} value={item.id}>
            {run.graph?.stages.find(spec => spec.id === item.key)?.name ?? item.key}
          </option>)}</select>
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
        setLogPage({
          key: filterKey,
          cursor: history.data.next_cursor,
          older: [...older, ...history.data.items],
        })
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

async function ensureProjectSharing(workspaceId: string, role: Role, projectId: string, csrf: string) {
  if (!manager(role)) return
  await request(aiPath(workspaceId, projectId) + '/sharing', {
    method: 'PUT',
    csrf,
    body: { allow_external: true },
  })
}

function FailureDiagnosticReport({
  projectId, run, path, failedStages, activeInvestigationId, onLaunchAgent, launchingAgent, agentError,
  onSelectLogs, onAction, actionPending,
}: {
  projectId: string
  run: Run
  path: string
  failedStages: { stage: StageRun; name: string; failedSteps: string[] }[]
  activeInvestigationId: string
  onLaunchAgent: (stageName: string, detail?: string) => void
  launchingAgent: boolean
  agentError: unknown
  onSelectLogs: (stageId: string) => void
  onAction: (kind: 'retry' | 'rerun') => void
  actionPending: boolean
}) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const canBuild = builder(workspace.role)
  const primaryFailed = failedStages[0]

  const logs = useQuery({
    queryKey: ['execution-error-logs', path, primaryFailed?.stage.id],
    enabled: failedStages.length > 0,
    queryFn: () => request<{ items: LogItem[] }>(
      path + '/logs?after=0' + (primaryFailed ? '&stage=' + encodeURIComponent(primaryFailed.stage.id) : ''),
    ),
  })

  const investigation = useInvestigation(projectId, activeInvestigationId)
  const invData = investigation.query.data

  const proposals = useQuery({
    queryKey: ['remediation', workspace.id, 'related', projectId, run.id],
    queryFn: () => request<RemediationList<Proposal>>(
      scope(workspace.id) + `/remediation/proposals?project_id=${projectId}&run_id=${run.id}`,
    ),
    refetchInterval: 6000,
  })

  const launchRemediation = useMutation({
    mutationFn: async () => {
      await ensureProjectSharing(workspace.id, workspace.role, projectId, user.csrf_token)
      let targetInvId = invData?.state === 'completed' ? invData.id : ''
      if (!targetInvId) {
        const question = primaryFailed
          ? `Analyze why the ${primaryFailed.name} stage failed${primaryFailed.failedSteps.length ? ` (failed step: ${primaryFailed.failedSteps.join(', ')})` : ''} and propose a fix.`
          : 'Analyze why this pipeline execution failed and propose a fix.'
        const started = await request<Investigation>(aiPath(workspace.id, projectId) + '/investigations', {
          method: 'POST',
          csrf: user.csrf_token,
          body: { request_id: crypto.randomUUID(), run_id: run.id, intent: 'manual', question },
        })
        void client.invalidateQueries({ queryKey: ['ai', workspace.id, projectId, 'run', run.id] })
        const deadline = Date.now() + 90_000
        let current = started
        while (!finalStates.includes(current.state) && Date.now() < deadline) {
          await new Promise(resolve => setTimeout(resolve, 2000))
          current = await request<Investigation>(aiPath(workspace.id, projectId) + '/investigations/' + started.id)
        }
        if (current.state !== 'completed') {
          const taskError = current.tasks?.find(task => task.error)?.error
          const reason = taskError ?? current.error
          throw new ApiError(
            409,
            'investigation_incomplete',
            reason
              ? `${aiLabel(reason)} (${reason})`
              : `Stage investigation ended with status "${current.state}". Review the AI report for details.`,
          )
        }
        targetInvId = current.id
      }
      const created = await request<Proposal>(remediationProjectPath(workspace.id, projectId) + '/proposals', {
        method: 'POST',
        csrf: user.csrf_token,
        body: { investigation_id: targetInvId },
      })
      void client.invalidateQueries({ queryKey: ['remediation', workspace.id] })
      let latest = created
      const patchDeadline = Date.now() + 60_000
      while (latest.state === 'generating' && Date.now() < patchDeadline) {
        await new Promise(resolve => setTimeout(resolve, 1500))
        latest = await request<Proposal>(remediationProjectPath(workspace.id, projectId) + '/proposals/' + created.id)
      }
      void client.invalidateQueries({ queryKey: ['remediation', workspace.id] })
      if (latest.state === 'blocked') {
        throw new ApiError(
          409,
          latest.reason || 'remediation_blocked',
          latest.reason
            ? `Remediation blocked: ${remediationLabel(latest.reason)} (${latest.reason})`
            : 'Remediation generation was blocked. Check the proposal details.',
        )
      }
      return latest
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['remediation', workspace.id] })
    },
  })

  const errorLines = useMemo(() => {
    const items = logs.data?.items ?? []
    const stageIds = new Set(failedStages.map(item => item.stage.id))
    const matching = items.filter(line => (!stageIds.size || stageIds.has(line.stage_id)) &&
      (line.level === 'error' || /\b(error|failed|exception|fatal|denied)\b/i.test(line.text)))
    const fallback = items.filter(line => stageIds.has(line.stage_id)).slice(-12)
    return (matching.length ? matching : fallback).slice(-14)
  }, [logs.data, failedStages])

  const sections = invData?.result?.sections ?? []
  const latestProposal = proposals.data?.items[0]

  if (!failedStages.length && !activeInvestigationId && !latestProposal) return null

  return <section className="panel execution-report-card" aria-label="Failure analysis and remediation report">
    <header className="panel-header">
      <div>
        <h2>{failedStages.length ? 'Stage Failure Analysis & Action Report' : 'AI Diagnostic & Remediation Report'}</h2>
        <p>{failedStages.length
          ? `${failedStages.length} failed stage(s) detected. Inspect the exact error, run the stage-fix agent, or generate a remediation patch.`
          : 'Live agent diagnostic report and remediation actions for this execution.'}</p>
      </div>
      <div className="pipeline-filters">
        {invData && <AiStatus status={invData.state} />}
        {canBuild && primaryFailed && (
          <Button size="small" variant="outline" disabled={launchingAgent}
            onClick={() => onLaunchAgent(primaryFailed.name, primaryFailed.failedSteps[0] ?? primaryFailed.stage.failure ?? undefined)}>
            <Bot size={14} /> {launchingAgent ? 'Launching agent…' : `Launch Agent (${primaryFailed.name})`}
          </Button>
        )}
        {canBuild && (
          <Button size="small" disabled={launchRemediation.isPending} onClick={() => launchRemediation.mutate()}>
            <Wrench size={14} /> {launchRemediation.isPending ? 'Running remediation…' : 'Launch Remediation'}
          </Button>
        )}
      </div>
    </header>

    <div className="panel-form pipeline-stack">
      {(agentError != null || launchRemediation.error != null) && (
        <Failure error={agentError ?? launchRemediation.error} />
      )}

      <div className="execution-report-grid">
        {failedStages.length > 0 && (
          <div className="execution-report-box">
            <h3><FileWarning size={15} /> Stage Error &amp; Why It Failed</h3>
            {failedStages.map(({ stage, name, failedSteps }) => (
              <div key={stage.id} className="pipeline-stack" style={{ gap: 6 }}>
                <div className="pipeline-toolbar" style={{ padding: 0, border: 0 }}>
                  <strong>{name}</strong>
                  <StatusPill status={stage.status} />
                </div>
                {failedSteps.length > 0 && (
                  <small className="muted">Failed GitHub step(s): <strong>{failedSteps.join(', ')}</strong></small>
                )}
                {(stage.failure || run.failure) && (
                  <p className="stage-tracker-error">{stage.failure || run.failure}</p>
                )}
                <div className="pipeline-filters">
                  <Button size="small" variant="outline" onClick={() => onSelectLogs(stage.id)}>
                    <Terminal size={13} /> Inspect stage logs
                  </Button>
                </div>
              </div>
            ))}
            {errorLines.length > 0 && (
              <pre className="execution-error-log">{errorLines.map(line => line.text).join('\n')}</pre>
            )}
          </div>
        )}

        <div className="execution-report-box">
          <h3><Sparkles size={15} /> Stage-Fix Agent Analysis</h3>
          {!activeInvestigationId && (
            <p className="muted">
              Click <strong>Launch Agent</strong> on a failed stage to analyze logs, identify the root cause, and generate recommended actions directly here.
            </p>
          )}
          {activeInvestigationId && investigation.query.isPending && <Skeleton />}
          {invData && !finalStates.includes(invData.state) && (
            <div className="ai-callout">
              <Bot size={15} />
              <span>Agents are analyzing execution evidence ({aiLabel(invData.state)})…</span>
            </div>
          )}
          {invData?.error && (
            <p className="stage-tracker-error">
              {aiLabel(invData.error)} <code>({invData.error})</code>
            </p>
          )}
          {(invData?.tasks ?? []).map((task, idx) => task.error ? (
            <div key={`${task.agent}-${idx}`} className="stage-tracker-error">
              <strong>{aiLabel(task.agent)}</strong>: {aiLabel(task.error)} <code>({task.error})</code>
            </div>
          ) : null)}
          {sections.map(section => (
            <div key={section.agent} className="pipeline-stack" style={{ gap: 6, paddingTop: 6, borderTop: '1px solid var(--border)' }}>
              <strong>{aiLabel(section.agent)} agent · {section.problem}</strong>
              {section.hypotheses.length > 0 && (
                <div>
                  <small className="muted">Why it happened</small>
                  <ul className="execution-report-list">
                    {section.hypotheses.map((item, idx) => <li key={idx}>{item.description}</li>)}
                  </ul>
                </div>
              )}
              {section.recommendations.length > 0 && (
                <div>
                  <small className="muted">Recommended actions</small>
                  <ul className="execution-report-list">
                    {section.recommendations.map((rec, idx) => (
                      <li key={idx}>
                        <strong>{rec.action}</strong>
                        {rec.affected_files.length > 0 && <> (<code>{rec.affected_files.join(', ')}</code>)</>}
                        {rec.expected_outcome && <> — {rec.expected_outcome}</>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {section.missing_information.length > 0 && (
                <small className="muted">Missing evidence: {section.missing_information.join(' · ')}</small>
              )}
            </div>
          ))}
          {invData && (
            <div>
              <Link className="section-link" to={detailUrl(workspace.id, invData)}>
                Open full agent report <ArrowUpRight size={13} />
              </Link>
            </div>
          )}
        </div>

        <div className="execution-report-box">
          <h3><Wrench size={15} /> Remediation &amp; Direct Actions</h3>
          {latestProposal ? (
            <div className="pipeline-stack" style={{ gap: 8 }}>
              <div className="pipeline-toolbar" style={{ padding: 0, border: 0 }}>
                <strong>{remediationLabel(latestProposal.category)} remediation</strong>
                <span className="tag">{remediationLabel(latestProposal.state)}</span>
              </div>
              {latestProposal.issue?.path && <small>Target file: <code>{latestProposal.issue.path}</code></small>}
              {latestProposal.reason && (
                <p className="stage-tracker-error">
                  {remediationLabel(latestProposal.reason)} <code>({latestProposal.reason})</code>
                </p>
              )}
              <div className="pipeline-filters">
                <Button size="small" asChild>
                  <Link to={remediationDetailUrl(workspace.id, projectId, latestProposal.id)}>
                    Review patch &amp; approve <ArrowUpRight size={14} />
                  </Link>
                </Button>
                {canBuild && ['blocked', 'cancelled', 'incomplete', 'unresolved'].includes(latestProposal.state) && (
                  <Button size="small" variant="outline" disabled={launchRemediation.isPending} onClick={() => launchRemediation.mutate()}>
                    <Wrench size={13} /> {launchRemediation.isPending ? 'Retrying…' : 'Retry Remediation'}
                  </Button>
                )}
              </div>
            </div>
          ) : (
            <p className="muted">
              Click <strong>Launch Remediation</strong> to generate an evidence-grounded code or config fix proposal and verify it with a pipeline rerun.
            </p>
          )}
          <div className="pipeline-filters" style={{ paddingTop: 6, borderTop: '1px solid var(--border)' }}>
            {canBuild && ['failed', 'timed_out', 'blocked'].includes(run.status) && (
              <Button size="small" variant="outline" disabled={actionPending} onClick={() => onAction('retry')}>
                <RefreshCw size={13} /> {run.github ? 'Rerun failed jobs' : 'Retry failed stages'}
              </Button>
            )}
            {canBuild && terminal.has(run.status) && (
              <Button size="small" variant="outline" disabled={actionPending} onClick={() => onAction('rerun')}>
                <Play size={13} /> Rerun workflow
              </Button>
            )}
            {canBuild && (
              <Button size="small" variant="outline" asChild>
                <Link to={workspaceUrl(workspace.id, `/projects/${projectId}/onboarding?step=3`)}>Edit pipeline</Link>
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  </section>
}

function ExecutionDetail({ projectId, runId }: { projectId: string; runId: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [parameters] = useSearchParams()
  const requestedTab = parameters.get('tab') as Tab | null
  const [tab, setTab] = useState<Tab>(requestedTab && tabs.includes(requestedTab) ? requestedTab : 'Overview')
  const [stage, setStage] = useState('')
  const [launchedInvId, setLaunchedInvId] = useState('')
  const base = projectPath(workspace.id, projectId)
  const path = base + '/executions/' + runId
  const project = useQuery({ queryKey: ['onboarding', workspace.id, projectId], queryFn: () => request<Draft>(base + '/onboarding') })
  const query = useQuery({
    queryKey: ['execution', path],
    queryFn: () => request<Run>(path),
    refetchInterval: res => res.state.data && !terminal.has(res.state.data.status) ? 6000 : false,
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
    refetchInterval: 5000,
  })
  const startInvestigation = useStartInvestigation()

  const action = useMutation({
    mutationFn: (kind: 'cancel' | 'retry' | 'rerun' | 'approve') => request<Run>(path + '/' + kind, {
      method: 'POST', csrf: user.csrf_token, body: { request_id: crypto.randomUUID() },
    }),
    onSuccess: item => {
      if (item.id !== runId) location.assign(workspaceUrl(workspace.id, `/projects/${projectId}/executions/${item.id}`))
      else void client.invalidateQueries({ queryKey: ['execution', path] })
    },
  })

  const launchAgent = useMutation({
    mutationFn: async ({ stageName, detail }: { stageName: string; detail?: string }) => {
      await ensureProjectSharing(workspace.id, workspace.role, projectId, user.csrf_token)
      const question = `Analyze why the "${stageName}" stage failed${detail ? ` (${detail})` : ''}, explain the root cause from logs/evidence, and give exact steps to fix it.`
      return startInvestigation.mutateAsync({ projectId, run_id: runId, intent: 'manual', question })
    },
    onSuccess: result => setLaunchedInvId(result.id),
  })

  const resolvedStages = useMemo(() => {
    const list = run?.stages ?? []
    const specs = run?.graph?.stages ?? []
    return list
      .map(s => {
        const spec = specs.find(g => g.id === s.key)
        const job = run?.github?.jobs?.[s.key]
        const status = resolveStageStatus(s, job)
        const totalSteps = job?.steps.length ?? 0
        const completedSteps = job?.steps.filter(st => st.status === 'completed').length ?? 0
        const failedSteps = job?.steps.filter(st => st.conclusion === 'failure' || st.conclusion === 'timed_out').map(st => st.name) ?? []
        return {
          ...s,
          status,
          spec,
          job,
          totalSteps,
          completedSteps,
          failedSteps,
        }
      })
      .sort((a, b) => (a.spec?.phase ?? 99) - (b.spec?.phase ?? 99))
  }, [run])

  const metricsByStage = useMemo<Record<string, NodeMetrics>>(() => {
    const out: Record<string, NodeMetrics> = {}
    for (const s of resolvedStages) {
      const stageTests = results.data?.tests.filter(t => t.stage_id === s.id) ?? []
      const stageArtifacts = results.data?.artifacts.filter(a => a.stage_id === s.id) ?? []
      const scanReport = s.spec?.scanner ? security.data?.items.find(r => r.scanner === s.spec?.scanner) : undefined
      const findings = scanReport ? Object.values(scanReport.counts ?? {}).reduce((a, b) => a + b, 0) : 0
      out[s.id] = {
        tests: stageTests.length ? {
          passed: stageTests.reduce((a, b) => a + b.passed, 0),
          failed: stageTests.reduce((a, b) => a + b.failed, 0),
          skipped: stageTests.reduce((a, b) => a + b.skipped, 0),
        } : undefined,
        artifacts: stageArtifacts.length,
        findings,
        ...(s.totalSteps > 0 ? { progress: { completed: s.completedSteps, total: s.totalSteps } } : {}),
      }
    }
    return out
  }, [resolvedStages, results.data, security.data])

  if (query.error) return <Failure error={query.error} retry={() => void query.refetch()} />
  if (!run) return <Skeleton />

  const ended = terminal.has(run.status)
  const actions = builder(workspace.role) && !project.data?.archived_at
  const latestInv = investigations.data?.items[0]
  const activeInvestigationId = launchedInvId || latestInv?.id || ''
  const caps = run.capabilities

  const executableStages = resolvedStages.filter((s, index, arr) =>
    s.spec?.adapter !== 'unavailable' && arr.findIndex(other => other.key === s.key) === index,
  )
  const executableIds = new Set(executableStages.map(s => s.key))
  const executableGraph = run.graph ? {
    stages: run.graph.stages
      .filter(s => s.adapter !== 'unavailable' && executableIds.has(s.id))
      .map(s => ({ ...s, dependencies: s.dependencies.filter(dep => executableIds.has(dep)) })),
  } : undefined
  const activeSelected = executableStages.find(item => item.id === stage) ?? executableStages[0]
  const activeSelectedSpec = activeSelected?.spec
  const activeSelectedMetrics = activeSelected ? metricsByStage[activeSelected.id] : undefined
  const activeSelectedJob = activeSelected?.job
  const finishedStages = executableStages.filter(s => terminal.has(s.status))
  const failedStages = executableStages
    .filter(s => s.status === 'failed' || s.status === 'timed_out' || s.status === 'blocked')
    .map(s => ({ stage: s, name: s.spec?.name ?? s.key, failedSteps: s.failedSteps }))
  const passedCount = executableStages.filter(s => s.status === 'succeeded').length
  const skippedCount = executableStages.filter(s => s.status === 'skipped' || s.status === 'canceled').length
  const runningCount = executableStages.filter(s => s.status === 'running' || s.status === 'preparing' || s.status === 'queued').length
  const progressPercent = executableStages.length ? Math.round((finishedStages.length / executableStages.length) * 100) : 0

  function handleLaunchAgent(stageName: string, detail?: string) {
    launchAgent.mutate({ stageName, detail })
  }

  return <>
    <PageHeading title={project.data?.project_name ?? run.source.repository}
      description={`Execution ${run.id.slice(0, 12)} · ${run.source.environment}`}
      actions={<div className="pipeline-heading-actions">
        <Button asChild size="small" variant="outline"><Link to={workspaceUrl(workspace.id, '/pipelines')}><ArrowLeft size={15} /> Runs</Link></Button>
        <Button asChild size="small" variant="outline">
          <Link to={workspaceUrl(workspace.id, `/terminal?cmd=${encodeURIComponent('watch ' + runId)}`)}>
            <Terminal size={14} /> Open in Terminal
          </Link>
        </Button>
        {run.github?.url && <Button asChild size="small" variant="outline"><a href={run.github.url} target="_blank" rel="noreferrer">
          Open in GitHub <ArrowUpRight size={14} /></a></Button>}
        {actions && (caps ? caps.cancel : !ended) && <Button size="small" variant="outline" onClick={() => action.mutate('cancel')} disabled={action.isPending}>Cancel execution</Button>}
        {actions && (caps ? caps.rerun : ended) && <Button size="small" variant="outline" onClick={() => action.mutate('rerun')} disabled={action.isPending}>Rerun workflow</Button>}
        {actions && (caps ? caps.retry_failed : ['failed', 'timed_out', 'blocked'].includes(run.status) && resolvedStages.some(item => item.attempt_count > 0)) &&
          <Button size="small" onClick={() => action.mutate('retry')} disabled={action.isPending}>
            {run.github ? 'Rerun failed jobs' : 'Retry failed stages'}</Button>}
        {manager(workspace.role) && run.status === 'waiting_for_approval' &&
          <Button size="small" onClick={() => action.mutate('approve')} disabled={action.isPending}>Approve execution</Button>}
      </div>} />

    <div className="pipeline-run-meta">
      <StatusPill status={run.status} />
      <span><GitBranch size={14} /> {run.source.branch}</span>
      <code title={run.source.commit_sha}>{run.source.commit_sha.slice(0, 12)}</code>
      <span>{run.trigger}</span>
      <span>Duration {elapsed(run.started_at, run.completed_at)}</span>
      <span>Stream {stream.stream}</span>
      {!ended && <span className="tag">Execution active</span>}
      {ended && (results.data?.artifacts.length || results.data?.tests.length) ? <span className="tag state-good">Reports available</span> : null}
    </div>

    {action.error && <Failure error={action.error} />}
    {run.failure && <p className="pipeline-pending" style={{ marginBottom: 12 }}>{run.failure}</p>}

    <div className="pipeline-stack">
      <section className="panel execution-progress-panel" aria-label="Pipeline stage progress">
        <div className="execution-progress-head">
          <div>
            <h2>Stage-by-Stage Progress · {progressPercent}%</h2>
            <small className="muted">
              {finishedStages.length} of {executableStages.length} stages completed · {passedCount} passed · {failedStages.length} failed{skippedCount > 0 ? ` · ${skippedCount} skipped` : ''} · {runningCount} active
              {run.github?.url ? <> · <a className="section-link" href={run.github.url} target="_blank" rel="noreferrer">GitHub Run #{run.github.run_id} (Attempt {run.github.attempt ?? 1})</a></> : ''}
            </small>
          </div>
          <div className="pipeline-filters">
            {run.github && <span className="tag">{run.github.logs_status === 'available' ? 'Logs synced' : `Logs: ${run.github.logs_status ?? 'pending'}`}</span>}
            {failedStages.length > 0 && <span className="tag" style={{ color: 'var(--error)', background: 'var(--error-bg)' }}>
              <AlertCircle size={12} /> {failedStages.length} stage failed
            </span>}
            {failedStages.length === 0 && ended && run.status === 'succeeded' && (
              <span className="tag state-good"><CheckCircle2 size={12} /> All stages passed</span>
            )}
          </div>
        </div>

        <div className="execution-progress-bar" role="progressbar" aria-valuenow={progressPercent} aria-valuemin={0} aria-valuemax={100}>
          <span className="execution-progress-fill" data-status={failedStages.length ? 'failed' : run.status} style={{ width: `${progressPercent}%` }} />
        </div>

        <div className="stage-tracker">
          {executableStages.map(item => {
            const name = item.spec?.name ?? item.key
            const isFailed = item.status === 'failed' || item.status === 'timed_out' || item.status === 'blocked'
            const stepPct = item.totalSteps > 0 ? Math.round((item.completedSteps / item.totalSteps) * 100) : (
              terminal.has(item.status) ? 100 : item.status === 'running' ? 50 : 0
            )
            return (
              <div key={item.id} className="stage-tracker-card" data-status={item.status} data-selected={activeSelected?.id === item.id}
                role="button" tabIndex={0} onClick={() => setStage(item.id)}
                onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setStage(item.id) } }}>
                <div className="stage-tracker-top">
                  <div className="min-w-0">
                    <strong>{name}</strong>
                    <small>Phase {item.spec?.phase ?? '—'} · {item.spec?.service ?? 'Workspace'}</small>
                  </div>
                  <StatusPill status={item.status} findings={metricsByStage[item.id]?.findings ?? 0} />
                </div>

                <div className="node-progress" style={{ margin: 0 }}>
                  <span data-status={item.status} style={{ width: `${stepPct}%` }} />
                </div>

                <div className="stage-tracker-meta">
                  <span>{item.totalSteps > 0 ? `${item.completedSteps}/${item.totalSteps} steps` : `${item.attempt_count} attempt(s)`}</span>
                  <span>{elapsed(item.started_at ?? item.job?.started_at ?? null, item.completed_at ?? item.job?.completed_at ?? null)}</span>
                </div>

                {isFailed && (item.failedSteps.length > 0 || item.failure) && (
                  <div className="stage-tracker-error">
                    {item.failedSteps.length > 0 ? `Failed step: ${item.failedSteps.join(', ')}` : item.failure}
                  </div>
                )}

                {isFailed && actions && (
                  <div className="stage-tracker-actions" onClick={e => e.stopPropagation()}>
                    <Button size="small" variant="outline" disabled={launchAgent.isPending}
                      onClick={() => handleLaunchAgent(name, item.failedSteps[0] ?? item.failure ?? undefined)}>
                      <Bot size={13} /> Fix with Agent
                    </Button>
                    <Button size="small" variant="outline" onClick={() => { setStage(item.id); setTab('Logs') }}>
                      <Terminal size={13} /> Logs
                    </Button>
                  </div>
                )}
              </div>
            )
          })}
        </div>
      </section>

      <FailureDiagnosticReport
        projectId={projectId}
        run={run}
        path={path}
        failedStages={failedStages}
        activeInvestigationId={activeInvestigationId}
        onLaunchAgent={handleLaunchAgent}
        launchingAgent={launchAgent.isPending}
        agentError={launchAgent.error}
        onSelectLogs={stageId => { setStage(stageId); setTab('Logs') }}
        onAction={kind => action.mutate(kind)}
        actionPending={action.isPending}
      />

      <section className="panel"><header className="panel-header"><div><h2>Execution graph</h2>
        <p>Live stage dependency graph (v{run.pipeline_version_id.slice(0, 8)}). Click any node to inspect steps, logs, or launch an agent.</p></div></header>
        <div className="execution-monitor-grid">
          {executableGraph && <PipelineFlow graph={executableGraph} runs={executableStages} metricsByStage={metricsByStage}
            opened={activeSelected?.key} select={key => setStage(executableStages.find(item => item.key === key)?.id ?? '')} />}
          {activeSelected && activeSelectedSpec && (
            <aside className="panel-form pipeline-node-detail" aria-label="Selected stage execution details">
              <div className="pipeline-details-title">
                <div><h3>{activeSelectedSpec.name}</h3>
                  <small className="muted">{activeSelectedSpec.service} · Phase {activeSelectedSpec.phase}</small></div>
                <StatusPill status={activeSelected.status} findings={activeSelectedMetrics?.findings ?? 0} />
              </div>
              <dl className="property-list" style={{ marginBottom: 10 }}>
                <div><dt>Duration</dt><dd>{elapsed(activeSelected.started_at ?? activeSelectedJob?.started_at ?? null, activeSelected.completed_at ?? activeSelectedJob?.completed_at ?? null)}</dd></div>
                <div><dt>Progress</dt><dd>{activeSelected.totalSteps > 0 ? `${activeSelected.completedSteps}/${activeSelected.totalSteps} steps` : `${activeSelected.attempt_count} attempt(s)`}</dd></div>
                <div><dt>Runner</dt><dd>{activeSelectedJob?.runner_name ?? (run.github ? 'GitHub Actions' : 'Isolated worker')}</dd></div>
                <div><dt>Dependencies</dt><dd>{activeSelectedSpec.dependencies.join(', ') || 'None'}</dd></div>
              </dl>
              {activeSelected.failure && <div className="error-block" style={{ marginBottom: 10 }}>{activeSelected.failure}</div>}
              {activeSelectedJob && activeSelectedJob.steps.length > 0 && (
                <details style={{ marginBottom: 10 }} open><summary style={{ fontSize: 12, fontWeight: 600 }}>GitHub steps ({activeSelectedJob.steps.length})</summary>
                  <ul style={{ margin: '6px 0 0 16px', fontSize: 12 }}>{activeSelectedJob.steps.map(st =>
                    <li key={st.number}>{st.name} · <strong>{st.conclusion ?? st.status}</strong></li>)}</ul>
                </details>
              )}
              {activeSelectedMetrics?.tests && (
                <p className="muted" style={{ fontSize: 12, marginBottom: 6 }}>
                  Tests: {activeSelectedMetrics.tests.passed} passed, {activeSelectedMetrics.tests.failed} failed, {activeSelectedMetrics.tests.skipped} skipped
                </p>
              )}
              {(activeSelectedMetrics?.findings ?? 0) > 0 && (
                <p className="pipeline-pending" style={{ marginBottom: 8 }}>
                  <ShieldAlert size={13} /> {activeSelectedMetrics?.findings} security finding(s) recorded
                </p>
              )}
              <div className="pipeline-filters" style={{ marginTop: 8 }}>
                <Button size="small" variant="outline" onClick={() => { setStage(activeSelected.id); setTab('Logs') }}><Terminal size={13} /> View logs</Button>
                {activeSelectedSpec.adapter === 'test' && <Button size="small" variant="outline" onClick={() => setTab('Test results')}>View test report</Button>}
                {activeSelectedSpec.adapter === 'scan' && <Button size="small" variant="outline" onClick={() => setTab('Security')}>View findings</Button>}
                {(activeSelectedMetrics?.artifacts ?? 0) > 0 && <Button size="small" variant="outline" onClick={() => setTab('Artifacts')}>View artifacts</Button>}
                {(['failed', 'blocked', 'timed_out'].includes(activeSelected.status) || activeSelectedSpec.adapter === 'scan' || (activeSelectedMetrics?.findings ?? 0) > 0) && (
                  <Button size="small" variant="outline" disabled={startInvestigation.isPending}
                    onClick={() => handleLaunchAgent(activeSelectedSpec.name, activeSelected.failedSteps[0] ?? activeSelected.failure ?? undefined)}>
                    <Sparkles size={13} /> {startInvestigation.isPending ? 'Launching…' : 'Launch Agent'}
                  </Button>
                )}
              </div>
              {caps?.rerun_stage_reason && (
                <p className="muted" style={{ fontSize: 11, marginTop: 10 }}>{caps.rerun_stage_reason}</p>
              )}
            </aside>
          )}
        </div>
      </section>

      <section className="panel"><nav className="pipeline-tabs" aria-label="Execution details" role="tablist">
        {tabs.map(label => <button key={label} type="button" role="tab" aria-selected={tab === label}
          onClick={() => setTab(label)}>{label}</button>)}</nav>
        <div className="pipeline-tab-content" role="tabpanel" aria-label={tab}>
          {tab === 'Overview' && <div className="pipeline-stages-list">
            {executableStages.map(item => {
              return <button key={item.id} type="button" onClick={() => setStage(item.id)} aria-pressed={item.id === activeSelected?.id}>
                <strong>{item.spec?.name ?? item.key}</strong><small>{item.spec?.service} · {item.totalSteps > 0 ? `${item.completedSteps}/${item.totalSteps} steps` : `${item.attempt_count} attempts`}</small>
                <StatusPill status={item.status} findings={metricsByStage[item.id]?.findings ?? 0} /></button>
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
              <div>Attempt {item.number}<small>{resolvedStages.find(row => row.id === item.stage_id)?.key}</small></div>
              <div><StatusPill status={item.status} /></div><div>{item.reason}</div><span>{dateLabel(item.created_at)}</span></div>)}</>}
          {tab === 'Security' && <ExecutionSecurity path={path} />}
          {tab === 'AI analysis' && <RunAiAnalysis projectId={projectId} runId={runId} />}
          {tab === 'Compare' && <ComparePane base={base} runId={runId} />}
        </div>
      </section>
    </div>
  </>
}
