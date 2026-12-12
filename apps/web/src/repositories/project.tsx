import { ProjectAiSharing } from '@/agents/catalog'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ChevronRight, GitBranch, History, Link2, LockKeyhole, Settings2, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { builder, dateLabel, manager, request, roleNames, workspaceUrl, type Activity, type Project, type Role } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/dialog'
import { ActivityList, useWorkspace } from '@/pages'
import { EnvironmentsPanel } from './environment'
import { ProviderIcon } from './provider-picker'
import { environmentNames, projectPath, type Commit, type Configuration, type Draft, type Items } from './types'
import { DetectionPanel, RepositoryBadge } from './wizard'

const tabs = [
  ['overview', 'Overview'], ['repository', 'Repository'], ['build', 'Build settings'], ['variables', 'Environment variables'],
  ['history', 'Configuration history'], ['activity', 'Activity'], ['access', 'Permissions'],
] as const

export function ConfiguredProjectPage() {
  const { workspace } = useWorkspace()
  const { projectId = '' } = useParams()
  const [params] = useSearchParams()
  const [changingLifecycle, setChangingLifecycle] = useState(false)
  const selected = tabs.find(([key]) => key === params.get('tab'))?.[0] ?? 'overview'
  const base = projectPath(workspace.id, projectId)
  const url = workspaceUrl(workspace.id, '/projects/' + projectId)
  const project = useQuery({ queryKey: ['project', workspace.id, projectId], queryFn: () => request<Project>(base) })
  const onboarding = useQuery({ queryKey: ['onboarding', workspace.id, projectId], enabled: project.isSuccess,
    queryFn: () => request<Draft>(base + '/onboarding') })
  if (project.isPending || !onboarding.data && onboarding.isPending && project.isSuccess) return <Skeleton />
  if (project.isError) return <Failure error={project.error} retry={() => void project.refetch()} />
  if (onboarding.isError) return <Failure error={onboarding.error} retry={() => void onboarding.refetch()} />
  const draft = onboarding.data
  if (!draft || !project.data) return <Skeleton />
  return <>
    <PageHeading title={project.data.name} description={project.data.description || 'Review source, build settings, and environment configuration.'}
      actions={<>{draft.repository && <Button asChild variant="outline"><Link to={workspaceUrl(workspace.id, '/security?project=' + projectId)}>Security</Link></Button>}{draft.build && <Button asChild variant="outline"><Link to={url + '/pipeline'}>Pipeline builder</Link></Button>}{manager(workspace.role) && <Button variant="outline" onClick={() => setChangingLifecycle(true)}>
        {draft.archived_at ? 'Restore project' : 'Archive project'}</Button>}
        {builder(workspace.role) && !draft.archived_at && <Button asChild><Link to={url + '/onboarding'}>
        {draft.repository ? <Settings2 size={16} /> : <GitBranch size={16} />}
        {draft.repository ? 'Edit configuration' : 'Connect repository'}</Link></Button>}</>} />
    {draft.archived_at && <div className="notice"><LockKeyhole size={16} /><p>Archived project. Configuration is read-only and webhook intake is suspended.</p></div>}
    <nav aria-label="Project settings" className="project-tabs">
      {tabs.filter(([key]) => key !== 'access' || manager(workspace.role)).map(([key, label]) =>
        <Link key={key} to={url + '?tab=' + key} aria-current={selected === key ? 'page' : undefined}>{label}</Link>)}
    </nav>
    {selected === 'overview' && <>
      <section className="panel">
        <header className="panel-header"><div><h2>Project setup</h2><p><code>{project.data.slug}</code></p></div><RepositoryBadge draft={draft} /></header>
        {draft.detection ? <div className="panel-form"><DetectionPanel report={draft.detection} /></div> :
        <Empty icon={GitBranch} title={draft.repository ? 'Detection has not run for this revision' : 'No repository connected'}
          detail={draft.repository ? 'Analyze the pinned commit to identify the framework, entry points, and variable names.'
            : 'Import a public repository or select an authorized GitHub or GitLab repository.'}
          action={builder(workspace.role) && !draft.archived_at && <Button asChild variant="outline"><Link to={url + '/onboarding'}>
            {draft.repository ? 'Continue setup' : 'Connect repository'}<ArrowRight size={15} /></Link></Button>} />}
      </section>
    </>}
    {selected === 'repository' && <RepositorySettings draft={draft} base={base} url={url} />}
    {selected === 'build' && <BuildSettings draft={draft} url={url} />}
    {selected === 'variables' && <EnvironmentsPanel draft={draft} />}
    {selected === 'history' && <ConfigurationHistory base={base} projectId={projectId} />}
    {selected === 'activity' && <ProjectActivity base={base} />}
    {selected === 'access' && (manager(workspace.role) ? <ProjectAccess base={base} /> :
      <Empty icon={LockKeyhole} title="Workspace manager access required" detail="A workspace owner or administrator can change access rules." />)}
    {changingLifecycle && <LifecycleDialog base={base} projectId={projectId} archived={Boolean(draft.archived_at)}
      close={() => setChangingLifecycle(false)} />}
  </>
}

function LifecycleDialog({ base, projectId, archived, close }: { base: string; projectId: string; archived: boolean; close: () => void }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const save = useMutation({
    mutationFn: () => request<{ archived_at: string | null }>(base + '/lifecycle', {
      method: 'PUT', csrf: user.csrf_token, body: { archived: !archived },
    }),
    onSuccess: ({ archived_at }) => {
      client.setQueryData<Draft>(['onboarding', workspace.id, projectId], draft => draft && ({ ...draft, archived_at }))
      for (const key of ['projects', 'overview', 'workspace-repositories', 'project']) {
        void client.invalidateQueries({ queryKey: [key, workspace.id] })
      }
      void client.invalidateQueries({ queryKey: ['project-activity', base] })
      close()
    },
  })
  return <Modal open onOpenChange={open => { if (!open && !save.isPending) close() }}
    title={archived ? 'Restore project' : 'Archive project'}
    description={archived ? 'Resume configuration updates and webhook intake for this project.' :
      'Suspend configuration updates and webhook intake. The repository and configuration history stay available.'}>
    {save.isError && <Failure error={save.error} />}
    <div className="form-actions"><Button variant="outline" disabled={save.isPending} onClick={close}>Cancel</Button>
      <Button variant={archived ? 'default' : 'danger'} disabled={save.isPending} onClick={() => save.mutate()}>
        {archived ? 'Restore project' : 'Archive project'}
      </Button></div>
  </Modal>
}

function RepositorySettings({ draft, base, url }: { draft: Draft; base: string; url: string }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const preference = useMutation({ mutationFn: (provider: string) => request(base + '/pipeline/github/provider', {
    method: 'PUT', csrf: user.csrf_token, body: { provider },
  }), onSuccess: () => { void client.invalidateQueries({ queryKey: ['onboarding', workspace.id, draft.project_id] }) } })
  const [page, setPage] = useState(1)
  const repo = draft.repository
  const commits = useQuery({ queryKey: ['project-commits', base, repo?.commit_sha, page], enabled: Boolean(repo),
    queryFn: () => request<Items<Commit>>(base + '/repository/commits?page=' + page) })
  if (!repo) return <div className="panel"><Empty icon={GitBranch} title="Connect a repository" detail="Select a provider, repository, and branch."
    action={builder(workspace.role) && !draft.archived_at && <Button asChild><Link to={url + '/onboarding?step=1'}>Import repository</Link></Button>} /></div>
  return <>
    <section className="panel">
      <header className="panel-header"><div><h2>Repository and branch</h2><p>Analysis uses the exact pinned commit.</p></div>
        {builder(workspace.role) && repo.provider !== 'fixture' && !draft.archived_at && <Button variant="outline" asChild><Link to={url + '/onboarding?step=1'}>Update selection</Link></Button>}</header>
      <dl className="property-list panel-form">
        <div><dt>Repository</dt><dd>{repo.provider === 'fixture' ? repo.full_name : <a className="section-link" href={repo.url} target="_blank" rel="noreferrer"><ProviderIcon provider={repo.provider} size={14} />{repo.full_name}</a>}</dd></div>
        <div><dt>Connection</dt><dd><span className="tag">{repo.connection_status}</span></dd></div>
        <div><dt>Visibility</dt><dd className="capitalize">{repo.visibility}</dd></div>
        <div><dt>Primary language</dt><dd>{repo.language ?? 'Unavailable from provider'}</dd></div>
        <div><dt>Branch</dt><dd><code>{repo.branch}</code></dd></div>
        <div><dt>Pinned commit</dt><dd><code>{repo.commit_sha}</code></dd></div>
        <div><dt>Root</dt><dd><code>{repo.root}</code></dd></div>
      </dl>
    </section>
    <section className="panel spaced-panel">
      <header className="panel-header"><div><h2>Commit history</h2><p>Provider history at the selected commit.</p></div></header>
      {commits.isPending && <Skeleton />}
      {commits.isError && <Failure error={commits.error} retry={() => void commits.refetch()} />}
      {commits.data && <><ul className="history-list">{commits.data.items.map(commit => <li key={commit.sha}>
        <span><code>{commit.sha.slice(0, 12)}</code><small>{commit.author ?? 'Author unavailable'}</small></span>
        {commit.date && <span className="muted">{dateLabel(commit.date)}</span>}
      </li>)}</ul>
      {(page > 1 || commits.data.next_page) && <div className="repo-pagination">
        <Button variant="outline" size="small" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <Button variant="outline" size="small" disabled={!commits.data.next_page} onClick={() => setPage(page + 1)}>Next</Button>
      </div>}</>}
    </section>
    {repo.provider === 'github' && repo.connection_status === 'connected' && <section className="panel spaced-panel">
      <header className="panel-header"><div><h2>Execution provider</h2><p>Choose the project default for new pipeline runs.</p></div></header>
      <div className="panel-form"><label>Preferred provider<select value={repo.execution_provider ?? 'local'}
        disabled={!manager(workspace.role) || !!draft.archived_at || preference.isPending}
        onChange={event => preference.mutate(event.target.value)}>
        <option value="github-actions">GitHub Actions</option><option value="local">Local isolated runner</option>
      </select></label>{preference.error && <Failure error={preference.error} />}</div>
    </section>}
    <WebhookSettings base={base} connected={repo.connection_status === 'connected'} archived={Boolean(draft.archived_at)} />
    <ProjectAiSharing base={base} archived={Boolean(draft.archived_at)} />
  </>
}

interface Hook { id: string; provider: string; callback_url: string; status: string }
interface Delivery { event: string; ref: string | null; commit_sha: string | null; created_at: string; trigger_state: string }

function WebhookSettings({ base, connected, archived }: { base: string; connected: boolean; archived: boolean }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const [remove, setRemove] = useState<Hook>()
  const hooks = useQuery({
    queryKey: ['webhooks', base], queryFn: () => request<{ items: Hook[]; ingress_configured: boolean }>(base + '/webhooks'),
  })
  const deliveries = useQuery({
    queryKey: ['deliveries', base], queryFn: () => request<Items<Delivery>>(base + '/webhook-deliveries'),
    refetchInterval: hooks.data?.items.some(hook => hook.status === 'registered') ? 15_000 : false,
  })
  const save = useMutation({
    mutationFn: async (existing?: Hook) => {
      const hook = existing ?? await request<Hook>(base + '/webhooks', { method: 'POST', csrf: user.csrf_token })
      return request<Hook>(base + '/webhooks/' + hook.id + '/register', { method: 'POST', csrf: user.csrf_token })
    },
    onSettled: () => client.invalidateQueries({ queryKey: ['webhooks', base] }),
  })
  const revoke = useMutation({
    mutationFn: (hook: Hook) => request<void>(base + '/webhooks/' + hook.id, { method: 'DELETE', csrf: user.csrf_token }),
    onSuccess: () => { setRemove(undefined); void client.invalidateQueries({ queryKey: ['webhooks', base] }) },
  })
  const enabled = manager(workspace.role) && connected && !archived && hooks.data?.ingress_configured
  return <section className="panel spaced-panel">
    <header className="panel-header"><div><h2>Webhooks</h2><p>Record signed push and pull or merge request events.</p></div>
      {enabled && !hooks.data?.items.some(row => row.status !== 'revoked') &&
        <Button variant="outline" disabled={save.isPending} onClick={() => save.mutate(undefined)}>Register webhook</Button>}
    </header>
    {!connected && <p className="muted panel-form"><Link2 className="inline" size={15} /> Connect an authorized provider to register a webhook.</p>}
    {connected && hooks.isSuccess && !hooks.data?.ingress_configured &&
      <p className="muted panel-form">Webhook registration requires an operator-configured public HTTPS ingress.</p>}
    {hooks.isError && <Failure error={hooks.error} retry={() => void hooks.refetch()} />}
    {save.isError && <Failure error={save.error} />}
    {hooks.data?.items.length ? <ul className="history-list">{hooks.data.items.map(hook => <li key={hook.id}>
      <span><strong>{hook.status.replaceAll('_', ' ')}</strong><small>{hook.callback_url}</small></span>
      {hook.status === 'pending_registration' && enabled && <Button variant="outline" size="small" disabled={save.isPending}
        onClick={() => save.mutate(hook)}>Retry registration</Button>}
      {hook.status === 'registered' && hook.provider === 'github' && enabled &&
        <Button variant="outline" size="small" disabled={save.isPending} onClick={() => save.mutate(hook)}>Refresh subscriptions</Button>}
      {hook.status !== 'revoked' && manager(workspace.role) && <Button variant="ghost" size="small" onClick={() => setRemove(hook)}>Remove</Button>}
    </li>)}</ul> : null}
    {deliveries.isError && <Failure error={deliveries.error} retry={() => void deliveries.refetch()} />}
    {deliveries.data?.items.length ? <ul className="history-list">{deliveries.data.items.map((event, index) => <li key={`${event.created_at}-${index}`}>
      <span><strong>{event.event}</strong><small>{event.ref ?? 'Provider check'} {event.commit_sha?.slice(0, 12)}</small></span>
      <span className="tag">{event.trigger_state === 'informational' ? 'Informational' : event.trigger_state === 'verified' ? 'Signature verified' : 'Recorded'}</span><span className="muted">{dateLabel(event.created_at)}</span>
    </li>)}</ul> : deliveries.isSuccess && <p className="muted panel-form">No verified webhook deliveries yet.</p>}
    {remove && <Modal open onOpenChange={open => { if (!open && !revoke.isPending) { setRemove(undefined); revoke.reset() } }}
      title="Remove webhook" description="Remove the provider hook and revoke this receiving endpoint.">
      {revoke.isError && <Failure error={revoke.error} />}
      <div className="form-actions"><Button variant="outline" disabled={revoke.isPending} onClick={() => setRemove(undefined)}>Cancel</Button>
        <Button variant="danger" disabled={revoke.isPending} onClick={() => revoke.mutate(remove)}>Remove webhook</Button></div>
    </Modal>}
  </section>
}

function BuildSettings({ draft, url }: { draft: Draft; url: string }) {
  const { workspace } = useWorkspace()
  const build = draft.build
  return <section className="panel">
    <header className="panel-header"><div><h2>Current build configuration</h2><p>Review the configuration being prepared for the next version.</p></div>
      {builder(workspace.role) && draft.repository && !draft.archived_at && <Button asChild variant="outline"><Link to={url + '/onboarding?step=' + (draft.detection ? '3' : '2')}>Edit build settings</Link></Button>}</header>
    {build ? <dl className="property-list panel-form">
      {Object.entries(build).map(([field, value]) => <div key={field}><dt className="capitalize">{field.replaceAll('_', ' ')}</dt><dd><code>{value ?? 'Unset'}</code></dd></div>)}
    </dl> : <Empty icon={Settings2} title="Build settings are missing" detail="Run project detection, then review and save the build configuration." />}
  </section>
}

function ConfigurationHistory({ base, projectId }: { base: string; projectId: string }) {
  const { workspace } = useWorkspace()
  const [pages, setPages] = useState<string[]>([])
  const cursor = pages.at(-1)
  const history = useQuery({
    queryKey: ['configuration-history', workspace.id, projectId, cursor],
    queryFn: () => request<Items<Configuration>>(base + '/configuration-versions' + (cursor ? '?before=' + cursor : '')),
  })
  return <section className="panel">
    <header className="panel-header"><div><h2>Immutable configuration versions</h2><p>Each version pins the source, build settings, and scoped variable references.</p></div></header>
    {history.isPending && <Skeleton />}
    {history.isError && <Failure error={history.error} retry={() => void history.refetch()} />}
    {history.data?.items.length ? <div className="panel-form configuration-history">{history.data.items.map(item =>
      <details className="structure-details" key={item.id}><summary><History size={16} />
        <strong>{environmentNames[item.snapshot.environment]} v{item.number}</strong>
        <span className="muted">{dateLabel(item.created_at)}</span><ChevronRight size={15} /></summary>
        <dl className="property-list">
          <div><dt>Repository</dt><dd>{item.snapshot.repository}</dd></div>
          <div><dt>Branch and commit</dt><dd><code>{item.snapshot.branch} · {item.snapshot.commit_sha}</code></dd></div>
          <div><dt>Digest</dt><dd><code>{item.digest}</code></dd></div>
          <div><dt>Build</dt><dd>{item.snapshot.build.framework || 'Custom'} · {item.snapshot.build.root}</dd></div>
          <div><dt>Variables</dt><dd>{item.snapshot.variable_versions.length
            ? item.snapshot.variable_versions.map(variable => `${variable.name} v${variable.version}`).join(', ')
            : item.snapshot.variables_skipped ? 'Skipped after confirmation' : 'No configured values'}</dd></div>
        </dl>
      </details>)}</div> : history.isSuccess &&
      <Empty icon={History} title="No published configuration yet" detail="Save a configured environment to pin this project’s build and variable settings." />}
    {(cursor || history.data?.next_cursor) && <div className="repo-pagination">
      <Button variant="outline" size="small" disabled={!cursor} onClick={() => setPages(value => value.slice(0, -1))}>Previous</Button>
      <Button variant="outline" size="small" disabled={!history.data?.next_cursor}
        onClick={() => { if (history.data?.next_cursor) setPages([...pages, history.data.next_cursor]) }}>Next</Button>
    </div>}
  </section>
}

function ProjectActivity({ base }: { base: string }) {
  const activity = useQuery({ queryKey: ['project-activity', base], queryFn: () => request<Items<Activity>>(base + '/activity') })
  return <section className="panel">
    <header className="panel-header"><div><h2>Project activity</h2><p>Repository, environment, and configuration changes.</p></div></header>
    {activity.isPending && <Skeleton />}
    {activity.isError && <Failure error={activity.error} retry={() => void activity.refetch()} />}
    {activity.data && <ActivityList events={activity.data.items} />}
  </section>
}

interface ProjectPermissions {
  restricted: boolean
  members: { user_id: string; name: string; role: Role; allowed: boolean }[]
}

function ProjectAccess({ base }: { base: string }) {
  const access = useQuery({ queryKey: ['project-access', base], queryFn: () => request<ProjectPermissions>(base + '/access') })
  return <section className="panel">
    <header className="panel-header"><div><h2>Project visibility</h2><p>Workspace owners and administrators retain management access.</p></div></header>
    {access.isPending && <Skeleton />}
    {access.isError && <Failure error={access.error} retry={() => void access.refetch()} />}
    {access.data && <AccessForm key={JSON.stringify(access.data)} base={base} permissions={access.data} />}
  </section>
}

function AccessForm({ base, permissions }: { base: string; permissions: ProjectPermissions }) {
  const { user } = useWorkspace()
  const client = useQueryClient()
  const [restricted, setRestricted] = useState(permissions.restricted)
  const [selected, setSelected] = useState(permissions.members.filter(member => member.allowed).map(member => member.user_id))
  const save = useMutation({
    mutationFn: () => request<ProjectPermissions>(base + '/access', { method: 'PUT', csrf: user.csrf_token,
      body: { restricted, user_ids: selected } }),
    onSuccess: data => client.setQueryData(['project-access', base], data),
  })
  return <form className="stack-form panel-form" onSubmit={event => { event.preventDefault(); save.mutate() }}>
    <label>Access policy<select value={restricted ? 'restricted' : 'workspace'} onChange={event => setRestricted(event.target.value === 'restricted')}>
      <option value="workspace">All workspace members</option><option value="restricted">Only selected members</option>
    </select></label>
    {restricted && <div className="access-members">{permissions.members.map(member => <label className="check-inline" key={member.user_id}>
      <input type="checkbox" checked={manager(member.role) || selected.includes(member.user_id)} disabled={manager(member.role)}
        onChange={event => setSelected(current => event.target.checked ? [...current, member.user_id] : current.filter(id => id !== member.user_id))} />
      <span>{member.name}</span><span className="tag">{roleNames[member.role]}</span>
    </label>)}</div>}
    {save.isError && <Failure error={save.error} />}
    <div className="form-actions"><Button disabled={save.isPending}><ShieldCheck size={15} /> Save access policy</Button></div>
  </form>
}
