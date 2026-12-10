import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Activity, CheckCircle2, Clock3, Timer, Workflow, XCircle } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, Skeleton } from '@/components/shared'
import { useWorkspace } from '@/pages'
import { RunRows } from './execution'
import { StatusPill } from './flow'
import { duration, type Metrics } from './types'

export function PipelineMetrics() {
  const { workspace } = useWorkspace()
  const [days, range] = useState(30)
  const query = useQuery({ queryKey: ['execution-metrics', workspace.id, days],
    queryFn: () => request<Metrics>(scope(workspace.id) + '/execution-metrics?days=' + days) })
  const m = query.data
  if (query.isPending) return <Skeleton />
  if (query.error || !m) return <Failure error={query.error} retry={() => void query.refetch()} />
  const numbers = [
    ['Total runs', m.total, Workflow], ['Succeeded', m.successful, CheckCircle2], ['Failed', m.failed, XCircle],
    ['In progress', m.active, Activity], ['Queued', m.queued, Clock3],
    ['Success rate', m.success_rate == null ? '—' : `${Math.round(m.success_rate * 100)}%`, Timer],
    ['Average duration', duration(m.average_seconds), Timer],
  ] as const
  const tick = { fill: 'var(--muted)', fontSize: 11 }
  const tooltip = { backgroundColor: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--foreground)' }
  return <div className="pipeline-stack pipeline-metrics">
    <div className="pipeline-toolbar"><strong>Delivery metrics</strong><label>Time range{' '}
      <select value={days} onChange={event => range(Number(event.target.value))}><option value={7}>Last 7 days</option>
        <option value={30}>Last 30 days</option><option value={90}>Last 90 days</option></select></label></div>
    <section className="measurements" aria-label="Execution metrics">{numbers.map(([name, value, Icon]) =>
      <div className="metric" key={name}><div><Icon size={15} /><span>{name}</span></div><strong>{value}</strong></div>)}</section>
    <div className="pipeline-grid">
      <section className="panel"><header className="panel-header"><div><h2>Average execution duration</h2><p>Daily average in seconds</p></div></header>
        {m.trend.some(row => row.average_seconds != null) ? <div className="pipeline-chart">
          <ResponsiveContainer width="100%" height="100%"><LineChart data={m.trend}>
            <CartesianGrid stroke="var(--border)" vertical={false} /><XAxis dataKey="date" tick={tick} tickFormatter={date => date.slice(5)} />
            <YAxis width={40} tick={tick} /><Tooltip contentStyle={tooltip} formatter={value => [Number(value).toFixed(1) + 's', 'Average']} />
            <Line type="monotone" dataKey="average_seconds" stroke="var(--primary)" strokeWidth={2} connectNulls={false} isAnimationActive={false} />
          </LineChart></ResponsiveContainer></div> : <Empty title="No completed executions" detail="Duration appears when a worker finishes a pipeline." />}
      </section>
      <section className="panel"><header className="panel-header"><div><h2>Frequently failing stages</h2><p>Failed, blocked, and timed out stages</p></div></header>
        {m.failing_stages.length ? <div className="pipeline-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={m.failing_stages}>
          <XAxis tick={tick} dataKey="stage" /><YAxis tick={tick} width={30} allowDecimals={false} /><Tooltip contentStyle={tooltip} />
          <Bar dataKey="count" name="Occurrences" fill="var(--primary)" isAnimationActive={false} />
        </BarChart></ResponsiveContainer></div> : <Empty title="No stage failures recorded" detail="Failures will appear for this time range." />}
      </section>
    </div>
    <section className="panel"><header className="panel-header"><div><h2>Recent pipeline activity</h2><p>Latest workspace executions</p></div>
      <Link className="section-link" to={workspaceUrl(workspace.id, '/pipelines')}>All executions</Link></header>
      {m.recent.length ? <RunRows runs={m.recent} /> : <Empty title="No pipeline activity yet" detail="Start a pipeline from project onboarding." />}
    </section>
    <section className="panel"><header className="panel-header"><div><h2>Project build health</h2><p>Latest execution within the selected range</p></div></header>
      {m.health.length ? m.health.map(project => <div key={project.id} className="pipeline-list-row">
        <Link className="section-link" to={workspaceUrl(workspace.id, '/projects/' + project.id)}>{project.name}</Link><StatusPill status={project.status} /></div>) :
        <Empty title="No project executions yet" detail="Build health is derived from completed and active runs." />}
    </section>
  </div>
}
