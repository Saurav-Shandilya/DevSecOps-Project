import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowUpRight, ShieldCheck, Wrench } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { builder, dateLabel, request, scope } from '@/api'
import { Failure } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { detailUrl, label, projectPath, type ItemList, type Proposal } from './data'
import './styles.css'

export function GenerateRemediation({ project, investigation }: { project: string; investigation: string }) {
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const client = useQueryClient()
  const action = useMutation({
    mutationFn: () => request<Proposal>(projectPath(workspace.id, project) + '/proposals', {
      method: 'POST', csrf: user.csrf_token, body: { investigation_id: investigation },
    }),
    onSuccess: result => {
      void client.invalidateQueries({ queryKey: ['remediation', workspace.id] })
      navigate(detailUrl(workspace.id, project, result.id))
    },
  })
  if (!builder(workspace.role)) return null
  return <div className="remediation-inline"><Button size="small" variant="outline" onClick={() => action.mutate()}
    disabled={action.isPending}><Wrench size={15} />{action.isPending ? 'Generating patch…' : 'Generate remediation proposal'}</Button>
    {action.error && <Failure error={action.error} />}</div>
}

export function RelatedRemediation({ project, run, finding }: { project: string; run?: string; finding?: string }) {
  const { workspace } = useWorkspace()
  const filter = new URLSearchParams({ project_id: project, ...(run && { run_id: run }), ...(finding && { finding_id: finding }) })
  const result = useQuery({ queryKey: ['remediation', workspace.id, 'related', filter.toString()],
    queryFn: () => request<ItemList<Proposal>>(scope(workspace.id) + '/remediation/proposals?' + filter) })
  if (result.error) return <Failure error={result.error} />
  if (!result.data?.items.length) return null
  return <section className="remediation-related"><h3>Remediation history</h3>
    {result.data.items.map(row => <Link key={row.id} className="ai-record" to={detailUrl(workspace.id, project, row.id)}>
      <span><strong>{label(row.category)} remediation</strong><small>{dateLabel(row.created_at)}</small></span>
      <span>{label(row.state)}</span><ArrowUpRight size={15} /></Link>)}</section>
}

export function FindingReview({ project, finding }: { project: string; finding: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [show, setShow] = useState(false)
  const [kind, setKind] = useState('false_positive')
  const [reason, setReason] = useState('')
  const [days, setDays] = useState(14)
  const key = ['remediation', workspace.id, 'finding-review', finding]
  const path = projectPath(workspace.id, project) + '/findings/' + finding + '/reviews'
  const result = useQuery({ queryKey: key, queryFn: () => request<{ current: string; requests: { id: string; kind: string; state: string }[];
    items: { id: string; disposition: string; created_at: string; expires_at?: string }[] }>(path) })
  const action = useMutation({ mutationFn: () => request(path, { method: 'POST', csrf: user.csrf_token,
    body: { kind, justification: reason, days } }), onSuccess: () => {
      setShow(false)
      setReason('')
      void client.invalidateQueries({ queryKey: key })
    } })
  return <section className="remediation-related">
    <h3>Finding governance</h3>
    {result.data && <><p>Current disposition <strong>{label(result.data.current)}</strong></p>
      {result.data.requests.map(row => <p key={row.id}>{label(row.kind)} · {label(row.state)}</p>)}
      {result.data.items.map(row => <p key={row.id}>{label(row.disposition)} · {dateLabel(row.created_at)}
        {row.expires_at && ' · expires ' + dateLabel(row.expires_at)}</p>)}</>}
    {builder(workspace.role) && <Button size="small" variant="outline" onClick={() => setShow(!show)}>
      <ShieldCheck size={15} />Request finding review</Button>}
    {show && <form className="stack-form" onSubmit={event => { event.preventDefault(); action.mutate() }}>
      <label>Review type<select value={kind} onChange={event => setKind(event.target.value)}>
        <option value="false_positive">False positive</option><option value="risk_acceptance">Risk acceptance</option>
        <option value="temporary_suppression">Temporary suppression</option><option value="reopen">Reopen</option>
      </select></label>
      <label>Justification<textarea value={reason} onChange={event => setReason(event.target.value)} required minLength={12} maxLength={500} /></label>
      {kind !== 'reopen' && <label>Expires in days<input type="number" min={1} max={90} value={days}
        onChange={event => setDays(event.target.valueAsNumber)} required /></label>}
      <Button size="small" disabled={action.isPending}>Send for approval</Button>
    </form>}
    {(result.error || action.error) && <Failure error={result.error || action.error} />}
  </section>
}
