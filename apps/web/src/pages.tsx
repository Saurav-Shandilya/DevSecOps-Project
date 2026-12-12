import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ArrowUpRight, Check, ChevronRight, CircleDot, FolderKanban,
  GitBranch, Layers2, Package, Plus, ShieldCheck, Users, Workflow } from 'lucide-react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router-dom'
import {
  builder, dateLabel, initials, request, scope, workspaceUrl,
  type Activity, type Overview, type Project, type Theme, type User, type Workspace,
} from './api'
import { Empty, Failure, futureModules, PageHeading, SectionLink, Skeleton } from './components/shared'
import { Button } from './components/ui/button'
import { Modal } from './components/ui/dialog'

export type WorkspaceContext = {
  workspace: Workspace
  user: User
  switchTheme: (theme: Theme) => void
  themePending: boolean
}

import { lazy, Suspense } from 'react'

import { useSecurityOverview } from './scanning/security'

const PipelineMetrics = lazy(() => import('./pipelines/metrics').then(module => ({ default: module.PipelineMetrics })))

export function useWorkspace() {
  return useOutletContext<WorkspaceContext>()
}

const actionLabels: Record<string, string> = {
  'workspace.created': 'created the workspace',
  'workspace.renamed': 'renamed the workspace',
  'project.created': 'created a project',
  'invitation.created': 'created an invitation',
  'invitation.accepted': 'joined the workspace',
  'invitation.revoked': 'revoked an invitation',
  'member.role_changed': 'updated a member role',
  'member.removed': 'removed a workspace member',
  'repository.imported': 'imported a repository',
  'repository.updated': 'updated repository settings',
  'repository.analyzed': 'analyzed the pinned commit',
  'repository.webhook_registered': 'registered a webhook',
  'repository.webhook_removed': 'removed a webhook',
  'configuration.build_updated': 'saved build settings',
  'configuration.published': 'published a configuration',
  'environment.variables_updated': 'updated environment variables',
  'environment.variable_deleted': 'deleted a variable',
  'environment.value_revoked': 'revoked a secret value',
  'integration.connected': 'connected a provider',
  'integration.revoked': 'revoked a provider connection',
  'project.access_updated': 'updated project access',
  'project.archived': 'archived a project',
  'project.restored': 'restored a project',
}

export function ActivityList({ events }: { events: Activity[] }) {
  if (!events.length) return <Empty icon={CircleDot} title="No activity yet" detail="Workspace and project changes appear here when they happen." />
  return <ol className="activity-list">
    {events.map(event => <li key={event.id}>
      <span className="activity-avatar">{initials(event.actor_name)}</span>
      <div><p><strong>{event.actor_name}</strong> {actionLabels[event.action] ?? event.action}</p><small>{event.subject}</small></div>
      <time dateTime={event.created_at}>{dateLabel(event.created_at)}</time>
    </li>)}
  </ol>
}

function ProjectRows({ projects, root }: { projects: Project[]; root: string }) {
  return <ul className="project-list">
    {projects.map(project => <li key={project.id}><Link to={root + '/projects/' + project.id}>
      <span className="project-icon"><FolderKanban size={17} /></span>
      <span className="project-text"><strong>{project.name}</strong><small>{project.description || project.slug}</small></span>
      <span className="tag">{project.archived_at ? 'Archived' : project.has_repository ? 'Repository linked' : 'Awaiting repository'}</span><ChevronRight size={15} className="muted" />
    </Link></li>)}
  </ul>
}

export function OverviewPage() {
  const { workspace } = useWorkspace()
  const security = useSecurityOverview()
  const root = workspaceUrl(workspace.id)
  const delivery = useQuery({ queryKey: ['delivery-metrics', workspace.id],
    queryFn: () => request<{ total: number; successful: number; rollback_count: number }>(scope(workspace.id) + '/deployment-metrics') })
  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['overview', workspace.id],
    queryFn: () => request<Overview>(scope(workspace.id) + '/overview'),
  })
  return <>
    <PageHeading title="Overview" description="Projects, team activity, and delivery readiness across your workspace."
      actions={<Button asChild><Link to={root + '/import'}><Plus size={17} /> Import & deploy <ArrowUpRight size={14} className="button-trailing" /></Link></Button>} />
    {isPending && <Skeleton />}
    {error && <Failure error={error} retry={() => void refetch()} />}
    {data && <>
      <section className="measurements" aria-label="Workspace metrics">
        <div className="metric"><div><FolderKanban size={16} /><span>Projects</span></div><strong>{data.project_count}</strong><small>In this workspace</small></div>
        <div className="metric"><div><Users size={16} /><span>Team members</span></div><strong>{data.member_count}</strong><small>With workspace access</small></div>
        <div className="metric"><div><ShieldCheck size={16} /><span>Security findings</span></div><strong>{security.data?.total ?? '—'}</strong><small>{security.isError ? 'Security data unavailable' : 'Recorded findings'}</small></div>
      </section>
      <section className="measurements" aria-label="Delivery metrics">
        <div className="metric"><div><Layers2 size={16} /><span>Deployments</span></div><strong>{delivery.data?.total ?? '—'}</strong><small>{delivery.isError ? 'Delivery data unavailable' : 'Recorded requests'}</small></div>
        <div className="metric"><div><ShieldCheck size={16} /><span>Healthy rollouts</span></div><strong>{delivery.data?.successful ?? '—'}</strong><small>Passed configured health checks</small></div>
        <div className="metric"><div><Package size={16} /><span>Verified rollbacks</span></div><strong>{delivery.data?.rollback_count ?? '—'}</strong><small>Restored by immutable release</small></div>
      </section>
      <Suspense fallback={<Skeleton />}><PipelineMetrics /></Suspense>
      <div className="overview-columns">
        <section className="panel projects-panel">
          <header className="panel-header"><div><h2>Projects</h2><p>Applications registered in this workspace.</p></div>
            <SectionLink to={root + '/projects'}>All projects</SectionLink></header>
          {data.recent_projects.length ? <ProjectRows projects={data.recent_projects} root={root} /> :
            <Empty icon={FolderKanban} title="Start with your first project" detail="Import a GitHub or GitLab repository, or create a project record to configure later."
              action={builder(workspace.role) ? <Button asChild variant="outline" size="small"><Link to={root + '/import'}><Plus size={15} /> Create project</Link></Button> : undefined} />}
        </section>
        <section className="panel delivery-panel">
          <header className="panel-header"><div><h2>Delivery readiness</h2><p>From workspace setup to verified deployment.</p></div></header>
          <ol className="delivery-list">
            <li><span className="delivery-icon complete"><Check size={15} /></span><div><strong>Workspace created</strong><small>{workspace.name}</small></div><span className="small-status complete-text">Ready</span></li>
            <li><span className={data.project_count ? 'delivery-icon complete' : 'delivery-icon current'}>{data.project_count ? <Check size={15} /> : <FolderKanban size={15} />}</span>
              <div><strong>Project registered</strong><small>{data.project_count ? `${data.project_count} in workspace` : 'Create a project to get started'}</small></div>
              <span className={data.project_count ? 'small-status complete-text' : 'small-status current-text'}>{data.project_count ? 'Ready' : 'Next'}</span></li>
            <li><span className="delivery-icon"><GitBranch size={15} /></span><div><strong>Repository connected</strong><small>GitHub and GitLab</small></div><span className="small-status">{data.recent_projects.some(project => project.has_repository) ? "Linked" : "Available"}</span></li>
            <li><span className="delivery-icon"><Workflow size={15} /></span><div><strong>Pipeline execution</strong><small>Build, tests, and artifacts</small></div><span className="small-status">Available</span></li>
          </ol>
        </section>
        <section className="panel activity-panel">
          <header className="panel-header"><div><h2>Recent activity</h2><p>Project and team changes in this workspace.</p></div>
            <SectionLink to={root + '/team'}>View team</SectionLink></header>
          <ActivityList events={data.recent_activity} />
        </section>
      </div>
    </>}
  </>
}

export function ProjectsPage() {
  const { workspace } = useWorkspace()
  const root = workspaceUrl(workspace.id)
  const projects = useQuery({
    queryKey: ['projects', workspace.id], queryFn: () => request<Project[]>(scope(workspace.id) + '/projects'),
  })
  return <>
    <PageHeading title="Projects" description="Manage applications registered in this workspace."
      actions={builder(workspace.role) && <Button asChild><Link to={root + '/import'}><Plus size={17} /> New project</Link></Button>} />
    <section className="panel">
      <div className="panel-header"><h2>All projects</h2>{projects.data && <span className="tag">{projects.data.length} shown</span>}</div>
      {projects.isPending && <Skeleton />}
      {projects.isError && <Failure error={projects.error} retry={() => void projects.refetch()} />}
      {projects.data?.length ? <ProjectRows projects={projects.data} root={root} /> : projects.isSuccess &&
        <Empty icon={FolderKanban} title="No projects yet" detail="Create a project to give your application a home in this workspace." />}
    </section>
  </>
}

export function CreateProject({ open, close, workspace, user }: { open: boolean; close: () => void; workspace: Workspace; user: User }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const mutation = useMutation({
    mutationFn: (body: { name: string; description: string }) => request<Project>(scope(workspace.id) + '/projects', {
      method: 'POST', csrf: user.csrf_token, body,
    }),
    onSuccess: (project) => {
      void queryClient.invalidateQueries({ queryKey: ['projects', workspace.id] })
      void queryClient.invalidateQueries({ queryKey: ['overview', workspace.id] })
      void queryClient.invalidateQueries({ queryKey: ['audit', workspace.id] })
      void queryClient.invalidateQueries({ queryKey: ['search', workspace.id] })
      close()
      navigate(workspaceUrl(workspace.id, '/projects/' + project.id))
    },
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    mutation.mutate({ name: String(data.get('name')), description: String(data.get('description')) })
  }
  return <Modal open={open} onOpenChange={isOpen => { if (!isOpen && !mutation.isPending) { mutation.reset(); close() } }}
    title="Create project" description="Register an application in this workspace.">
    <form className="stack-form" onSubmit={submit}>
      <label>Project name<input name="name" placeholder="e.g. Payments API" required maxLength={100} /></label>
      <label>Description <span className="muted">(optional)</span><textarea name="description" rows={3} maxLength={280} /></label>
      {mutation.isError && <Failure error={mutation.error} />}
      <div className="form-actions"><Button type="button" variant="outline" onClick={close} disabled={mutation.isPending}>Cancel</Button>
        <Button disabled={mutation.isPending}>{mutation.isPending ? 'Creating…' : 'Create project'}</Button></div>
    </form>
  </Modal>
}

export function ScheduledModule({ module }: { module: keyof typeof futureModules }) {
  const { workspace } = useWorkspace()
  const details = futureModules[module]
  return <>
    <PageHeading title={details.name} description={details.description} />
    <section className="panel">
      <Empty icon={details.icon} title={`Scheduled for Phase ${details.phase}`} detail="This area will become available when its backend and workflows are ready."
        action={<Button asChild variant="outline" size="small"><Link to={workspaceUrl(workspace.id)}>Back to overview<ArrowRight size={15} /></Link></Button>} />
    </section>
  </>
}

export function AuditPage() {
  const { workspace } = useWorkspace()
  const logs = useQuery({ queryKey: ['audit', workspace.id],
    queryFn: () => request<Activity[]>(scope(workspace.id) + '/audit-logs') })
  return <>
    <PageHeading title="Audit Log" description="Review the most recent workspace changes and access events." />
    <section className="panel">
      <header className="panel-header"><h2>Workspace events</h2></header>
      {logs.isPending && <Skeleton />}
      {logs.isError && <Failure error={logs.error} retry={() => void logs.refetch()} />}
      {logs.data && <ActivityList events={logs.data} />}
    </section>
  </>
}
