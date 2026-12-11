import { useQuery } from '@tanstack/react-query'
import { ArrowUpRight, Sparkles } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { builder, dateLabel, request } from '@/api'
import { Empty, Failure, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { aiPath, detailUrl, finalStates, label, useStartInvestigation, type Investigation, type Items } from './data'
import { RelatedRemediation } from '@/remediation/panels'
import './styles.css'

export function AiStatus({ status }: { status: string }) {
  return <span className="ai-status" data-state={status}><i aria-hidden />{label(status)}</span>
}

export function InvestigateButton({ projectId, runId, findingId, question, intent, text = 'Investigate with AI' }: {
  projectId: string; runId?: string; findingId?: string; question?: string; intent?: 'manual' | 'readiness'; text?: string
}) {
  const { workspace } = useWorkspace()
  const navigate = useNavigate()
  const start = useStartInvestigation()
  if (!builder(workspace.role)) return null
  return <><Button size="small" variant="outline" disabled={start.isPending}
    onClick={() => start.mutate({ projectId, run_id: runId, finding_id: findingId, question, intent },
      { onSuccess: result => navigate(detailUrl(workspace.id, result)) })}>
    <Sparkles size={15} />{start.isPending ? 'Starting investigation…' : text}</Button>
    {start.error && <Failure error={start.error} />}</>
}

export function RunAiAnalysis({ projectId, runId }: { projectId: string; runId: string }) {
  const { workspace } = useWorkspace()
  const path = aiPath(workspace.id, projectId)
  const query = useQuery({ queryKey: ['ai', workspace.id, projectId, 'run', runId],
    queryFn: () => request<Items<Investigation>>(path + '/investigations?run_id=' + runId), refetchInterval: 6500 })
  const investigation = query.data?.items[0]
  const detail = useQuery({ queryKey: ['ai', workspace.id, projectId, investigation?.id],
    enabled: Boolean(investigation?.id), queryFn: () => request<Investigation>(path + '/investigations/' + investigation?.id),
    refetchInterval: result => result.state.data && finalStates.includes(result.state.data.state) ? false : 3500 })
  return <section className="ai-run-panel">
    <div className="ai-section-heading"><div><h3>AI investigations</h3>
      <p className="muted">Review recorded evidence and suggested validation for this execution.</p></div>
      <div className="ai-button-group"><InvestigateButton projectId={projectId} runId={runId} />
        <InvestigateButton projectId={projectId} runId={runId} intent="readiness" text="Evaluate release readiness" /></div></div>
    {query.isPending && <Skeleton />}
    {query.error && <Failure error={query.error} />}
    {query.data?.items.length === 0 && <Empty icon={Sparkles} title="No investigation yet"
      detail="Start an investigation to review the evidence from this execution." />}
    {detail.data?.result?.sections.map(section => <div className="ai-callout" key={section.agent}>
      <strong>{label(section.agent)} · {section.problem}</strong>
      <p>{section.hypotheses[0]?.description ?? section.missing_information[0] ?? 'Review the investigation for evidence.'}</p>
      {!!section.recommendations.length && <p>{section.recommendations[0].action}</p>}</div>)}
    <RelatedRemediation project={projectId} run={runId} />
    {query.data?.items.map(job => <Link className="ai-record" to={detailUrl(workspace.id, job)} key={job.id}>
      <span><strong>{label(job.trigger)} investigation</strong><small>{dateLabel(job.created_at)}</small></span>
      <AiStatus status={job.state} /><ArrowUpRight size={15} />
    </Link>)}
  </section>
}
