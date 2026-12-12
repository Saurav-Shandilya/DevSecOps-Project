import { ArrowRight, Box, CircleAlert, Fingerprint, FolderKanban, Layers2, ShieldCheck, Workflow } from 'lucide-react'
import type { ComponentType, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { ApiError } from '@/api'
import { Button } from './ui/button'

export function Brand() {
  return <div className="brand">
    <span className="brand-mark"><ShieldCheck size={19} strokeWidth={2.15} /></span>
    <span className="brand-name">DevSecOps<span>CONTROL PLANE</span></span>
  </div>
}

export function PageHeading({ title, description, actions }: { title: string; description: string; actions?: ReactNode }) {
  return <header className="page-heading">
    <div><h1>{title}</h1><p>{description}</p></div>{actions && <div className="page-actions">{actions}</div>}
  </header>
}

export function Empty({ icon: Icon = Box, title, detail, action }: {
  icon?: ComponentType<{ size?: number }>
  title: string
  detail: string
  action?: ReactNode
}) {
  return <div className="empty">
    <span className="empty-icon"><Icon size={20} /></span>
    <h3>{title}</h3><p>{detail}</p>{action}
  </div>
}

export function Failure({ error, retry, action }: { error: unknown; retry?: () => void; action?: ReactNode }) {
  const message = error instanceof ApiError ? error.message : 'The platform could not be reached. Try again shortly.'
  return <div role="alert" className="error-block">
    <CircleAlert size={17} /><span>{message}</span>
    {action ?? (retry && <Button variant="outline" size="small" onClick={retry}>Retry</Button>)}
  </div>
}

export function Skeleton() {
  return <div role="status" aria-label="Loading" className="loading-stacks">
    <span /><span /><span />
  </div>
}

export const onboarding = [
  { title: 'Import repository', detail: 'Authorize GitHub or GitLab and choose a repository, branch, and root.', phase: 2 },
  { title: 'Detect project', detail: 'Review the framework, manifests, commands, and environment requirements.', phase: 2 },
  { title: 'Configure build', detail: 'Set runtime, build and test commands, and the application port.', phase: 2 },
  { title: 'Configure variables', detail: 'Set scoped configuration and secrets by entry, paste, or upload.', phase: 2 },
  { title: 'Configure pipeline', detail: 'Review generated jobs, dependencies, required checks, and approval gates.', phase: 3 },
  { title: 'Configure policies', detail: 'Review inherited thresholds, test coverage, retries, and permissions.', phase: 3 },
  { title: 'Configure deployment', detail: 'Select an authorized environment and validate its deployment target.', phase: 7 },
  { title: 'Review and start', detail: 'Review the pinned configuration and run the pipeline.', phase: 3 },
]

export const futureModules = {
  repositories: { name: 'Repositories', phase: 2, icon: FolderKanban, description: 'Connect authorized GitHub and GitLab repositories and manage their branches and triggers.' },
  pipelines: { name: 'Pipelines', phase: 3, icon: Workflow, description: 'Generate, validate, and execute pipeline graphs with live stage updates and logs.' },
  security: { name: 'Security Center', phase: 4, icon: ShieldCheck, description: 'Review findings and scanner coverage for your authorized source and release artifacts.' },
  agents: { name: 'AI Agents', phase: 5, icon: Fingerprint, description: 'Investigate failures and review evidence, agent tool calls, and structured recommendations.' },
  approvals: { name: 'Approvals', phase: 6, icon: ShieldCheck, description: 'Review sign-off requests for remediation, security exceptions, and sensitive operations.' },
  deployments: { name: 'Deployments', phase: 7, icon: Layers2, description: 'Roll out approved releases by digest, verify their health, and review rollback history.' },
}

export function SectionLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className="section-link">{children}<ArrowRight size={14} /></Link>
}
