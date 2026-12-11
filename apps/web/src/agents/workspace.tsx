import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, ArrowLeft, ArrowUpRight, Bot, CircleCheck, Clock, Database, FileText, History, Search, Send,
  Settings2, ShieldCheck, Sparkles, Workflow } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl, type Project } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/dialog'
import { useWorkspace } from '@/pages'
import { aiPath, detailUrl, finalStates, label, totalTokens, useAiOverview, useInvestigation, useStartInvestigation,
  type AiEvent, type Evidence, type Investigation, type Items, type Section } from './data'
import { AgentGraph } from './graph'
import { AiStatus } from './panels'
import { GenerateRemediation } from '@/remediation/panels'
import './styles.css'

function useProjects() {
  const { workspace } = useWorkspace()
  return useQuery({ queryKey: ['projects', workspace.id], queryFn: () => request<Project[]>(scope(workspace.id) + '/projects') })
}

function ProjectPicker({ value, change }: { value: string; change: (id: string) => void }) {
  const projects = useProjects()
  return <label>Project<select aria-label="Project" value={value} onChange={event => change(event.target.value)}>
    <option value="">Choose a project</option>
    {projects.data?.filter(project => !project.archived_at).map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
  </select>{projects.error && <Failure error={projects.error} />}</label>
}

function EvidenceLink({ entry, projectId, runId }: { entry: Evidence; projectId: string; runId?: string | null }) {
  const { workspace } = useWorkspace()
  const source = entry.source
  if (!entry.available || !source) return <span className="muted">Evidence unavailable</span>
  const base = workspaceUrl(workspace.id, '/projects/' + projectId)
  const sourceRun = source.run_id ?? (source.kind === 'run' ? source.id : runId)
  const report = workspaceUrl(workspace.id, '/security?tab=reports&report=' + source.id)
  const finding = workspaceUrl(workspace.id, '/security?finding=' + source.id)
  const targets: Record<string, string> = { report, finding, memory: workspaceUrl(workspace.id, '/agents/memory?project=' + projectId),
    project: base, detection: base }
  const executionTab: Record<string, string> = { log: 'Logs', test: 'Test results', artifact: 'Artifacts',
    execution_event: 'Execution events', file: 'Configuration' }
  const href = targets[source.kind] ?? (sourceRun ? base + '/executions/' + sourceRun +
    (executionTab[source.kind] ? '?tab=' + encodeURIComponent(executionTab[source.kind]) : '') : base)
  return <Link className="section-link" to={href}>{label(source.kind)} evidence <ArrowUpRight size={13} /></Link>
}

function Analysis({ section, records, projectId, runId }: { section: Section; records: Evidence[]; projectId: string; runId?: string | null }) {
  return <article className="ai-analysis">
    <div className="ai-section-heading"><h3>{label(section.agent)} agent</h3><AiStatus status={section.status} /></div>
    <p className="ai-analysis-title">{section.problem}</p>
    {section.observations.length > 0 && <div className="ai-observations"><h4><ShieldCheck size={15} /> Confirmed observations</h4>
      {section.observations.map(({ evidence_id, fact }, index) => {
        const entry = records.find(row => row.id === evidence_id)
        return <div key={evidence_id + fact + index}><span>{label(fact)} · {entry?.available ? String(entry.facts[fact]) : 'Unavailable'}</span>
          {entry && <EvidenceLink entry={entry} projectId={projectId} runId={runId} />}</div>
      })}</div>}
    {section.hypotheses.length > 0 && <div className="ai-hypotheses"><h4>Potential causes</h4>
      <ul>{section.hypotheses.map((item, index) => <li key={index}>{item.description}</li>)}</ul></div>}
    {section.recommendations.length > 0 && <div><h4>Recommendations</h4>
      <ol>{section.recommendations.map((item, index) => <li key={index}>
        <strong>{item.action}</strong>{item.expected_outcome && <small>{item.expected_outcome}</small>}
        {!!item.required_checks.length && <small>Verification · {item.required_checks.map(label).join(', ')}</small>}
        {item.risks.map(risk => <small key={risk}>Risk · {risk}</small>)}
        {item.evidence_ids.map(id => {
          const entry = records.find(record => record.id === id)
          return entry && <EvidenceLink key={id} entry={entry} projectId={projectId} runId={runId} />
        })}
      </li>)}</ol></div>}
    {section.missing_information.length > 0 && <div className="ai-insufficient"><h4>Missing information</h4>
      <ul>{section.missing_information.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
  </article>
}

function ActivityRow({ event }: { event: AiEvent }) {
  const tool = typeof event.payload.tool === 'string' ? event.payload.tool : ''
  const state = typeof event.payload.state === 'string' ? event.payload.state : ''
  return <li><span className="ai-timeline-dot" /><div><strong>{event.agent ? label(event.agent) : 'Orchestrator'}</strong>
    <small>{label(tool || state || event.kind.replace('.', ' '))}</small></div><time>{dateLabel(event.created_at)}</time></li>
}

function reportSections(job: Investigation | undefined): Section[] {
  return job?.result?.sections ?? job?.tasks?.flatMap(task => task.result
    ? [{ ...task.result, agent: task.agent }] : []) ?? []
}

export function AgentsDashboard() {
  const { workspace } = useWorkspace()
  const [projectId, setProject] = useState('')
  const navigate = useNavigate()
  const query = useAiOverview()
  const start = useStartInvestigation()
  const data = query.data
  const root = workspaceUrl(workspace.id, '/agents')
  const totals = [
    ['Investigations', data ? Object.values(data.counts).reduce((sum, value) => sum + value, 0) : '–', Workflow],
    ['Active agents', data?.active_agents ?? '–', Activity],
    ['Completed', data?.counts.completed ?? 0, CircleCheck],
    ['Failed', data?.counts.failed ?? 0, History],
    ['Pending recommendations', data?.recent_recommendations ?? 0, ShieldCheck],
    ['Average duration', data?.average_recent_seconds == null ? '–' : Math.round(data.average_recent_seconds) + 's', Clock],
  ] as const
  return <div className="ai-page">
    <PageHeading title="AI Agents" description="Investigate delivery failures with scoped evidence and specialized agents."
      actions={<div className="ai-button-group"><Button asChild variant="outline"><Link to={root + '/assistant'}>
        <Bot size={16} /> Assistant</Link></Button>
        {manager(workspace.role) && <Button asChild variant="outline"><Link to={root + '/settings'}><Settings2 size={16} /> Provider settings</Link></Button>}</div>} />
    {query.error && <Failure error={query.error} />}
    <div className="ai-metrics">{totals.map(([name, value, Icon]) => <article key={name} className="panel ai-metric">
      <div><span>{name}</span><Icon size={16} /></div><strong>{typeof value === 'number' ? value.toLocaleString() : value}</strong></article>)}</div>
    <div className="ai-overview-grid">
      <section className="panel ai-overview-card">
        <header className="panel-header"><div><h2>Recent investigations</h2><p>Scoped activity across accessible projects.</p></div>
          {data && <AiStatus status={data.enabled ? 'enabled' : 'unconfigured'} />}</header>
        {builder(workspace.role) && <form className="ai-quick-start" onSubmit={event => {
          event.preventDefault(); start.mutate({ projectId }, { onSuccess: job => navigate(detailUrl(workspace.id, job)) })
        }}><ProjectPicker value={projectId} change={setProject} /><Button disabled={!projectId || start.isPending}>
          <Sparkles size={15} /> Start investigation</Button></form>}
        {start.error && <Failure error={start.error} />}
        {query.isPending ? <Skeleton /> : !data?.items.length ? <Empty icon={Search} title="No investigations recorded"
          detail="Select a project or start from a pipeline execution." /> : data.items.map(row => <Link key={row.id} className="ai-record"
          to={detailUrl(workspace.id, row)}><span><strong>{label(row.trigger)} investigation</strong>
            <small>{dateLabel(row.created_at)}{row.model.model ? ' · ' + row.model.model : ''}</small></span>
            <AiStatus status={row.state} /><ArrowUpRight size={15} /></Link>)}
      </section>
      <section className="panel ai-overview-card"><header className="panel-header"><div><h2>Evidence and usage</h2>
        <p>Validation outcomes and recorded model tokens.</p></div><ShieldCheck size={19} /></header>
        <dl className="ai-stats"><div><dt>Accepted outputs</dt><dd>{data?.validation['validation.accepted'] ?? 0}</dd></div>
          <div><dt>Rejected outputs</dt><dd>{data?.validation['validation.rejected'] ?? 0}</dd></div>
          <div><dt>Recent model tokens</dt><dd>{(data?.recent_tokens ?? 0).toLocaleString()}</dd></div></dl>
        <Link className="ai-record" to={root + '/memory'}><Database size={17} /><strong>Project memory</strong><ArrowUpRight size={15} /></Link>
      </section>
    </div>
  </div>
}

export function InvestigationPage() {
  const { projectId = '', investigationId = '' } = useParams()
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [selected, setAgent] = useState('')
  const overview = useAiOverview()
  const { query, evidence, events, path } = useInvestigation(projectId, investigationId)
  const cancel = useMutation({ mutationFn: () => request(path + '/cancel', { method: 'POST', csrf: user.csrf_token }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) } })
  const review = useMutation({ mutationFn: (decision: 'accepted_for_review' | 'rejected') => request(path + '/decision',
    { method: 'POST', csrf: user.csrf_token, body: { decision } }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) } })
  if (query.isPending) return <Skeleton />
  if (query.error) return <Failure error={query.error} />
  const job = query.data
  const tasks = job.tasks ?? []
  const target = tasks.find(task => task.agent === selected)
  const definition = overview.data?.definitions.find(agent => agent.id === selected)
  const ready = finalStates.includes(job.state)
  const records = evidence.data?.items ?? []
  const sections = reportSections(job)
  const stageEvents = events.filter(event => event.agent === selected)
  const root = workspaceUrl(workspace.id, '/agents')
  return <div className="ai-page">
    <Link className="section-link ai-back" to={root}><ArrowLeft size={15} /> AI Agents</Link>
    <PageHeading title="Investigation workspace" description={job.question || `${label(job.trigger)} investigation · ${dateLabel(job.created_at)}`}
      actions={<div className="ai-button-group"><AiStatus status={job.state} />
        {job.state === 'completed' && job.run_id && <GenerateRemediation project={projectId} investigation={job.id} />}{builder(workspace.role) && !ready &&
        <Button size="small" variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel</Button>}
        {job.run_id && <Button asChild variant="outline" size="small"><Link to={workspaceUrl(workspace.id,
          `/projects/${projectId}/executions/${job.run_id}?tab=AI%20analysis`)}>Open execution<ArrowUpRight size={14} /></Link></Button>}</div>} />
    {cancel.error && <Failure error={cancel.error} />}
    {job.error && <div className="ai-callout" role="status">{label(job.error)}{job.error === 'provider_not_configured' && manager(workspace.role) &&
      <Link className="section-link" to={root + '/settings'}>Configure provider <ArrowUpRight size={14} /></Link>}</div>}
    <section className="panel"><header className="panel-header"><div><h2>Orchestration</h2><p>
      {job.model.model ? `${label(job.model.provider ?? '')} · ${job.model.model} · ${totalTokens(job.usage)} recorded tokens` : 'No model assigned'}
    </p></div></header><AgentGraph tasks={tasks} events={events} finished={ready} pick={setAgent} /></section>
    <div className="ai-investigation-grid">
      <section className="panel ai-work-panel"><header><h2>Timeline</h2><small>{events.length} events</small></header>
        {tasks.map(task => <button className="ai-task" key={task.agent} onClick={() => setAgent(task.agent)}>
          <span>{label(task.agent)}</span><AiStatus status={task.state} /></button>)}
        {events.length ? <ol className="ai-timeline">{events.slice(-28).reverse().map(event => <ActivityRow key={event.id} event={event} />)}</ol>
          : <p className="muted">Waiting for recorded events.</p>}</section>
      <section className="panel ai-work-panel"><header><h2>Analysis</h2>{job.result && <AiStatus status={job.result.status} />}</header>
        {sections.map(section => <Analysis key={section.agent} section={section} records={records} projectId={projectId} runId={job.run_id} />)}
        {!sections.length && <Empty icon={Bot} title={ready ? 'No validated analysis' : 'Investigation in progress'}
          detail={ready ? 'The timeline shows the recorded reason.' : 'Validated observations and recommendations appear here.'} />}
        {manager(workspace.role) && ready && job.result?.status === 'analyzed' && <div className="ai-button-group">
          <Button size="small" variant="outline" disabled={review.isPending}
            onClick={() => review.mutate('accepted_for_review')}>Accept for review</Button>
          <Button size="small" variant="outline" disabled={review.isPending}
            onClick={() => review.mutate('rejected')}>Reject recommendation</Button>
          {review.isSuccess && <span role="status">Review recorded.</span>}
          {review.error && <Failure error={review.error} />}</div>}</section>
      <section className="panel ai-work-panel"><header><h2>Evidence</h2><small>{records.length} records</small></header>
        {evidence.error && <Failure error={evidence.error} />}
        {records.map(entry => <article className="ai-evidence-item" key={entry.id}>
          <EvidenceLink entry={entry} projectId={projectId} runId={job.run_id} />
          <span>{label(entry.tool)}</span><code>{entry.id.slice(0, 8)}</code>
          {typeof entry.facts.code_excerpt === 'string' && <pre><code>{entry.facts.code_excerpt}</code></pre>}
        </article>)}
        {!records.length && <p className="muted">Evidence appears after a tool completes.</p>}</section>
    </div>
    <Modal open={Boolean(target)} onOpenChange={open => { if (!open) setAgent('') }}
      title={label(selected) + ' agent'} description="Recorded task state and tool activity.">
      <div className="ai-drawer">
        {target && <><AiStatus status={target.state} /><p>{definition?.responsibility}</p>
          <dl className="ai-stats"><div><dt>Investigation</dt><dd>{job.id.slice(0, 8)}</dd></div>
            <div><dt>Model</dt><dd>{job.model.model ?? 'Unavailable'}</dd></div>
            <div><dt>Tokens</dt><dd>{totalTokens(target.usage)}</dd></div>
            <div><dt>Duration</dt><dd>{target.started_at && target.completed_at
              ? Math.round((Date.parse(target.completed_at) - Date.parse(target.started_at)) / 1000) + 's' : '–'}</dd></div></dl>
          {target.error && <p role="status">{label(target.error)}</p>}
          <h3>Authorized tools</h3><ul>{definition?.tools.map(tool => <li key={tool}>{label(tool)}</li>)}</ul>
          <h3>Recorded activity</h3><ol className="ai-timeline">{stageEvents.map(event => <ActivityRow key={event.id} event={event} />)}</ol>
          {target.result && <Analysis section={{ ...target.result, agent: selected }} records={records} projectId={projectId} runId={job.run_id} />}</>}
      </div></Modal>
  </div>
}

export function AssistantPage() {
  const { workspace } = useWorkspace()
  const [parameters, setParameters] = useSearchParams()
  const projectId = parameters.get('project') ?? ''
  const runId = parameters.get('run') ?? ''
  const [question, setQuestion] = useState('')
  const [opened, setJob] = useState('')
  const [conversation, setConversation] = useState('')
  const start = useStartInvestigation()
  const active = useInvestigation(projectId, opened)
  const items = useQuery({ queryKey: ['ai', workspace.id, projectId, 'conversations'], enabled: Boolean(projectId),
    queryFn: () => request<Items<import('./data').Investigation>>(aiPath(workspace.id, projectId) + '/conversations') })
  const runs = useQuery({ queryKey: ['ai', workspace.id, projectId, 'run-options'], enabled: Boolean(projectId),
    queryFn: () => request<Items<{ id: string; status: string; created_at: string }>>(scope(workspace.id) + '/projects/' + projectId + '/executions') })
  const job = active.query.data
  const suggestions = ['Why did my pipeline fail?', 'What is blocking my release?', 'Which dependency is vulnerable?']
  const pending = start.isPending || (!!opened && (!job || !finalStates.includes(job.state)))
  return <div className="ai-page"><PageHeading title="AI Assistant" description="Ask about a specific project or execution and follow the cited evidence." />
    <div className="ai-assistant-grid">
      <section className="panel ai-work-panel"><header><h2>Context</h2></header>
        <ProjectPicker value={projectId} change={id => { setParameters(id ? { project: id } : {}); setJob(''); setConversation('') }} />
        <label>Pipeline execution<select disabled={!projectId} value={runId} onChange={event => {
          setParameters(event.target.value ? { project: projectId, run: event.target.value } : { project: projectId })
          setJob(''); setConversation('')
        }}><option value="">Project only</option>{runs.data?.items.map(run =>
          <option key={run.id} value={run.id}>{label(run.status)} · {dateLabel(run.created_at)}</option>)}</select></label>
        <h3>History</h3>
        {items.data?.items.map(row => <button className="ai-history" key={row.id} onClick={() => {
          setParameters(row.run_id ? { project: projectId, run: row.run_id } : { project: projectId })
          setConversation(row.conversation_id ?? ''); setJob(row.id)
        }}>{row.question || 'Investigation'}<small>{dateLabel(row.created_at)}</small></button>)}
        {!items.data?.items.length && <p className="muted">No conversation history.</p>}
      </section>
      <section className="panel ai-work-panel ai-assistant-thread"><header><h2>Conversation</h2>{job && <AiStatus status={job.state} />}</header>
        {!job && <div className="ai-assistant-empty"><Bot size={29} /><h3>What are you investigating?</h3>
          <div>{suggestions.map(value => <Button type="button" size="small" variant="outline" key={value}
            onClick={() => setQuestion(value)}>{value}</Button>)}</div></div>}
        {job?.question && <div className="ai-question">{job.question}</div>}
        {job?.error && <p className="ai-callout">{label(job.error)}</p>}
        {reportSections(job).map(section => <Analysis key={section.agent} section={section} projectId={projectId} runId={runId}
          records={active.evidence.data?.items ?? []} />)}
        {job && <Link className="section-link" to={detailUrl(workspace.id, job)}>Open investigation <ArrowUpRight size={14} /></Link>}
        {pending && <p role="status" className="muted">{active.events.at(-1)?.agent
          ? `${label(active.events.at(-1)!.agent!)} · ${label(active.events.at(-1)!.kind.replace('.', ' '))}`
          : 'Waiting for investigation events…'}</p>}
        {start.error && <Failure error={start.error} />}
        {active.query.error && <Failure error={active.query.error} />}
        <form className="ai-composer" onSubmit={event => {
          event.preventDefault()
          start.mutate({ projectId, run_id: runId || undefined, question, intent: 'assistant', conversation_id: conversation || undefined },
            { onSuccess: row => { setJob(row.id); setConversation(row.conversation_id ?? ''); setQuestion('') } })
        }}><label>Ask about your project<textarea maxLength={500} value={question} onChange={event => setQuestion(event.target.value)}
          placeholder="Ask about evidence, failures, or release readiness" /></label>
          <Button disabled={!builder(workspace.role) || !projectId || !question.trim() || pending}><Send size={15} /> Ask</Button></form>
      </section>
    </div>
  </div>
}

interface MemoryRow { id: string; content: string; origin: string; collection: string; embedding_model: string | null;
  revision: string; expires_at: string }
export function MemoryPage() {
  const { workspace, user } = useWorkspace()
  const [parameters, setParameters] = useSearchParams()
  const projectId = parameters.get('project') ?? ''
  const [showIngest, setShowIngest] = useState(false)
  const path = aiPath(workspace.id, projectId) + '/memory'
  const query = useQuery({ queryKey: ['ai', workspace.id, projectId, 'memory'], enabled: Boolean(projectId),
    queryFn: () => request<Items<MemoryRow>>(path), refetchInterval: 10000 })
  const write = useMutation({ mutationFn: (body: object) => request(path, { method: 'POST', csrf: user.csrf_token, body }),
    onSuccess: () => { setShowIngest(false); void query.refetch() } })
  const remove = useMutation({ mutationFn: (id: string) => request(path + '/' + id, { method: 'DELETE', csrf: user.csrf_token }),
    onSuccess: () => { void query.refetch() } })
  return <div className="ai-page"><PageHeading title="Project memory" description="Inspect scoped documents and confirmed execution facts." />
    <section className="panel ai-work-panel">
      <header><ProjectPicker value={projectId} change={id => setParameters(id ? { project: id } : {})} />
        {manager(workspace.role) && <Button disabled={!projectId} size="small" onClick={() => setShowIngest(!showIngest)}>
          <FileText size={15} /> Add reviewed document</Button>}</header>
      {showIngest && <form className="stack-form" onSubmit={event => {
        event.preventDefault(); const payload = new FormData(event.currentTarget)
        write.mutate({ collection: payload.get('collection'), title: payload.get('title'), text: payload.get('text') })
      }}><label>Collection<select name="collection"><option value="project_docs">Project documentation</option>
        <option value="scanner_docs">Scanner documentation</option><option value="tool_docs">Tool documentation</option>
        <option value="advisories">Advisories</option></select></label><label>Document title<input name="title" maxLength={100} required /></label>
        <label>Reviewed content<textarea name="text" maxLength={7500} required /></label>
        <Button disabled={write.isPending}>Index document</Button></form>}
      {(write.error || remove.error || query.error) && <Failure error={write.error ?? remove.error ?? query.error} />}
      {query.data?.items.map(row => <article className="ai-evidence-item" key={row.id}><strong>{row.origin}</strong>
        <small>{label(row.collection)} · {row.embedding_model ?? 'Keyword indexed'} · Expires {dateLabel(row.expires_at)}</small>
        <p>{row.content}</p>
        {manager(workspace.role) && <Button variant="outline" size="small" disabled={remove.isPending}
          onClick={() => remove.mutate(row.id)}>Remove</Button>}</article>)}
      {projectId && !query.data?.items.length && !query.isPending && <Empty icon={Database} title="No project memory yet"
        detail="Add reviewed documentation or complete an investigation with confirmed evidence." />}
    </section></div>
}
