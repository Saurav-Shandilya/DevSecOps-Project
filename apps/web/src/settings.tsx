import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Copy, Moon, Sun, UserPlus, Users } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { dateLabel, initials, manager, request, roleNames, scope, workspaceUrl, type Invitation, type Member, type Role,
  type User, type Workspace } from './api'
import { Empty, Failure, PageHeading, Skeleton } from './components/shared'
import { Button } from './components/ui/button'
import { Modal } from './components/ui/dialog'
import { useWorkspace } from './pages'

export function WorkspaceSettings() {
  const { user, workspace } = useWorkspace()
  const query = useQueryClient()
  const save = useMutation({
    mutationFn: (name: string) => request<Workspace>(scope(workspace.id), {
      method: 'PATCH', body: { name }, csrf: user.csrf_token,
    }),
    onSuccess: (updated) => {
      query.setQueryData<User>(['me'], old => old && ({
        ...old, workspaces: old.workspaces.map(item => item.id === updated.id ? updated : item),
      }))
      void query.invalidateQueries({ queryKey: ['overview', workspace.id] })
      void query.invalidateQueries({ queryKey: ['audit', workspace.id] })
    },
  })
  return <>
    <PageHeading title="Workspace settings" description="Manage this workspace and review your current access."
      actions={manager(workspace.role) && <Button asChild variant="outline">
        <Link to={workspaceUrl(workspace.id, '/agents/settings')}>AI provider settings</Link></Button>} />
    <section className="panel settings-panel">
      <header className="panel-header"><div><h2>General</h2><p>The workspace name appears in navigation and team invitations.</p></div></header>
      <form className="stack-form panel-form" onSubmit={event => {
        event.preventDefault()
        save.mutate(String(new FormData(event.currentTarget).get('name')))
      }}>
        <label>Workspace name<input name="name" defaultValue={workspace.name} maxLength={100} required readOnly={!manager(workspace.role)} /></label>
        <dl className="property-list"><div><dt>Workspace key</dt><dd><code>{workspace.slug}</code></dd></div>
          <div><dt>Your role</dt><dd>{roleNames[workspace.role]}</dd></div></dl>
        {save.isError && <Failure error={save.error} />}
        {save.isSuccess && <p className="success-message" role="status"><Check size={15} /> Workspace updated.</p>}
        {manager(workspace.role) && <div><Button disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save changes'}</Button></div>}
      </form>
    </section>
  </>
}

export function ProfilePage() {
  const { user, switchTheme, themePending } = useWorkspace()
  const query = useQueryClient()
  const save = useMutation({
    mutationFn: (name: string) => request<User>('/me', { method: 'PATCH', body: { name }, csrf: user.csrf_token }),
    onSuccess: profile => query.setQueryData(['me'], profile),
  })
  return <>
    <PageHeading title="My profile" description="Update your account details and appearance." />
    <div className="settings-layout">
      <section className="panel">
        <header className="panel-header"><div><h2>Personal details</h2><p>Your name is displayed to workspace members.</p></div></header>
        <form className="stack-form panel-form" onSubmit={event => {
          event.preventDefault()
          save.mutate(String(new FormData(event.currentTarget).get('name')))
        }}>
          <label>Full name<input name="name" defaultValue={user.name} maxLength={100} required /></label>
          <label>Email address<input type="email" value={user.email} readOnly /></label>
          {save.isError && <Failure error={save.error} />}
          {save.isSuccess && <p className="success-message" role="status"><Check size={15} /> Profile updated.</p>}
          <div><Button disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Save profile'}</Button></div>
        </form>
      </section>
      <section className="panel">
        <header className="panel-header"><div><h2>Appearance</h2><p>Theme preference follows your account when you sign in.</p></div></header>
        <div className="theme-options" aria-label="Theme">
          <Button variant="outline" aria-pressed={user.theme === 'light'} disabled={themePending} onClick={() => switchTheme('light')}><Sun size={17} /> Light</Button>
          <Button variant="outline" aria-pressed={user.theme === 'dark'} disabled={themePending} onClick={() => switchTheme('dark')}><Moon size={17} /> Dark</Button>
        </div>
      </section>
    </div>
  </>
}

export function TeamPage() {
  const { user, workspace } = useWorkspace()
  const query = useQueryClient()
  const root = scope(workspace.id)
  const canManage = manager(workspace.role)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [revocation, setRevocation] = useState<{ kind: 'memberships' | 'invitations'; id: string; name: string }>()
  const members = useQuery({ queryKey: ['members', workspace.id], queryFn: () => request<Member[]>(root + '/memberships') })
  const invitations = useQuery({ queryKey: ['invites', workspace.id], enabled: canManage,
    queryFn: () => request<Invitation[]>(root + '/invitations') })
  function refresh() {
    for (const key of ['members', 'invites', 'overview', 'audit']) {
      void query.invalidateQueries({ queryKey: [key, workspace.id] })
    }
  }
  const roleChange = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) => request<void>(root + '/memberships/' + userId, {
      method: 'PATCH', csrf: user.csrf_token, body: { role },
    }),
    onSuccess: (_, { userId, role }) => {
      query.setQueryData<Member[]>(['members', workspace.id], list =>
        list?.map(person => person.user_id === userId ? { ...person, role } : person))
      refresh()
    },
  })
  const revoke = useMutation({
    mutationFn: ({ kind, id }: { kind: string; id: string }) => request<void>(root + '/' + kind + '/' + id, {
      method: 'DELETE', csrf: user.csrf_token,
    }),
    onSuccess: () => { refresh(); setRevocation(undefined) },
  })
  const assignable: Role[] = workspace.role === 'owner' ? ['administrator', 'developer', 'reviewer', 'viewer'] : ['developer', 'reviewer', 'viewer']
  return <>
    <PageHeading title="Team" description="Manage workspace access and review member roles."
      actions={canManage && <Button onClick={() => setInviteOpen(true)}><UserPlus size={17} /> Invite member</Button>} />
    <section className="panel">
      <header className="panel-header"><div><h2>Members</h2><p>People with access to {workspace.name}.</p></div></header>
      {members.isPending && <Skeleton />}
      {members.isError && <Failure error={members.error} retry={() => void members.refetch()} />}
      {roleChange.isError && <Failure error={roleChange.error} />}
      {roleChange.isSuccess && <p className="member-status success-message" role="status"><Check size={15} /> Role updated.</p>}
      {members.data && <ul className="member-list">
        {members.data.map(person => {
          const editable = canManage && person.role !== 'owner' && (person.role !== 'administrator' || workspace.role === 'owner')
          return <li key={person.user_id}>
            <span className="avatar">{initials(person.name)}</span>
            <div className="member-name"><strong>{person.name}{person.user_id === user.id && <span className="muted"> (you)</span>}</strong><small>{person.email}</small></div>
            {editable ? <><label className="sr-only" htmlFor={person.user_id}>Role for {person.name}</label>
              <select id={person.user_id} value={person.role} disabled={roleChange.isPending}
                onChange={event => roleChange.mutate({ userId: person.user_id, role: event.target.value as Role })}>
                {assignable.map(role => <option key={role} value={role}>{roleNames[role]}</option>)}
              </select>
              <Button variant="ghost" size="small" onClick={() => setRevocation({ kind: 'memberships', id: person.user_id, name: person.name })}>Remove</Button>
            </> : <span className="tag">{roleNames[person.role]}</span>}
          </li>
        })}
      </ul>}
    </section>
    {canManage && <section className="panel spaced-panel">
      <header className="panel-header"><div><h2>Pending invitations</h2><p>Single-use invitation links expire after three days.</p></div></header>
      {invitations.isPending && <Skeleton />}
      {invitations.isError && <Failure error={invitations.error} retry={() => void invitations.refetch()} />}
      {invitations.data?.length ? <ul className="member-list">{invitations.data.map(invite => <li key={invite.id}>
        <div className="member-name"><strong>{invite.email}</strong><small>Expires {dateLabel(invite.expires_at)}</small></div>
        <span className="tag">{roleNames[invite.role]}</span>
        {(invite.role !== 'administrator' || workspace.role === 'owner') &&
          <Button variant="ghost" size="small" onClick={() => setRevocation({ kind: 'invitations', id: invite.id, name: invite.email })}>Revoke</Button>}
      </li>)}</ul> : invitations.isSuccess && <Empty icon={Users} title="No pending invitations" detail="Invite someone to collaborate in this workspace." />}
    </section>}
    {inviteOpen && <InviteDialog user={user} workspace={workspace} roles={assignable} close={() => setInviteOpen(false)} refresh={refresh} />}
    {revocation && <Modal open onOpenChange={open => { if (!open && !revoke.isPending) { revoke.reset(); setRevocation(undefined) } }}
      title={revocation.kind === 'memberships' ? 'Remove member' : 'Revoke invitation'}
      description={`${revocation.name} will lose access granted by this workspace action.`}>
      {revoke.isError && <Failure error={revoke.error} />}
      <div className="form-actions"><Button variant="outline" disabled={revoke.isPending} onClick={() => { revoke.reset(); setRevocation(undefined) }}>Cancel</Button>
        <Button variant="danger" disabled={revoke.isPending} onClick={() => revoke.mutate(revocation)}>
          {revoke.isPending ? 'Applying…' : revocation.kind === 'memberships' ? 'Remove access' : 'Revoke invitation'}
        </Button></div>
    </Modal>}
  </>
}

function InviteDialog({ user, workspace, roles, close, refresh }: {
  user: User
  workspace: Workspace
  roles: Role[]
  close: () => void
  refresh: () => void
}) {
  const [copy, setCopy] = useState<'idle' | 'done' | 'unavailable'>('idle')
  const create = useMutation({
    mutationFn: (body: { email: string; role: string }) => request<{ invitation: Invitation; code: string }>(
      scope(workspace.id) + '/invitations', { method: 'POST', csrf: user.csrf_token, body }),
    onSuccess: refresh,
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    create.mutate({ email: String(form.get('email')), role: String(form.get('role')) })
  }
  const link = create.data ? location.origin + '/join#' + create.data.code : ''
  return <Modal open onOpenChange={open => { if (!open && !create.isPending) close() }}
    title={link ? 'Invitation ready' : 'Invite a member'}
    description={link ? 'Share this link directly with the intended recipient. The link is shown once.' : 'Set a role for the recipient and generate a private invitation link.'}>
    {link ? <div className="stack-form"><label>Invitation link<input readOnly value={link} onFocus={event => event.currentTarget.select()} /></label>
      <div className="form-actions"><Button variant="outline" onClick={close}>Done</Button>
        <Button onClick={async () => {
          try { await navigator.clipboard.writeText(link); setCopy('done') } catch { setCopy('unavailable') }
        }}><Copy size={15} />{copy === 'done' ? 'Copied' : 'Copy link'}</Button></div>
      {copy === 'unavailable' && <p role="status" className="muted">Select the invitation link to copy it manually.</p>}
    </div> : <form className="stack-form" onSubmit={submit}>
      <label>Email<input name="email" type="email" required maxLength={254} placeholder="teammate@example.com" /></label>
      <label>Workspace role<select name="role" defaultValue="developer">{roles.map(role =>
        <option key={role} value={role}>{roleNames[role]}</option>)}</select></label>
      {create.isError && <Failure error={create.error} />}
      <div className="form-actions"><Button type="button" variant="outline" onClick={close} disabled={create.isPending}>Cancel</Button>
        <Button disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Generate invitation'}</Button></div>
    </form>}
  </Modal>
}

export function AccessDenied({ back }: { back: string }) {
  return <div className="panel"><Empty icon={Users} title="You don’t have access to this page"
    detail="Ask a workspace owner or administrator if you need access."
    action={<Button asChild variant="outline"><Link to={back}>Back to overview</Link></Button>} /></div>
}
