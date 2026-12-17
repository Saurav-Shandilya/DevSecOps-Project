import { useQuery } from '@tanstack/react-query'
import {
  ArrowDownUp, ArrowRight, ChevronDown, ChevronRight, Command, FolderKanban, History,
  LayoutGrid, LockKeyhole, LogOut, Menu, Moon, Package, PanelLeftClose, PanelLeftOpen, Plus, Search, Server, Settings2, Sun, Terminal, Users,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useDeferredValue, useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { initials, manager, request, roleNames, scope, workspaceUrl, type Theme, type User, type Workspace } from './api'
import { Brand, Failure, futureModules, Skeleton } from './components/shared'
import { Button } from './components/ui/button'
import { Modal } from './components/ui/dialog'
import { useWorkspaceSetup, WorkspaceSetupGate } from './setup-gate'

type NavItem = { name: string; path: string; icon: LucideIcon; phase?: number; restricted?: boolean }

const groups: { label: string; links: NavItem[] }[] = [
  { label: 'Workspace', links: [
    { name: 'Overview', path: '', icon: LayoutGrid },
    { name: 'Projects', path: '/projects', icon: FolderKanban },
    { name: 'Repositories', icon: futureModules.repositories.icon, path: '/repositories' },
    { name: 'Terminal', path: '/terminal', icon: Terminal },
  ] },
  { label: 'Delivery', links: [
    { name: 'Pipelines', icon: futureModules.pipelines.icon, path: '/pipelines' },
    { name: 'Releases', path: '/releases', icon: Package },
    { name: 'Deployments', path: '/deployments', icon: futureModules.deployments.icon },
    { name: 'Environments', path: '/environments', icon: Server },
    { name: 'Approval Center', icon: futureModules.approvals.icon, path: '/approvals' },
  ] },
  { label: 'Security & AI', links: [
    { name: 'Remediation', icon: futureModules.approvals.icon, path: '/remediation' },
    { name: 'Security Center', icon: futureModules.security.icon, path: '/security' },
    { name: futureModules.agents.name, icon: futureModules.agents.icon, path: '/agents' },
  ] },
  { label: 'Administration', links: [
    { name: 'Team', path: '/team', icon: Users },
    { name: 'Audit Log', path: '/audit', icon: History, restricted: true },
    { name: 'Settings', path: '/settings', icon: Settings2 },
  ] },
]

export function navItems(workspace: Workspace) {
  return groups.flatMap(group => group.links).filter(item => !item.restricted || manager(workspace.role))
}

type ShellProps = {
  user: User
  workspace: Workspace
  signOut: () => void
  signingOut: boolean
  switchTheme: (theme: Theme) => void
  themePending: boolean
  authError: unknown
}

export function Shell({ user, workspace, signOut, signingOut, switchTheme, themePending, authError }: ShellProps) {
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const sidebar = useRef<HTMLElement>(null)
  const mobileMenu = useRef<HTMLButtonElement>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const root = workspaceUrl(workspace.id)
  const suffix = location.pathname.slice(root.length)
  const setup = useWorkspaceSetup(workspace)
  const unlockedRoute = suffix === '/account' || suffix === '/team'
  const setupRequired = !setup.isComplete
  const label = !setup.isComplete && !unlockedRoute
    ? 'Workspace setup'
    : (suffix.endsWith('/onboarding') ? 'Onboarding' : suffix.includes('/executions/') ? 'Execution' :
      suffix.endsWith('/pipeline') ? 'Pipeline builder' :
      navItems(workspace).find(item => item.path && suffix.startsWith(item.path))?.name) ?? {
      '/import': 'Import & deploy', '/account': 'My profile',
    }[suffix] ?? 'Overview'
  const health = useQuery({
    queryKey: ['health'], queryFn: () => request<{ status: string }>('/health/ready'),
    refetchInterval: 30_000, staleTime: 10_000,
  })

  useEffect(() => {
    const viewport = matchMedia('(max-width: 900px)')
    function resize(event: MediaQueryListEvent) {
      if (!event.matches) setMobileOpen(false)
    }
    function keyboard(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setMobileOpen(false)
        setSearchOpen(open => !open)
      }
      if (event.key === 'Escape') setMobileOpen(false)
    }
    window.addEventListener('keydown', keyboard)
    viewport.addEventListener('change', resize)
    return () => {
      window.removeEventListener('keydown', keyboard)
      viewport.removeEventListener('change', resize)
    }
  }, [])

  useEffect(() => {
    if (!mobileOpen) return
    const opener = mobileMenu.current
    sidebar.current?.querySelector<HTMLButtonElement>('.mobile-close')?.focus()
    return () => opener?.focus()
  }, [mobileOpen])

  function trapMobileFocus(event: ReactKeyboardEvent<HTMLElement>) {
    if (!mobileOpen || event.key !== 'Tab') return
    const elements = [...event.currentTarget.querySelectorAll<HTMLElement>('a[href], button, select')]
      .filter(element => element.getClientRects().length)
    const target = event.shiftKey
      ? (document.activeElement === elements.at(0) ? elements.at(-1) : undefined)
      : (document.activeElement === elements.at(-1) ? elements.at(0) : undefined)
    if (target) {
      event.preventDefault()
      target.focus()
    }
  }

  return <div className={collapsed ? 'shell shell-collapsed' : 'shell'}>
    <a href="#main" className="skip-link">Skip to main content</a>
    {mobileOpen && <button type="button" className="mobile-backdrop" tabIndex={-1} aria-label="Dismiss navigation" onClick={() => setMobileOpen(false)} />}
    <aside ref={sidebar} id="workspace-navigation" className={mobileOpen ? 'sidebar sidebar-open' : 'sidebar'} onKeyDown={trapMobileFocus}>
      <div className="sidebar-brand">
        <Link to={root} aria-label="DevSecOps overview" onClick={() => setMobileOpen(false)}><Brand /></Link>
        <Button className="desktop-collapse" size="icon" variant="ghost"
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          aria-expanded={!collapsed} aria-controls="workspace-navigation" onClick={() => setCollapsed(!collapsed)}>
          {collapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </Button>
        <Button className="mobile-close" variant="ghost" size="icon" aria-label="Close navigation"
          onClick={() => setMobileOpen(false)}><PanelLeftClose size={18} /></Button>
      </div>
      <div className="workspace-control">
        <span className="workspace-icon">{initials(workspace.name)}</span>
        <div className="workspace-label"><strong>{workspace.name}</strong><small>{roleNames[workspace.role]}</small></div>
        <ArrowDownUp size={14} className="workspace-chevron" />
        <select aria-label="Switch workspace" value={workspace.id} onChange={event => {
          setMobileOpen(false)
          navigate(event.target.value === 'new' ? '/workspaces/new' : workspaceUrl(event.target.value))
        }}>
          {user.workspaces.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          <option value="new">+ Create workspace</option>
        </select>
      </div>
      <nav aria-label="Workspace navigation" className="sidebar-nav">
        {setupRequired && <div className="nav-group">
          <span className="nav-label">Setup required</span>
          <NavLink end to={root} title="Workspace setup"
            className={({ isActive }) => isActive || !unlockedRoute ? 'nav-link nav-active' : 'nav-link'}
            onClick={() => setMobileOpen(false)}>
            <Settings2 size={16} strokeWidth={1.9} /><span>Workspace setup</span>
          </NavLink>
        </div>}
        {groups.map(group => <div className="nav-group" key={group.label}>
          <span className="nav-label">{group.label}</span>
          {group.links.filter(item => !item.restricted || manager(workspace.role)).map(item => {
            const locked = setupRequired && item.path !== '/team'
            if (locked) {
              return <span key={item.path} className="nav-link nav-locked" aria-disabled="true"
                title={`Complete GitHub/GitLab and AI setup to unlock ${item.name}`}>
                <item.icon size={16} strokeWidth={1.9} /><span>{item.name}</span>
                <LockKeyhole size={12} className="nav-lock-icon" />
              </span>
            }
            const planned = item.phase !== undefined
            return <NavLink key={item.path} end={!item.path} to={root + item.path} title={item.name}
              className={({ isActive }) => isActive ? 'nav-link nav-active' : 'nav-link'}
              onClick={() => setMobileOpen(false)}>
              <item.icon size={16} strokeWidth={1.9} /><span>{item.name}</span>
              {planned && <span className="planned-dot" title={`Planned for Phase ${item.phase}`} />}
            </NavLink>
          })}
        </div>)}
      </nav>
      <div className="sidebar-bottom">
        <Link to={root + '/account'} className="sidebar-profile" title="My profile" onClick={() => setMobileOpen(false)}>
          <span className="avatar">{initials(user.name)}</span>
          <span className="sidebar-profile-name"><strong>{user.name}</strong><small>My account</small></span>
          <ChevronRight size={15} />
        </Link>
      </div>
    </aside>
    <div className="shell-main" inert={mobileOpen}>
      <header className="topbar">
        <Button ref={mobileMenu} variant="ghost" size="icon" className="mobile-menu" aria-label="Open navigation"
          aria-expanded={mobileOpen} aria-controls="workspace-navigation" onClick={() => setMobileOpen(!mobileOpen)}><Menu size={20} /></Button>
        <nav aria-label="Breadcrumb" className="breadcrumbs">
          <Link to={root}>{workspace.name}</Link><ChevronRight size={13} /><span aria-current="page">{label}</span>
        </nav>
        <div className="top-actions">
          <Button variant="outline" className="search-trigger" onClick={() => setSearchOpen(true)} aria-label="Search workspace">
            <Search size={15} /><span>Search workspace</span><kbd><Command size={11} /> K</kbd>
          </Button>
          {setup.isComplete && (
            <Button asChild variant="outline" size="small" title="Open Terminal Control Plane">
              <Link to={root + '/terminal'}><Terminal size={14} /><span>Terminal</span></Link>
            </Button>
          )}
          <span className={`system-state ${health.isSuccess ? 'healthy' : ''}`} title="Control plane health">
            <span className="status-dot" />{health.isPending ? 'Checking' : health.isSuccess ? 'Operational' : 'Unavailable'}
          </span>
          <span className="top-divider" />
          <Button variant="ghost" size="icon" disabled={themePending} onClick={() => switchTheme(user.theme === 'dark' ? 'light' : 'dark')}
            aria-label={user.theme === 'dark' ? 'Use light theme' : 'Use dark theme'} title={user.theme === 'dark' ? 'Use light theme' : 'Use dark theme'}>
            {user.theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
          </Button>
          <details className="profile-menu">
            <summary aria-label="User menu"><span className="avatar">{initials(user.name)}</span><ChevronDown size={13} /></summary>
            <div className="profile-popover">
              <div className="profile-info"><strong>{user.name}</strong><small>{user.email}</small></div>
              <Link to={root + '/account'} onClick={event => event.currentTarget.closest('details')?.removeAttribute('open')}>
                <Settings2 size={15} /> Profile settings
              </Link>
              <button type="button" onClick={signOut} disabled={signingOut}><LogOut size={15} />{signingOut ? 'Signing out…' : 'Sign out'}</button>
            </div>
          </details>
        </div>
      </header>
      <main id="main" className="workspace-main">
        {authError != null && <Failure error={authError} />}
        {!unlockedRoute && setup.isLoading ? <Skeleton />
          : !unlockedRoute && setup.error ? <Failure error={setup.error} retry={setup.refetch} />
          : !unlockedRoute && !setup.isComplete ? <WorkspaceSetupGate workspace={workspace} user={user} setup={setup} />
          : <Outlet context={{ user, workspace, switchTheme, themePending }} />}
      </main>
    </div>
    {searchOpen && <CommandPalette workspace={workspace} setupComplete={setup.isComplete} onClose={() => setSearchOpen(false)} />}
  </div>
}

function CommandPalette({ workspace, setupComplete, onClose }: { workspace: Workspace; setupComplete: boolean; onClose: () => void }) {
  const [value, setValue] = useState('')
  const query = useDeferredValue(value.trim())
  const root = workspaceUrl(workspace.id)
  const navigate = useNavigate()
  const results = useQuery({
    queryKey: ['search', workspace.id, query],
    enabled: setupComplete && query.length > 0,
    queryFn: ({ signal }) => request<import('./api').SearchResult[]>(scope(workspace.id) + '/search?q=' + encodeURIComponent(query), { signal }),
  })
  const shortcuts = (setupComplete ? navItems(workspace) : navItems(workspace).filter(item => item.path === '/team'))
    .filter(item => item.name.toLowerCase().includes(query.toLowerCase()))
    .slice(0, query ? 5 : 4)
  return <Modal open onOpenChange={open => { if (!open) onClose() }} title="Search workspace" description="Find projects or jump to a workspace page.">
    <div className="palette-input"><Search size={17} /><input value={value} onChange={e => setValue(e.target.value)}
      aria-label="Search projects or pages" placeholder="Search projects or pages…" maxLength={100} />
    </div>
    <div className="palette-results">
      {!setupComplete && <p className="muted">Complete GitHub/GitLab and AI model setup to unlock workspace pages.</p>}
      {setupComplete && query && results.isFetching && <Skeleton />}
      {setupComplete && results.isError && <Failure error={results.error} retry={() => void results.refetch()} />}
      {setupComplete && query && results.data?.map(result => <button type="button" key={result.id} onClick={() => {
        navigate(result.type === 'project' ? root + '/projects/' + result.id : root)
        onClose()
      }}><FolderKanban size={16} /><span>{result.name}</span><small>{result.type}</small><ArrowRight size={14} /></button>)}
      {shortcuts.map(item => <button type="button" key={item.path} onClick={() => { navigate(root + item.path); onClose() }}>
        <item.icon size={16} /><span>{item.name}</span><small>{item.phase !== undefined ? `Phase ${item.phase}` : 'Page'}</small><ArrowRight size={14} />
      </button>)}
      {!shortcuts.length && (!setupComplete || (results.isSuccess && !results.data?.length)) && <p className="muted">No matching projects or pages.</p>}
      {!query && <p className="palette-footer">Tip: press Ctrl or ⌘ + K from any workspace page.</p>}
    </div>
    <Button variant="outline" size="small" onClick={() => { navigate('/workspaces/new'); onClose() }}><Plus size={15} /> New workspace</Button>
  </Modal>
}
