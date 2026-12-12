export type Provider = 'github' | 'gitlab'
export type Environment = 'development' | 'preview' | 'testing' | 'staging' | 'production'
export type Availability = 'build' | 'runtime' | 'both'

export const providers = { github: 'GitHub', gitlab: 'GitLab' }
export const environmentNames: Record<Environment, string> = {
  development: 'Development', preview: 'Preview', testing: 'Testing', staging: 'Staging', production: 'Production',
}

export interface Connection {
  id: string
  provider: Provider
  label: string
  status: 'connected' | 'revoked'
  verified_at: string
  has_webhook_secret?: boolean
  installation?: Record<string, unknown>
}
export interface Repo {
  provider: Provider
  external_id: string
  full_name: string
  url: string
  visibility: string
  language: string | null
  updated_at: string | null
  default_branch: string
}
export interface Selection {
  provider: Provider
  connection_id: string | null
  full_name: string
  branch: string
  root: string
}
export interface Repository extends Omit<Repo, 'provider'>, Omit<Selection, 'provider'> {
  provider: Provider | 'fixture'
  id: string
  commit_sha: string
  execution_provider?: 'github-actions' | 'local'
  connection_status: 'public' | 'connected' | 'revoked'
}
export interface Branch { name: string; sha: string; protected: boolean }
export interface Commit { sha: string; author: string | null; date: string | null }
export interface Service {
  root: string
  name: string
  framework: string
  technologies?: string[]
  language: string
  manager: string
  runtime: string
  testing: string[]
  entry_point: string
  evidence: string
  commands: { install: string; build: string; test: string; start: string }
  output_directory: string
  dockerfile: string
  port: number | null
}
export interface Hint { name: string; evidence: { file: string; line: number }[]; required: null }
export interface Detection {
  id: string
  commit_sha: string
  root: string
  languages: string[]
  services: Service[]
  monorepo: boolean
  manifests: string[]
  files: string[]
  dockerfiles: string[]
  compose_files: string[]
  workflows: string[]
  environment_hints: Hint[]
  coverage_limited: boolean
  warnings: string[]
}
export interface Build {
  project_name: string
  framework: string
  root: string
  runtime_version: string
  install: string
  build: string
  test: string
  start: string
  output_directory: string
  port: number | null
  dockerfile: string
  timeout_seconds: number
}
export interface Draft {
  project_id: string
  project_name: string
  revision: number
  step: number
  archived_at: string | null
  repository: Repository | null
  detection: Detection | null
  build: Build | null
}
export interface Variable {
  id: string
  name: string
  version: number
  version_id: string
  sensitive: boolean
  required: boolean
  availability: Availability
  configured: boolean
  revoked: boolean
  deleted: boolean
  public_exposure: boolean
  updated_at: string
}
export interface Variables {
  name: Environment
  revision: number
  items: Variable[]
  hints: Hint[]
  missing_required: string[]
}
export interface Configuration {
  id: string
  number: number
  digest: string
  created_at: string
  snapshot: {
    environment: Environment
    repository: string
    branch: string
    commit_sha: string
    build: Build
    variable_versions: { name: string; version: number; id: string }[]
    variables_skipped: boolean
  }
}
export interface Items<T> { items: T[]; next_page?: number | null; next_cursor?: string | null }
export function projectPath(workspaceId: string, projectId: string) {
  return `/organizations/${encodeURIComponent(workspaceId)}/projects/${encodeURIComponent(projectId)}`
}
export function frontendExposure(name: string) {
  return /^(VITE_|NEXT_PUBLIC_)/.test(name)
}
