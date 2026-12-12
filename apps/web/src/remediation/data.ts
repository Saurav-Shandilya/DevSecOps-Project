import { scope, workspaceUrl } from '@/api'

export type ItemList<T> = { items: T[] }
export type Activity = { id: string; kind: string; project_id: string; proposal_id?: string; created_at: string }
export type Proposal = {
  id: string; project_id: string; investigation_id: string; original_run_id: string; finding_id?: string
  category: string; state: string; reason?: string; generation: number; created_at: string
  issue: { stage?: string; rule?: string; path?: string; reason?: string }
}
export type Approval = {
  id: string; project_id: string; risk: string; kind: string; state: string; digest: string
  requested_by: string; expires_at: string; created_at: string; agent: string
}
export type ApprovalDetail = Approval & {
  proposal_id?: string; required_reviewers: number; assigned_reviewer?: string; binding: Record<string, unknown>
  decisions: { id: string; actor_id: string; action: string; comment: string; created_at: string }[]
  events: Activity[]
}
type Patch = {
  id: string; number: number; base_sha: string; checksum: string; diff: string; files: string[]; risk: string
  plan: { hypothesis: string; expected: string; side_effects: string; required_checks: string[]; required_permissions: string[] }
  validation: { original: string; modified: string; path: string; checks: string[]; commit: string }
  model: { provider: string; model: string }
}
type Run = {
  run_id: string; commit: string; status: string; build: Record<string, string>
  tests: Record<string, { failed: number; passed: number; skipped: number }>
  findings: { critical: number | null; high: number | null }
  policy: { run_status: string; required_scans: string[] }
  scans: Record<string, { id: string; status: string; digest: string }>
}
type Verification = {
  state: string; failures: string[]; limitations: string[]; new_findings: string[]; changed_files: string[]
  changed_dependencies?: { package: string; before_versions: string[]; after_versions: string[] }[]
}
export type Attempt = {
  state: string; validation_run_id?: string; verification?: Verification
  operation: { reason?: string; branch?: string; commit?: string; provider?: string
    remote_request?: { state: string; reason?: string; number?: number; url?: string; merged?: boolean; review_states?: string[] } }
}
export type Detail = Proposal & { patch?: Patch; approval?: Approval; attempt?: Attempt; events: Activity[] }
export type Comparison = { before: Run; after: Run | null; verification?: Verification; attempts: Attempt[] }

export const projectPath = (workspace: string, project: string) => scope(workspace) + '/projects/' + project + '/remediation'
export const detailUrl = (workspace: string, project: string, proposal: string) =>
  workspaceUrl(workspace, '/remediation/' + project + '/' + proposal)
export const label = (value: string) => value.replaceAll('_', ' ').replaceAll('.', ' ').replace(/^./, char => char.toUpperCase())
