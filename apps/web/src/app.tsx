import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, ArrowUpRight, FolderKanban, GitBranch, ShieldCheck, Workflow } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { ApiError, manager, request, workspaceUrl, type Theme, type User, type Workspace } from './api'
import { Brand, Empty, Failure, Skeleton } from './components/shared'
import { Button } from './components/ui/button'
import { AuditPage, OverviewPage, ProjectsPage } from './pages'
import { AccessDenied, ProfilePage, TeamPage, WorkspaceSettings } from './settings'
import { Shell } from './shell'
import { WorkspaceRepositories } from './repositories/provider-picker'
import { ConfiguredProjectPage } from './repositories/project'
import { RepositoryWizard } from './repositories/wizard'
const AgentsDashboard = lazy(() => import('./agents/workspace').then(module => ({ default: module.AgentsDashboard })))
const AiSettingsPage = lazy(() => import('./agents/settings').then(module => ({ default: module.AiSettingsPage })))
const InvestigationPage = lazy(() => import('./agents/workspace').then(module => ({ default: module.InvestigationPage })))
const AssistantPage = lazy(() => import('./agents/workspace').then(module => ({ default: module.AssistantPage })))
const MemoryPage = lazy(() => import('./agents/workspace').then(module => ({ default: module.MemoryPage })))
const SecurityCenter = lazy(() => import('./scanning/security').then(module => ({ default: module.SecurityCenter })))
const WorkspacePipelines = lazy(() => import('./pipelines/execution').then(module => ({ default: module.WorkspacePipelines })))
const ExecutionPage = lazy(() => import('./pipelines/execution').then(module => ({ default: module.ExecutionPage })))
const ProjectPipelinePage = lazy(() => import('./pipelines/builder').then(module => ({ default: module.ProjectPipelinePage })))

const RemediationDashboard = lazy(() => import('./remediation/workspace').then(module => ({ default: module.RemediationDashboard })))
const ApprovalCenter = lazy(() => import('./remediation/workspace').then(module => ({ default: module.ApprovalCenter })))
const ProposalPage = lazy(() => import('./remediation/workspace').then(module => ({ default: module.ProposalPage })))
const ComparisonPage = lazy(() => import('./remediation/workspace').then(module => ({ default: module.ComparisonPage })))
const DeploymentsPage = lazy(() => import('./delivery/workspace').then(module => ({ default: module.DeploymentsPage })))
const DeploymentPage = lazy(() => import('./delivery/workspace').then(module => ({ default: module.DeploymentPage })))
const ReleasesPage = lazy(() => import('./delivery/workspace').then(module => ({ default: module.ReleasesPage })))
const ReleasePage = lazy(() => import('./delivery/workspace').then(module => ({ default: module.ReleasePage })))
const EnvironmentsPage = lazy(() => import('./delivery/workspace').then(module => ({ default: module.EnvironmentsPage })))
const WebTerminalPage = lazy(() => import('./terminal/web-terminal').then(module => ({ default: module.WebTerminalPage })))

function Frame({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <main className="standalone"><div className="standalone-top"><Brand />{action}</div>{children}</main>
}

function AuthScreen({ invited }: { invited: boolean }) {
  const [registering, setRegistering] = useState(false)
  const queryClient = useQueryClient()
  const auth = useMutation({
    mutationFn: (body: object) => request<User>(registering ? '/auth/register' : '/auth/login', { method: 'POST', body }),
    onSuccess: user => {
      queryClient.removeQueries({ predicate: entry => entry.queryKey[0] !== 'me' })
      queryClient.setQueryData(['me'], user)
    },
  })
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    auth.mutate({
      email: String(form.get('email')),
      password: String(form.get('password')),
      ...(registering && { name: String(form.get('name')) }),
    })
  }
  return <main className="auth-shell">
    <div className="auth-main">
      <div className="auth-brand"><Brand /></div>
      <div className="auth-form-wrap">
        <h1>{registering ? 'Create your account' : 'Sign in to DevSecOps'}</h1>
        <p>{invited ? 'Use the email address that received the workspace invitation.' :
          registering ? 'Set up an account to create or join a workspace.' : 'Access your projects, team, and delivery workspace.'}</p>
        <form className="stack-form" onSubmit={submit} key={String(registering)}>
          {registering && <label>Full name<input name="name" autoComplete="name" maxLength={100} required /></label>}
          <label>Email address<input name="email" type="email" autoComplete="email" maxLength={254} required /></label>
          <div className="form-field">
            <label htmlFor="account-password">Password</label>
            <input id="account-password" name="password" type="password"
              autoComplete={registering ? 'new-password' : 'current-password'}
              minLength={registering ? 12 : 1} maxLength={128} required aria-describedby={registering ? 'password-hint' : undefined} />
            {registering && <small id="password-hint" className="muted">At least 12 characters.</small>}
          </div>
          {auth.isError && <Failure error={auth.error} />}
          <Button disabled={auth.isPending}>{auth.isPending ? 'Please wait…' : registering ? 'Create account' : 'Sign in'}<ArrowRight size={17} /></Button>
        </form>
        <p className="auth-alternative">{registering ? 'Already have an account?' : 'New to DevSecOps?'}{' '}
          <button className="text-button" type="button" disabled={auth.isPending} onClick={() => { auth.reset(); setRegistering(!registering) }}>
            {registering ? 'Sign in' : 'Create an account'}
          </button>
        </p>
      </div>
    </div>
    <aside className="auth-aside" aria-label="Platform roadmap">
      <div className="auth-aside-content">
        <h2>Delivery roadmap</h2>
        <p>Import repositories and run builds and tests. Review scanner reports in the Security Center. Release and deployment follow in later phases.</p>
        <ol className="auth-flow">
          <li><span><GitBranch size={17} /></span><div><strong>Repository integration</strong><small>GitHub and GitLab</small></div><small>Phase 2</small></li>
          <li><span><Workflow size={17} /></span><div><strong>Pipeline execution</strong><small>Build and verify changes</small></div><small>Phase 3</small></li>
          <li><span><ShieldCheck size={17} /></span><div><strong>Delivery governance</strong><small>Evidence and approvals</small></div><small>Phases 4–7</small></li>
        </ol>
      </div>
    </aside>
  </main>
}

function CreateWorkspace({ user, accountAction }: { user: User; accountAction: ReactNode }) {
  const query = useQueryClient()
  const navigate = useNavigate()
  const create = useMutation({
    mutationFn: (name: string) => request<Workspace>('/organizations', { method: 'POST', body: { name }, csrf: user.csrf_token }),
    onSuccess: (newWorkspace) => {
      query.setQueryData<User>(['me'], old => old && ({ ...old, workspaces: [...old.workspaces, newWorkspace] }))
      navigate(workspaceUrl(newWorkspace.id), { replace: true })
    },
  })
  return <Frame action={accountAction}><section className="onboard-card panel">
    <span className="empty-icon"><FolderKanban size={22} /></span>
    <h1>Create a workspace</h1><p className="muted">A workspace keeps your projects, team, and activity together.</p>
    <form className="stack-form" onSubmit={event => {
      event.preventDefault()
      create.mutate(String(new FormData(event.currentTarget).get('name')))
    }}>
      <label>Workspace name<input name="name" placeholder="e.g. Platform Engineering" maxLength={100} required /></label>
      {create.isError && <Failure error={create.error} />}
      <div className="form-actions">
        {user.workspaces.length > 0 && <Button asChild variant="outline"><Link to="/">Cancel</Link></Button>}
        <Button disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create workspace'}<ArrowRight size={16} /></Button>
      </div>
    </form>
    <Link className="section-link" to="/join">I have an invitation<ArrowUpRight size={14} /></Link>
  </section></Frame>
}

function JoinWorkspace({ user, accountAction }: { user: User; accountAction: ReactNode }) {
  const query = useQueryClient()
  const navigate = useNavigate()
  const { hash } = useLocation()
  const join = useMutation({
    mutationFn: (code: string) => request<Workspace>('/invitations/accept', { method: 'POST', csrf: user.csrf_token, body: { code } }),
    onSuccess: (workspace) => {
      query.setQueryData<User>(['me'], old => old && ({ ...old, workspaces: [...old.workspaces, workspace] }))
      navigate(workspaceUrl(workspace.id), { replace: true })
    },
  })
  return <Frame action={accountAction}><section className="onboard-card panel">
    <h1>Join a workspace</h1><p className="muted">Use the invitation sent to {user.email}.</p>
    <form className="stack-form" onSubmit={event => {
      event.preventDefault()
      join.mutate(String(new FormData(event.currentTarget).get('code')).trim())
    }}>
      <label>Invitation code<input name="code" defaultValue={hash.slice(1)} pattern="[A-Za-z0-9_\-]{43}" required /></label>
      {join.isError && <Failure error={join.error} />}
      <div className="form-actions"><Button asChild variant="outline"><Link to="/">Cancel</Link></Button>
        <Button disabled={join.isPending}>{join.isPending ? 'Joining…' : 'Join workspace'}<ArrowRight size={16} /></Button></div>
    </form>
  </section></Frame>
}

type SignedInProps = {
  user: User
  signOut: () => void
  signingOut: boolean
  switchTheme: (theme: Theme) => void
  themePending: boolean
  authError: unknown
}

function WorkspaceShell(props: SignedInProps) {
  const { id } = useParams()
  const workspace = props.user.workspaces.find(item => item.id === id)
  if (!workspace) return <Frame><section className="onboard-card panel"><Empty title="Workspace unavailable"
    detail="Return to a workspace you can access." action={<Button asChild><Link to="/">My workspaces</Link></Button>} /></section></Frame>
  return <Shell key={id} {...props} workspace={workspace} />
}

function RestrictedAudit({ user }: { user: User }) {
  const { id } = useParams()
  const workspace = user.workspaces.find(item => item.id === id)
  return workspace && manager(workspace.role) ? <AuditPage /> : <AccessDenied back={id ? workspaceUrl(id) : '/'} />
}

export function App() {
  const query = useQueryClient()
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try { return await request<User>('/me') } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: 10_000,
  })
  const user = me.data
  const location = useLocation()
  const preference = useMutation({
    mutationFn: (theme: Theme) => request<User>('/me/preferences', { method: 'PATCH', body: { theme }, csrf: user?.csrf_token }),
    onSuccess: account => query.setQueryData(['me'], account),
  })
  const logout = useMutation({
    mutationFn: () => request<void>('/auth/logout', { method: 'POST', csrf: user?.csrf_token }),
    onSuccess: () => {
      query.removeQueries({ predicate: entry => entry.queryKey[0] !== 'me' })
      query.setQueryData(['me'], null)
    },
  })
  useEffect(() => {
    if (me.isPending) return
    const theme = user?.theme ?? 'light'
    document.documentElement.classList.toggle('dark', theme === 'dark')
    try { localStorage.setItem('devsecops-theme', theme) } catch { /* Theme works without browser storage. */ }
  }, [user?.theme, me.isPending])
  if (me.isPending) return <Frame><div className="onboard-card panel"><Skeleton /></div></Frame>
  if (me.isError) return <Frame><div className="onboard-card panel"><Failure error={me.error} retry={() => void me.refetch()} /></div></Frame>
  if (!user) return <AuthScreen invited={location.pathname === '/join'} />
  const accountAction = <div className="flex items-center gap-2">
    {logout.isError && <Failure error={logout.error} />}
    <Button variant="outline" onClick={() => logout.mutate()} disabled={logout.isPending}>
      {logout.isPending ? 'Signing out…' : 'Sign out'}
    </Button>
  </div>
  return <Routes>
    <Route index element={<Navigate replace to={user.workspaces.length ? workspaceUrl(user.workspaces[0].id) : '/workspaces/new'} />} />
    <Route path="/workspaces/new" element={<CreateWorkspace user={user} accountAction={accountAction} />} />
    <Route path="/join" element={<JoinWorkspace user={user} accountAction={accountAction} />} />
    <Route path="/workspaces/:id" element={<WorkspaceShell user={user}
      signOut={() => logout.mutate()} signingOut={logout.isPending}
      switchTheme={theme => { if (theme !== user.theme) preference.mutate(theme) }}
      themePending={preference.isPending} authError={logout.error ?? preference.error} />}>
      <Route index element={<OverviewPage />} />
      <Route path="projects" element={<ProjectsPage />} />
      <Route path="projects/:projectId" element={<ConfiguredProjectPage />} />
      <Route path="projects/:projectId/onboarding" element={<RepositoryWizard />} />
      <Route path="projects/:projectId/pipeline" element={<Suspense fallback={<Skeleton />}><ProjectPipelinePage /></Suspense>} />
      <Route path="projects/:projectId/executions/:runId" element={<Suspense fallback={<Skeleton />}><ExecutionPage /></Suspense>} />
      <Route path="security" element={<Suspense fallback={<Skeleton />}><SecurityCenter /></Suspense>} />
      <Route path="pipelines" element={<Suspense fallback={<Skeleton />}><WorkspacePipelines /></Suspense>} />
      <Route path="agents" element={<Suspense fallback={<Skeleton />}><AgentsDashboard /></Suspense>} />
      <Route path="agents/settings" element={<Suspense fallback={<Skeleton />}><AiSettingsPage /></Suspense>} />
      <Route path="agents/assistant" element={<Suspense fallback={<Skeleton />}><AssistantPage /></Suspense>} />
      <Route path="agents/memory" element={<Suspense fallback={<Skeleton />}><MemoryPage /></Suspense>} />
      <Route path="agents/:projectId/:investigationId" element={<Suspense fallback={<Skeleton />}><InvestigationPage /></Suspense>} />
      <Route path="import" element={<RepositoryWizard />} />
      <Route path="repositories" element={<WorkspaceRepositories />} />
      <Route path="team" element={<TeamPage />} />
      <Route path="settings" element={<WorkspaceSettings />} />
      <Route path="account" element={<ProfilePage />} />
      <Route path="audit" element={<RestrictedAudit user={user} />} />
      <Route path="remediation" element={<Suspense fallback={<Skeleton />}><RemediationDashboard /></Suspense>} />
      <Route path="remediation/:projectId/:proposalId" element={<Suspense fallback={<Skeleton />}><ProposalPage /></Suspense>} />
      <Route path="remediation/:projectId/:proposalId/comparison" element={<Suspense fallback={<Skeleton />}><ComparisonPage /></Suspense>} />
      <Route path="approvals" element={<Suspense fallback={<Skeleton />}><ApprovalCenter /></Suspense>} />
      <Route path="deployments" element={<Suspense fallback={<Skeleton />}><DeploymentsPage /></Suspense>} />
      <Route path="deployments/:projectId/:deploymentId" element={<Suspense fallback={<Skeleton />}><DeploymentPage /></Suspense>} />
      <Route path="releases" element={<Suspense fallback={<Skeleton />}><ReleasesPage /></Suspense>} />
      <Route path="releases/:projectId/:releaseId" element={<Suspense fallback={<Skeleton />}><ReleasePage /></Suspense>} />
      <Route path="environments" element={<Suspense fallback={<Skeleton />}><EnvironmentsPage /></Suspense>} />
      <Route path="terminal" element={<Suspense fallback={<Skeleton />}><WebTerminalPage /></Suspense>} />
      <Route path="*" element={<Empty title="Page unavailable" detail="Return to your workspace or use navigation to find a page."
        action={<Button asChild><Link to="/">Workspace overview</Link></Button>} />} />
    </Route>
    <Route path="*" element={<Navigate replace to="/" />} />
  </Routes>
}
