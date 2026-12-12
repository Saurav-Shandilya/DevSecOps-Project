import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { DeploymentApprovals } from '@/delivery/workspace'
import { ArrowLeft, ArrowUpRight, CheckCircle2, Clock, Download, FileCode2, GitBranch, ShieldCheck, Wrench } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { dateLabel, manager, request, scope, workspaceUrl, type Member } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { RemediationDiff } from '@/pipelines/editor'
import { detailUrl, label, projectPath, type Activity, type Approval, type ApprovalDetail, type Attempt, type Comparison,
  type Detail, type ItemList, type Proposal } from './data'
import { GenerateRemediation } from './panels'
import './styles.css'

function Status({ value }: { value: string }) {
  return <span className="ai-status remediation-status" data-state={value}><i aria-hidden />{label(value)}</span>
}

export function RemediationDashboard() {
  const { workspace } = useWorkspace()
  const path = scope(workspace.id) + '/remediation'
  const overview = useQuery({ queryKey: ['remediation', workspace.id, 'overview'],
    queryFn: () => request<{ states: Record<string, number>; approvals: Record<string, number>; activity: Activity[];
      average_seconds: number | null; findings_awaiting: number }>(path + '/overview'), refetchInterval: 8000 })
  const proposals = useQuery({ queryKey: ['remediation', workspace.id, 'proposals'],
    queryFn: () => request<ItemList<Proposal>>(path + '/proposals'), refetchInterval: 8000 })
  const data = overview.data
  const state = data?.states ?? {}
  const approval = data?.approvals ?? {}
  return <div className="remediation-page">
    <PageHeading title="Remediation" description="Review proposed fixes and follow their independent validation."
      actions={<Button asChild variant="outline"><Link to={workspaceUrl(workspace.id, '/approvals')}><ShieldCheck size={16} />Approval Center</Link></Button>} />
    {(overview.error || proposals.error) && <Failure error={overview.error || proposals.error} />}
    {overview.isPending && <Skeleton />}
    {data && <div className="remediation-metrics">
      {[
        ['Open proposals', (state.generating ?? 0) + (state.pending_review ?? 0) + (state.approved ?? 0) + (state.validating ?? 0)],
        ['Pending approvals', approval.pending ?? 0], ['Approved proposals', (state.approved ?? 0) + (state.validating ?? 0) +
          (state.verified ?? 0) + (state.unresolved ?? 0) + (state.incomplete ?? 0)],
        ['Rejected proposals', state.rejected ?? 0], ['Verified fixes', state.verified ?? 0],
        ['Failed remediations', state.unresolved ?? 0], ['Average duration', data.average_seconds === null ? '—' : Math.round(data.average_seconds) + ' s'],
        ['Findings awaiting review', data.findings_awaiting],
      ].map(([name, value]) => <div className="panel remediation-metric" key={name}><small>{name}</small><strong>{value}</strong></div>)}
    </div>}
    <div className="remediation-dashboard-grid">
      <section className="panel"><header className="panel-header"><h2>Proposals</h2></header>
        {proposals.data?.items.length === 0 && <Empty icon={Wrench} title="No proposals yet" detail="Open a completed investigation to generate a proposal." />}
        {proposals.data?.items.map(row => <Link className="remediation-row" key={row.id} to={detailUrl(workspace.id, row.project_id, row.id)}>
          <FileCode2 size={17} /><span><strong>{label(row.category)} remediation</strong><small>{row.issue.rule ?? row.issue.stage ?? dateLabel(row.created_at)}</small></span>
          <Status value={row.state} /><ArrowUpRight size={15} /></Link>)}
      </section>
      <section className="panel"><header className="panel-header"><h2>Recent activity</h2></header>
        {data?.activity.length === 0 && <p className="remediation-body muted">Activity appears as proposals and reviews progress.</p>}
        {data?.activity.map(row => <div className="remediation-row" key={row.id}><Clock size={15} /><span><strong>{label(row.kind)}</strong>
          <small>{dateLabel(row.created_at)}</small></span>{row.proposal_id && <Link className="section-link"
          to={detailUrl(workspace.id, row.project_id, row.proposal_id)} aria-label="Open proposal"><ArrowUpRight size={15} /></Link>}</div>)}
      </section>
    </div>
  </div>
}

function ReviewActions({ approval, reviewerCount }: { approval: Approval; reviewerCount?: number }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [comment, setComment] = useState('')
  const path = projectPath(workspace.id, approval.project_id) + '/approvals/' + approval.id
  const review = useMutation({
    mutationFn: async (action: string) => {
      const result = action === 'apply' ? approval : await request<Approval>(path + '/decisions', {
        method: 'POST', csrf: user.csrf_token, body: { action, comment },
      })
      if ((action === 'approve' || action === 'apply') && result.state === 'approved' && result.kind === 'apply_patch') {
        return request<Attempt>(path + '/apply', { method: 'POST', csrf: user.csrf_token })
      }
      return null
    },
    onSettled: () => { void client.invalidateQueries({ queryKey: ['remediation', workspace.id] }) },
  })
  if (!manager(workspace.role) || !['pending', 'approved'].includes(approval.state)) return null
  return <div className="stack-form remediation-actions">
    {reviewerCount && <small className="muted">Required reviewers {reviewerCount}</small>}
    <label>Review comment<textarea value={comment} onChange={event => setComment(event.target.value)} maxLength={500} /></label>
    {approval.state === 'pending' && <><Button disabled={review.isPending} onClick={() => review.mutate('approve')}>
      <CheckCircle2 size={16} />{approval.kind === 'apply_patch' ? 'Approve and apply' : 'Approve request'}</Button>
      <Button variant="outline" disabled={review.isPending || !comment.trim()} onClick={() => review.mutate('reject')}>Reject proposal</Button>
      {approval.kind === 'apply_patch' && <Button variant="outline" disabled={review.isPending || !comment.trim()}
        onClick={() => review.mutate('revise')}>Request revision</Button>}</>}
    {approval.state === 'approved' && <Button disabled={review.isPending} onClick={() => review.mutate('apply')}>Apply approved patch</Button>}
    <Button variant="outline" disabled={review.isPending || !comment.trim()} onClick={() => review.mutate('revoke')}>Revoke approval</Button>
    {review.error && <Failure error={review.error} />}
    {review.data?.operation.reason && <p role="status">{label(review.data.operation.reason)}</p>}
  </div>
}

export function ProposalPage() {
  const { projectId = '', proposalId = '' } = useParams()
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [sideBySide, setSideBySide] = useState(true)
  const [copyStatus, setCopyStatus] = useState('')
  const path = projectPath(workspace.id, projectId) + '/proposals/' + proposalId
  const result = useQuery({ queryKey: ['remediation', workspace.id, 'proposal', projectId, proposalId],
    queryFn: () => request<Detail>(path), refetchInterval: 4500 })
  const cancel = useMutation({
    mutationFn: () => request(path + '/cancel', { method: 'POST', csrf: user.csrf_token }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['remediation', workspace.id] }) },
  })
  const syncPr = useMutation({
    mutationFn: () => request(path + '/sync-pr', { method: 'POST', csrf: user.csrf_token }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['remediation', workspace.id] }) },
  })
  if (result.isPending) return <Skeleton />
  if (result.error) return <Failure error={result.error} />
  const row = result.data
  const patch = row.patch
  const investigation = workspaceUrl(workspace.id, '/agents/' + projectId + '/' + row.investigation_id)
  const execution = (id: string) => workspaceUrl(workspace.id, '/projects/' + projectId + '/executions/' + id)
  return <div className="remediation-page">
    <Link className="section-link" to={workspaceUrl(workspace.id, '/remediation')}><ArrowLeft size={15} />Remediation</Link>
    <PageHeading title={label(row.category) + ' remediation'} description={row.issue.rule ?? row.issue.reason ?? row.issue.stage ?? "Review the recorded issue and proposed patch."}
      actions={<div className="remediation-toolbar"><Status value={row.state} />
        {row.state === 'generating' && manager(workspace.role) && <Button variant="outline" size="small"
          disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel generation</Button>}</div>} />
    {cancel.error && <Failure error={cancel.error} />}
    {row.reason && <p className="panel remediation-body" role="status">{label(row.reason)}</p>}
    <div className="remediation-detail-grid">
      <section className="panel"><header className="panel-header"><h2>Issue and evidence</h2></header>
        <div className="remediation-body remediation-stack">
          <Link to={execution(row.original_run_id)} className="section-link">Original execution <ArrowUpRight size={14} /></Link>
          <Link to={investigation} className="section-link">View evidence <ArrowUpRight size={14} /></Link>
          {row.finding_id && <Link to={workspaceUrl(workspace.id, '/security?finding=' + row.finding_id)} className="section-link">Open finding</Link>}
          {patch && <><h3>Root-cause hypothesis</h3><p>{patch.plan.hypothesis}</p><h3>Generating agent</h3>
            <p>Remediation · {patch.model.model}</p></>}
          <h3>Activity</h3>
          {row.events.map(event => <div className="remediation-timeline" key={event.id}><strong>{label(event.kind)}</strong>
            <small>{dateLabel(event.created_at)}</small></div>)}
        </div>
      </section>
      <section className="panel remediation-editor"><header className="panel-header"><div><h2>Proposed changes</h2>
        {patch && <p><code>{patch.base_sha.slice(0, 12)}</code> · revision {patch.number}</p>}</div></header>
        {patch ? <><div className="remediation-toolbar"><span><FileCode2 size={15} />{patch.validation.path}</span>
          <label>Diff mode<select value={sideBySide ? 'split' : 'inline'} onChange={event => setSideBySide(event.target.value === 'split')}>
            <option value="split">Side by side</option><option value="inline">Inline</option></select></label></div>
          <RemediationDiff original={patch.validation.original} modified={patch.validation.modified}
            path={patch.validation.path} dark={user.theme === 'dark'} sideBySide={sideBySide} />
          <div className="remediation-body remediation-toolbar">
            <Button asChild size="small" variant="outline"><a href={'/api/v1' + path + '/patch'}><Download size={15} />Download patch</a></Button>
            <Button size="small" variant="outline" onClick={() => { void navigator.clipboard.writeText(patch.diff)
              .then(() => setCopyStatus('Patch copied'), () => setCopyStatus('Clipboard unavailable')) }}>Copy patch</Button>
            <small role="status">{copyStatus}</small>
          </div></> : <Empty icon={FileCode2} title="No validated patch" detail="The proposal must pass static validation before review." />}
        {['blocked', 'revision_requested', 'cancelled', 'incomplete', 'unresolved'].includes(row.state) &&
          <div className="remediation-body"><GenerateRemediation project={projectId} investigation={row.investigation_id} /></div>}
      </section>
      <section className="panel"><header className="panel-header"><h2>Risk and approval</h2></header>
        <div className="remediation-body remediation-stack">
          {patch && <><Status value={patch.risk} /><h3>Expected impact</h3><p>{patch.plan.expected}</p>
            {patch.plan.side_effects && <p>{patch.plan.side_effects}</p>}
            <h3>Required validation</h3><ul>{patch.plan.required_checks.map(check => <li key={check}>{label(check)}</li>)}</ul>
            <details><summary>View validation results</summary><ul>{patch.validation.checks.map(check => <li key={check}>{label(check)}</li>)}</ul></details></>}
          {row.approval && <><p>Approval <Status value={row.approval.state} /></p>
            <small className="muted">Expires {dateLabel(row.approval.expires_at)}</small><ReviewActions approval={row.approval} /></>}
          {row.attempt?.operation.branch && <p className="remediation-commit"><GitBranch size={15} /><code>{row.attempt.operation.branch}</code></p>}
          {row.attempt?.operation.remote_request && <div className="remediation-stack">
            <p>Pull request · {label(row.attempt.operation.remote_request.merged ? 'merged' : row.attempt.operation.remote_request.state)}
              {row.attempt.operation.remote_request.number ? ` (#${row.attempt.operation.remote_request.number})` : ''}</p>
            {row.attempt.operation.remote_request.url && <a className="section-link" href={row.attempt.operation.remote_request.url}
              target="_blank" rel="noreferrer">Open GitHub Pull Request <ArrowUpRight size={14} /></a>}
            {row.attempt.operation.remote_request.number && <Button size="small" variant="outline" disabled={syncPr.isPending}
              onClick={() => syncPr.mutate()}>{syncPr.isPending ? 'Syncing PR…' : 'Sync PR status'}</Button>}
            {syncPr.error && <Failure error={syncPr.error} />}
          </div>}
          {row.attempt?.validation_run_id && <><Link className="section-link" to={execution(row.attempt.validation_run_id)}>Validation execution <ArrowUpRight size={14} /></Link>
            <Link className="section-link" to={detailUrl(workspace.id, projectId, row.id) + '/comparison'}>Before and after <ArrowUpRight size={14} /></Link></>}
        </div>
      </section>
    </div>
  </div>
}

export function ApprovalCenter() {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [search, setSearch] = useSearchParams()
  const [selected, setSelected] = useState<Approval>()
  const filters = new URLSearchParams(search)
  const result = useQuery({ queryKey: ['remediation', workspace.id, 'approvals', filters.toString()],
    queryFn: () => request<ItemList<Approval>>(scope(workspace.id) + '/remediation/approvals?' + filters) })
  const projects = useQuery({ queryKey: ['remediation', workspace.id, 'projects'],
    queryFn: () => request<{ id: string; name: string }[]>(scope(workspace.id) + '/projects') })
  const approval = useQuery({ queryKey: ['remediation', workspace.id, 'approval', selected?.id], enabled: Boolean(selected),
    queryFn: () => request<ApprovalDetail>(projectPath(workspace.id, selected!.project_id) + '/approvals/' + selected!.id) })
  const reviewers = useQuery({ queryKey: ['remediation', workspace.id, 'reviewers'], enabled: manager(workspace.role),
    queryFn: () => request<Member[]>(scope(workspace.id) + '/memberships') })
  const assignment = useMutation({ mutationFn: (reviewer: string) => request(
    projectPath(workspace.id, selected!.project_id) + '/approvals/' + selected!.id + '/reviewer',
    { method: 'PUT', csrf: user.csrf_token, body: { reviewer_id: reviewer } }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['remediation', workspace.id, 'approval', selected?.id] }) } })
  const change = (name: string, value: string) => {
    const next = new URLSearchParams(search)
    if (value) next.set(name, value)
    else next.delete(name)
    setSearch(next)
  }
  const rows = result.data?.items ?? []
  const details = approval.data
  return <div className="remediation-page">
    <PageHeading title="Approval Center" description="Review critical actions, including exact patch versions and finding exceptions." />
    <DeploymentApprovals />
    <div className="panel remediation-toolbar remediation-filters">
      <label>Project<select value={search.get('project_id') ?? ''} onChange={event => change('project_id', event.target.value)}>
        <option value="">All projects</option>{projects.data?.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Risk<select value={search.get('risk') ?? ''} onChange={event => change('risk', event.target.value)}>
        <option value="">All risk levels</option>{['low', 'medium', 'high'].map(value => <option key={value} value={value}>{label(value)}</option>)}</select></label>
      <label>Agent<select value={search.get('agent') ?? ''} onChange={event => change('agent', event.target.value)}>
        <option value="">All requesters</option><option value="remediation">Remediation</option><option value="human">Human</option></select></label>
      <label>Request type<select value={search.get('kind') ?? ''} onChange={event => change('kind', event.target.value)}>
        <option value="">All requests</option>{['apply_patch', 'false_positive', 'risk_acceptance', 'temporary_suppression', 'reopen']
          .map(value => <option key={value} value={value}>{label(value)}</option>)}</select></label>
    </div>
    {(result.error || projects.error || approval.error) && <Failure error={result.error || projects.error || approval.error} />}
    <div className="remediation-dashboard-grid">
      <div className="remediation-page">
        {[true, false].map(pending => <section className="panel" key={String(pending)}>
          <header className="panel-header"><h2>{pending ? 'Pending approvals' : 'Approval history'}</h2></header>
          {rows.filter(row => (row.state === 'pending') === pending).map(row =>
            <button className="remediation-row" key={row.id} type="button" onClick={() => setSelected(row)} aria-pressed={selected?.id === row.id}>
              <ShieldCheck size={16} /><span><strong>{label(row.kind)}</strong><small>{dateLabel(row.created_at)} · {label(row.risk)} risk</small></span>
              <Status value={row.state} /><ArrowUpRight size={15} /></button>)}
          {!result.isPending && !rows.some(row => (row.state === 'pending') === pending) &&
            <p className="remediation-body muted">{pending ? 'No pending requests match the filters.' : 'No historical requests match the filters.'}</p>}
        </section>)}
      </div>
      <section className="panel"><header className="panel-header"><h2>Review details</h2></header>
        {approval.isFetching && !details && <Skeleton />}
        {details ? <div className="remediation-body remediation-stack">
          <Status value={details.state} /><h3>{label(details.kind)}</h3>
          <p>{label(details.risk)} risk · Expires {dateLabel(details.expires_at)}</p>
          {details.proposal_id && <Link className="section-link" to={detailUrl(workspace.id, details.project_id, details.proposal_id)}>
            Open exact patch and evidence <ArrowUpRight size={15} /></Link>}
          {typeof details.binding.justification === 'string' && <p>{details.binding.justification}</p>}
          {manager(workspace.role) && details.state === 'pending' && <label className="form-field">Assigned reviewer
            <select value={details.assigned_reviewer ?? ''} disabled={assignment.isPending}
              onChange={event => assignment.mutate(event.target.value)}>
              <option value="" disabled>Select reviewer</option>
              {reviewers.data?.filter(member => manager(member.role)).map(member =>
                <option key={member.user_id} value={member.user_id}>{member.name}</option>)}
            </select></label>}
          {assignment.error && <Failure error={assignment.error} />}
          <h3>Reviewer decisions</h3>
          {details.decisions.length === 0 && <p className="muted">Awaiting authorized review.</p>}
          {details.decisions.map(decision => <div className="remediation-timeline" key={decision.id}>
            <strong>{label(decision.action)}</strong><small>{dateLabel(decision.created_at)}</small><p>{decision.comment}</p></div>)}
          {details.proposal_id && details.state === 'pending'
            ? <p>Review the source diff on the proposal before approving.</p>
            : <ReviewActions key={details.id} approval={details} reviewerCount={details.required_reviewers} />}
          <h3>Audit history</h3>
          {details.events.map(event => <div className="remediation-timeline" key={event.id}><strong>{label(event.kind)}</strong>
            <small>{dateLabel(event.created_at)}</small></div>)}
        </div> : <Empty icon={ShieldCheck} title="Select a request" detail="View its approval binding, decisions, and audit history." />}
      </section>
    </div>
  </div>
}

export function ComparisonPage() {
  const { projectId = '', proposalId = '' } = useParams()
  const { workspace } = useWorkspace()
  const path = projectPath(workspace.id, projectId) + '/proposals/' + proposalId + '/comparison'
  const result = useQuery({ queryKey: ['remediation', workspace.id, 'comparison', proposalId],
    queryFn: () => request<Comparison>(path), refetchInterval: 6000 })
  if (result.isPending) return <Skeleton />
  if (result.error) return <Failure error={result.error} />
  const { before, after, verification } = result.data
  const rows = [
    ['Build status', ...[before, after].map(run => run && Object.values(run.build).map(label).join(', '))],
    ['Failed tests', ...[before, after].map(run => run && Object.keys(run.tests).length
      ? Object.values(run.tests).reduce((total, test) => total + test.failed, 0) : null)],
    ['Critical findings', before.findings.critical, after?.findings.critical],
    ['High findings', before.findings.high, after?.findings.high],
    ['Original issue', 'Detected', verification && label(verification.state)],
    ['Pipeline policy outcome', label(before.policy.run_status), after && label(after.policy.run_status)],
  ]
  return <div className="remediation-page">
    <Link className="section-link" to={detailUrl(workspace.id, projectId, proposalId)}><ArrowLeft size={15} />Proposal</Link>
    <PageHeading title="Before and after" description="Compare the recorded original and validation executions."
      actions={verification && <Status value={verification.state} />} />
    <section className="panel remediation-body">
      <div className="remediation-table-wrap"><table className="remediation-table">
        <thead><tr><th>Metric</th><th>Before</th><th>After</th></tr></thead>
        <tbody>{rows.map(([name, original, validated]) => <tr key={name}><th>{name}</th>
          <td>{original ?? 'Unavailable'}</td><td>{validated ?? 'Unavailable'}</td></tr>)}</tbody>
      </table></div>
    </section>
    <div className="remediation-dashboard-grid">{[before, after].filter(run => run !== null).map(run => <section className="panel" key={run.run_id}>
      <header className="panel-header"><h2>{run.run_id === before.run_id ? 'Original execution' : 'Validation execution'}</h2></header>
      <div className="remediation-body remediation-stack"><code>{run.commit}</code>
        <Link className="section-link" to={workspaceUrl(workspace.id, '/projects/' + projectId + '/executions/' + run.run_id)}>Execution logs and tests <ArrowUpRight size={14} /></Link>
        {Object.entries(run.scans).map(([stage, scan]) => <Link key={scan.id} className="section-link"
          to={workspaceUrl(workspace.id, '/security?tab=reports&report=' + scan.id)}>{stage} · {label(scan.status)} <ArrowUpRight size={14} /></Link>)}</div>
    </section>)}</div>
    {verification && <section className="panel"><header className="panel-header"><h2>Verification evidence</h2></header>
      <div className="remediation-body remediation-stack"><p>Changed files {verification.changed_files.join(', ')}</p>
        {verification.changed_dependencies?.map(item => <p key={item.package}>{item.package} ·
          {' ' + (item.before_versions.join(', ') || 'Unavailable')} → {item.after_versions.join(', ') || 'Unavailable'}</p>)}
        {verification.new_findings.map(id => <Link className="section-link" key={id}
          to={workspaceUrl(workspace.id, '/security?finding=' + id)}>New finding <ArrowUpRight size={14} /></Link>)}
        {[...verification.failures, ...verification.limitations].map(reason => <p key={reason}>{label(reason)}</p>)}</div>
    </section>}
  </div>
}
