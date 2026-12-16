import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ChevronRight, FlaskConical, GitBranch, Github, Gitlab, Globe2, Link2, LockKeyhole, Search, Unplug } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { builder, dateLabel, manager, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/dialog'
import { useWorkspace } from '@/pages'
import { providers, type Branch, type Connection, type Items, type Provider, type Repo, type Selection } from './types'

export function ProviderIcon({ provider, size = 17 }: { provider: Provider | 'fixture'; size?: number }) {
  return provider === 'github' ? <Github size={size} /> : provider === 'gitlab' ? <Gitlab size={size} /> : <FlaskConical size={size} />
}

function ProviderSwitch({ value, onChange }: { value: Provider; onChange: (provider: Provider) => void }) {
  return <div className="provider-switch" aria-label="Source provider">
    {(['github', 'gitlab'] as const).map(provider =>
      <Button type="button" key={provider} variant="outline" aria-pressed={value === provider} onClick={() => onChange(provider)}>
        <ProviderIcon provider={provider} />{providers[provider]}
      </Button>)}
  </div>
}

function useConnections() {
  const { workspace } = useWorkspace()
  return useQuery({ queryKey: ['connections', workspace.id],
    queryFn: () => request<Items<Connection>>(scope(workspace.id) + '/connections') })
}

export function RepositoryChoice({ initial, onSave, saving, error, primary = 'Save and continue', projectName }:
  { initial?: Selection; onSave: (selection: Selection) => void; saving: boolean; error: unknown; primary?: string; projectName?: ReactNode }) {
  const { workspace } = useWorkspace()
  const [provider, setProvider] = useState<Provider | undefined>(initial?.provider)
  const [connectionId, setConnectionId] = useState<string | undefined>(initial ? (initial.connection_id ?? '') : undefined)
  const [input, setInput] = useState(initial?.full_name ?? '')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [selection, setSelection] = useState<Repo>()
  const [fullName, setFullName] = useState(initial?.full_name ?? '')
  const [branch, setBranch] = useState(initial?.branch ?? '')
  const [requestedBranch, setRequestedBranch] = useState('')
  const [branchQuery, setBranchQuery] = useState('')
  const [branchPage, setBranchPage] = useState(1)
  const [root, setRoot] = useState(initial?.root ?? '.')
  const connections = useConnections()
  const connectedAll = connections.data?.items.filter(item => item.status === 'connected') ?? []
  const effectiveProvider: Provider = provider ?? connectedAll[0]?.provider ?? 'github'
  const active = connectedAll.filter(item => item.provider === effectiveProvider)
  const effectiveConnectionId = connectionId !== undefined ? connectionId : (active[0]?.id ?? '')
  const rootPath = scope(workspace.id)
  const repositoryQuery = useQuery({
    enabled: Boolean(effectiveConnectionId) || search.length >= 2,
    queryKey: ['repo-search', workspace.id, effectiveProvider, effectiveConnectionId, search, page],
    queryFn: ({ signal }) => request<Items<Repo>>(`${rootPath}/repository-search?${params(effectiveProvider, effectiveConnectionId, { q: search, page })}`, { signal }),
  })
  const branches = useQuery({
    enabled: Boolean(fullName),
    queryKey: ['repo-branches', workspace.id, effectiveProvider, effectiveConnectionId, fullName, branchQuery, branchPage],
    queryFn: ({ signal }) => request<Items<Branch>>(`${rootPath}/repository-branches?${params(effectiveProvider, effectiveConnectionId, {
      full_name: fullName, q: branchQuery, page: branchPage,
    })}`, { signal }),
  })
  const listedBranch = branches.data?.items.find(item => item.name === branch)
  const lookupBranch = branch === (selection?.default_branch ?? initial?.branch) || branch === requestedBranch
  const exactBranch = useQuery({
    enabled: Boolean(fullName && branch && lookupBranch && branches.isSuccess && !listedBranch),
    queryKey: ['repo-branch', workspace.id, effectiveProvider, effectiveConnectionId, fullName, branch],
    queryFn: ({ signal }) => request<Branch>(`${rootPath}/repository-branch?${params(effectiveProvider, effectiveConnectionId, {
      full_name: fullName, branch,
    })}`, { signal }),
  })
  const resolvedBranch = listedBranch ?? (exactBranch.isSuccess ? exactBranch.data : undefined)
  function resetSelection() {
    setSearch('')
    setSelection(undefined)
    setFullName('')
    setBranch('')
    setRequestedBranch('')
    setBranchQuery('')
    setBranchPage(1)
    setPage(1)
  }
  function select(repo: Repo) {
    setSelection(repo)
    setFullName(repo.full_name)
    setBranch(repo.default_branch)
    setBranchQuery('')
    setBranchPage(1)
  }
  return <div className="repository-choice">
    <div className="repo-source-row">
      <ProviderSwitch value={effectiveProvider} onChange={next => {
        setProvider(next)
        setConnectionId(undefined)
        resetSelection()
      }} />
      <label>Repository access
        <select value={effectiveConnectionId} onChange={event => {
          setConnectionId(event.target.value)
          resetSelection()
        }}>
          <option value="">Public access</option>
          {effectiveConnectionId && !active.some(item => item.id === effectiveConnectionId) && <option value={effectiveConnectionId}>Disconnected integration</option>}
          {active.map(item => <option key={item.id} value={item.id}>{item.label} · Connected</option>)}
        </select>
      </label>
      <Link className="section-link" to={workspaceUrl(workspace.id, '/repositories')}><Link2 size={14} /> Manage connections</Link>
    </div>
    {connections.isError && <Failure error={connections.error} retry={() => void connections.refetch()} />}
    <form className="repo-search" onSubmit={event => { event.preventDefault(); setPage(1); setSearch(input.trim()) }}>
      <label className="sr-only" htmlFor="repository-search">Repository name or path</label>
      <div className="repo-search-input"><Search size={16} /><input id="repository-search" value={input}
        onChange={event => {
          const next = event.target.value
          setInput(next)
          if (effectiveConnectionId && !next.trim()) {
            setPage(1)
            setSearch('')
          }
        }}
        minLength={effectiveConnectionId ? 0 : 2} maxLength={100} required={!effectiveConnectionId}
        placeholder={effectiveConnectionId ? 'Filter your connected repositories or enter owner/repository' : 'Search repositories or enter owner/repository'} /></div>
      <Button type="submit" variant="outline" disabled={repositoryQuery.isFetching}>{effectiveConnectionId ? 'Filter' : 'Search'}</Button>
    </form>
    {repositoryQuery.isFetching && <Skeleton />}
    {repositoryQuery.isError && <Failure error={repositoryQuery.error} retry={() => void repositoryQuery.refetch()} />}
    {repositoryQuery.data && <div className="repo-results">
      {repositoryQuery.data.items.length ? (
        <ul>
          {repositoryQuery.data.items.map(repo => <li key={repo.external_id}>
            <button type="button" aria-pressed={fullName === repo.full_name} onClick={() => select(repo)}>
              <span className="project-icon"><ProviderIcon provider={repo.provider} /></span>
              <span className="repo-result-name"><strong>{repo.full_name}</strong><small>{repo.language ?? 'Language unavailable'}</small></span>
              <span className="tag">{repo.visibility === 'public' ? <Globe2 size={12} /> : <LockKeyhole size={12} />}{repo.visibility}</span>
              <small className="repo-result-date">{repo.updated_at ? dateLabel(repo.updated_at) : 'Date unavailable'}</small>
              <ChevronRight size={15} className="muted" />
            </button>
          </li>)}
        </ul>
      ) : <Empty icon={Search} title="No repositories on this page" detail="Try an exact repository path or select a different connection." />}
      {(page > 1 || repositoryQuery.data.next_page) && <div className="repo-pagination">
        <Button variant="outline" size="small" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
        <span className="muted">Page {page}</span>
        <Button variant="outline" size="small" disabled={!repositoryQuery.data.next_page}
          onClick={() => setPage(page + 1)}>Next</Button>
      </div>}
    </div>}
    {fullName && <form className="stack-form repository-selection" onSubmit={event => {
      event.preventDefault()
      onSave({ provider: effectiveProvider, connection_id: effectiveConnectionId || null, full_name: fullName, branch, root })
    }}>
      <div className="selection-title"><span className="project-icon"><GitBranch size={17} /></span>
        <div><strong>{fullName}</strong><small>{selection?.default_branch ? `Default branch: ${selection.default_branch}` : 'Selected repository'}</small></div></div>
      <div className="field-grid">
        <label>Branch<input required value={branch} onChange={event => setBranch(event.target.value)}
          onBlur={() => setRequestedBranch(branch)} maxLength={250} /></label>
        <label>Application root<input required value={root} onChange={event => setRoot(event.target.value)} maxLength={250} placeholder="." /></label>
      </div>
      {resolvedBranch && <p className="field-hint muted">Branch head <code>{resolvedBranch.sha.slice(0, 12)}</code></p>}
      {exactBranch.isError && lookupBranch && <Failure error={exactBranch.error} retry={() => void exactBranch.refetch()} />}
      {branches.isFetching && <p className="muted" role="status">Fetching branches…</p>}
      {branches.isError && <Failure error={branches.error} retry={() => void branches.refetch()} />}
      {branches.data && <div className="branch-options">
        <label>Find a branch<input value={branchQuery} onChange={event => { setBranchQuery(event.target.value); setBranchPage(1) }}
          placeholder="Filter branch names" maxLength={100} /></label>
        <div className="branch-list">{branches.data.items.map(item =>
          <Button type="button" variant="outline" size="small" key={item.name}
            aria-pressed={branch === item.name} onClick={() => setBranch(item.name)}>{item.name}</Button>)}
        </div>
        {(branchPage > 1 || branches.data.next_page) && <div className="repo-pagination">
          <Button type="button" variant="outline" size="small" disabled={branchPage === 1} onClick={() => setBranchPage(branchPage - 1)}>Previous branches</Button>
          <Button type="button" variant="outline" size="small" disabled={!branches.data.next_page} onClick={() => setBranchPage(branchPage + 1)}>More branches</Button>
        </div>}
      </div>}
      {projectName}
      {error != null && <Failure error={error} />}
      <div className="form-actions"><Button disabled={saving || !branch.trim()}>{saving ? 'Saving…' : primary}<ArrowRight size={16} /></Button></div>
    </form>}
  </div>
}

function params(provider: Provider, connectionId: string, data: Record<string, string | number>) {
  const result = new URLSearchParams({ provider })
  if (connectionId) result.set('connection_id', connectionId)
  for (const [key, value] of Object.entries(data)) result.set(key, String(value))
  return result
}

export function WorkspaceRepositories() {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const connections = useConnections()
  const root = scope(workspace.id)
  const url = workspaceUrl(workspace.id)
  const [repositoryPages, setRepositoryPages] = useState<string[]>([])
  const cursor = repositoryPages.at(-1)
  const repos = useQuery({
    queryKey: ['workspace-repositories', workspace.id, cursor],
    queryFn: () => request<Items<RepositoryRow>>(root + '/repositories' + (cursor ? '?before=' + cursor : '')),
  })
  const [connect, setConnect] = useState(false)
  const [disconnect, setDisconnect] = useState<Connection>()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState<unknown>()
  function refresh() {
    for (const key of ['connections', 'workspace-repositories', 'overview', 'audit']) {
      void client.invalidateQueries({ queryKey: [key, workspace.id] })
    }
  }
  async function operation(connection: Connection, action: 'verify' | 'revoke') {
    setBusy(connection.id)
    setError(undefined)
    try {
      await request(`${root}/connections/${connection.id}${action === 'verify' ? '/verify' : ''}`, {
        method: action === 'verify' ? 'POST' : 'DELETE', csrf: user.csrf_token,
      })
      setDisconnect(undefined)
      refresh()
    } catch (failure) { setError(failure) } finally { setBusy('') }
  }
  return <>
    <PageHeading title="Repositories" description="Manage provider access and the repositories linked to this workspace."
      actions={<>{manager(workspace.role) && <Button variant="outline" onClick={() => setConnect(true)}><Link2 size={17} /> Connect provider</Button>}
        {builder(workspace.role) && <Button asChild><Link to={url + '/import'}><GitBranch size={16} /> Import repository</Link></Button>}</>} />
    <section className="panel">
      <header className="panel-header"><div><h2>Provider connections</h2><p>GitHub App installations and GitLab scoped credentials.</p></div></header>
      {connections.isPending && <Skeleton />}
      {connections.isError && <Failure error={connections.error} retry={() => void connections.refetch()} />}
      {error != null && !disconnect && <Failure error={error} />}
      {connections.data?.items.length ? <ul className="member-list">
        {connections.data.items.map(connection => <li key={connection.id}>
          <span className="project-icon"><ProviderIcon provider={connection.provider} /></span>
          <div className="member-name"><strong>{connection.label}</strong>
            <small>{providers[connection.provider]} · Verified {dateLabel(connection.verified_at)}
              {connection.provider === 'github' && connection.has_webhook_secret ? ` · App hook /api/v1/webhooks/github/app/${connection.id}` : ''}
              {connection.installation?.last_event ? ` · Last event: ${String(connection.installation.last_event)}` : ''}</small></div>
          <span className={connection.status === 'connected' ? 'tag state-good' : 'tag'}>
            {connection.provider === 'github' && connection.status === 'connected' ? 'GitHub connected' : connection.status}</span>
          {connection.status === 'connected' && manager(workspace.role) && <>
            <Button variant="outline" size="small" disabled={busy === connection.id} onClick={() => void operation(connection, 'verify')}>Verify</Button>
            <Button variant="ghost" size="small" disabled={busy === connection.id}
              onClick={() => { setError(undefined); setDisconnect(connection) }}><Unplug size={14} /> Disconnect</Button>
          </>}
        </li>)}
      </ul> : connections.isSuccess && <Empty icon={Link2} title="No private connections" detail="Public repositories are available without credentials." />}
    </section>
    <section className="panel spaced-panel">
      <header className="panel-header"><div><h2>Linked repositories</h2><p>Repositories pinned to project branches and commits.</p></div></header>
      {repos.isPending && <Skeleton />}
      {repos.isError && <Failure error={repos.error} retry={() => void repos.refetch()} />}
      {repos.data?.items.length ? <ul className="project-list">
        {repos.data.items.map(repo => <li key={repo.id}><Link to={url + '/projects/' + repo.project_id + '?tab=repository'}>
          <span className="project-icon"><ProviderIcon provider={repo.provider} /></span>
          <span className="project-text"><strong>{repo.full_name}</strong><small>{repo.project_name} · {repo.branch} · {repo.language ?? 'Language unavailable'}</small></span>
          <span className="tag">{repo.visibility}</span><span className="tag">{repo.connection_status}</span><ChevronRight size={15} />
        </Link></li>)}
      </ul> : repos.isSuccess && <Empty icon={GitBranch} title="No linked repositories" detail="Import a repository to pin a branch and begin project detection." />}
      {(cursor || repos.data?.next_cursor) && <div className="repo-pagination">
        <Button variant="outline" size="small" disabled={!cursor} onClick={() => setRepositoryPages(repositoryPages.slice(0, -1))}>Previous</Button>
        <Button variant="outline" size="small" disabled={!repos.data?.next_cursor} onClick={() => {
          if (repos.data?.next_cursor) setRepositoryPages([...repositoryPages, repos.data.next_cursor])
        }}>Next</Button>
      </div>}
    </section>
    {connect && <ConnectDialog close={() => setConnect(false)} onSuccess={refresh} />}
    {disconnect && <Modal open onOpenChange={open => { if (!open && !busy) setDisconnect(undefined) }} title="Disconnect provider"
      description={`Disconnect ${disconnect.label} and revoke its stored credential. Remove provider webhooks first if you want to delete them there as well.`}>
      {error != null && <Failure error={error} />}
      <div className="form-actions"><Button variant="outline" disabled={Boolean(busy)} onClick={() => setDisconnect(undefined)}>Cancel</Button>
        <Button variant="danger" disabled={Boolean(busy)} onClick={() => void operation(disconnect, 'revoke')}>Disconnect and revoke</Button></div>
    </Modal>}
  </>
}

interface RepositoryRow extends Repo {
  id: string
  project_id: string
  project_name: string
  branch: string
  connection_status: string
}

function ConnectDialog({ close, onSuccess }: { close: () => void; onSuccess: () => void }) {
  const { workspace, user } = useWorkspace()
  const [provider, setProvider] = useState<Provider>('github')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const inputs = new FormData(form)
    setBusy(true)
    setError(undefined)
    try {
      const key = inputs.get('private_key')
      const privateKey = provider === 'github' && key instanceof File ? await key.text() : ''
      const body = provider === 'github' ? {
        provider, label: inputs.get('label'), app_id: inputs.get('app_id'),
        installation_id: inputs.get('installation_id') || undefined,
        installation_repository: inputs.get('installation_repository') || undefined, private_key: privateKey,
        webhook_secret: inputs.get('webhook_secret') || undefined,
      } : { provider, label: inputs.get('label'), token: inputs.get('token') }
      form.reset()
      await request(scope(workspace.id) + '/connections', { method: 'POST', csrf: user.csrf_token, body })
      onSuccess()
      close()
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  return <Modal open onOpenChange={open => { if (!open && !busy) close() }} title="Connect a provider"
    description="Use an installation or scoped credential created for this workspace.">
    <ProviderSwitch value={provider} onChange={setProvider} />
    <form className="stack-form connect-form" onSubmit={submit} key={provider}>
      <label>Connection name<input name="label" placeholder={`${providers[provider]} Platform`} required maxLength={100} /></label>
      {provider === 'github' ? <>
        <div className="field-grid"><label>App ID<input name="app_id" inputMode="numeric" pattern="[0-9]{1,20}" required /></label>
          <label>Installation ID<input name="installation_id" inputMode="numeric" pattern="[0-9]{1,20}" /></label>
          <label>Detect installation from repository<input name="installation_repository" placeholder="owner/repository" maxLength={250} /></label></div>
        <label>App private key<input type="file" name="private_key" accept=".pem" required /></label>
        <label>App webhook secret (optional)<input type="password" name="webhook_secret" autoComplete="off" minLength={12} maxLength={256}
          placeholder="Used to verify GitHub App installation, push, PR and workflow_run events" /></label>
        <p className="muted field-hint">Grant Repository Metadata (Read) and Contents, Workflows, Pull requests, Actions, Environments, Secrets, and Variables (Read &amp; write).</p>
      </> : <>
        <label>Scoped access token<input name="token" type="password" autoComplete="off" maxLength={1024} minLength={10} required /></label>
        <p className="muted field-hint">Use read_api for imports. GitLab requires an api token with project Maintainer access for hooks.</p>
      </>}
      {error != null && <Failure error={error} />}
      <div className="form-actions"><Button type="button" variant="outline" disabled={busy} onClick={close}>Cancel</Button>
        <Button disabled={busy}>{busy ? 'Verifying…' : 'Verify and connect'}</Button></div>
    </form>
  </Modal>
}
