export type Role = 'owner' | 'administrator' | 'developer' | 'reviewer' | 'viewer'
export type Theme = 'light' | 'dark'
export interface Workspace { id: string; name: string; slug: string; role: Role; created_at: string }
export interface User { id: string; name: string; email: string; theme: Theme; workspaces: Workspace[]; csrf_token: string }
export interface Project { id: string; name: string; slug: string; description: string; created_at: string; has_repository: boolean; archived_at: string | null }
export interface Activity { id: string; actor_name: string; action: string; subject: string; created_at: string }
export interface Overview {
  workspace: Workspace
  project_count: number
  member_count: number
  recent_projects: Project[]
  recent_activity: Activity[]
}
export interface Member { user_id: string; name: string; email: string; role: Role; created_at: string }
export interface Invitation { id: string; email: string; role: Role; expires_at: string }
export interface SearchResult { id: string; type: 'workspace' | 'project'; name: string; workspace_id: string }

interface ProblemIssue { field: string; code: string; message: string }

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly issues: ProblemIssue[] = []) {
    super(message)
  }
}

export async function request<T>(path: string, options: { method?: string; body?: object; csrf?: string; signal?: AbortSignal } = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json' })
  const multipart = options.body instanceof FormData
  if (options.body && !multipart) headers.set('Content-Type', 'application/json')
  if (options.csrf) headers.set('X-CSRF-Token', options.csrf)
  const response = await fetch(`/api/v1${path}`, {
    method: options.method ?? 'GET',
    body: multipart ? options.body as FormData : options.body ? JSON.stringify(options.body) : undefined,
    credentials: 'same-origin',
    headers,
    signal: options.signal,
  })
  if (!response.ok) {
    const problem = await response.json().catch(() => null)
    throw new ApiError(response.status, problem?.code ?? 'request_failed',
      problem?.title ?? 'Unable to complete the request.', Array.isArray(problem?.issues) ? problem.issues : [])
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function scope(id: string) {
  return `/organizations/${encodeURIComponent(id)}`
}

export function workspaceUrl(id: string, path = '') {
  return `/workspaces/${encodeURIComponent(id)}${path}`
}

export function manager(role: Role) {
  return role === 'owner' || role === 'administrator'
}

export function builder(role: Role) {
  return manager(role) || role === 'developer'
}

export const roleNames: Record<Role, string> = {
  owner: 'Owner', administrator: 'Administrator', developer: 'Developer', reviewer: 'Reviewer', viewer: 'Viewer',
}

export function dateLabel(value: string) {
  return new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' })
    .format(new Date(value))
}

export function initials(name: string) {
  return name.trim().split(/\s+/).slice(0, 2).map(word => word[0]?.toUpperCase()).join('')
}
