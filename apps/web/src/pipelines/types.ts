import type { Build, Environment } from '@/repositories/types'

export type Adapter = 'checkout' | 'build' | 'test' | 'package' | 'scan' | 'deploy' | 'unavailable'
export type Status = 'pending' | 'queued' | 'preparing' | 'running' | 'waiting_for_approval' | 'succeeded' | 'failed' | 'blocked' | 'canceled' | 'skipped' | 'timed_out'
export type Provider = 'github' | 'gitlab'
export interface Stage {
  id: string; name: string; phase: number; adapter: Adapter; runtime: string; runtime_image: string; service: string; root: string
  output: string; tools: string[]; commands: string[]; dependencies: string[]; variables: string[]
  condition: 'always' | 'on_success'; timeout_seconds: number; retries: number; optional: boolean; approval: boolean
  resources: { cpus: number; memory_mb: number; processes: number; storage_mb: number }
  position: { x: number; y: number } | null; reason: string | null; report_format: string | null; scanner: string | null; selection_reason: string | null
  description?: string; stage_kind?: string; runner?: { kind: 'github-hosted' | 'self-hosted'; group: string | null } | null
  secret_variables?: string[]; continue_on_error?: boolean; stage_group?: string
}
export interface Graph { stages: Stage[] }
export interface StageCatalogItem {
  id: string; name: string; category: string; phase: number; adapter: Adapter; stage_kind: string
  scanner: string | null; available: boolean; reason: string; description: string; template: Stage
}
export interface ValidationIssue { stage_id: string | null; code: string; field: string; message: string }
export interface ValidationReport { valid: boolean; blocking_errors: ValidationIssue[]; warnings: ValidationIssue[]; summary: string }
export interface RecommendationResponse {
  graph: Graph; recommendations: { stage_id: string; title: string; category: string; reason: string }[]
  ai_used: boolean; ai_summary: string | null
}
export interface ExecutionCapabilities { cancel: boolean; rerun: boolean; retry_failed: boolean; rerun_stage: boolean; rerun_stage_reason: string }
export interface ExecutionCompare {
  base: Run & { passed: number; failed: number; findings: number }
  target: Run & { passed: number; failed: number; findings: number }
  stages: { key: string; base_status: Status | null; target_status: Status | null; base_seconds: number | null; target_seconds: number | null; delta_seconds: number | null }[]
}
export interface Version { id: string; number: number; digest: string; graph: Graph; service_configurations: Build[]; created_at: string }
export interface Policy {
  require_tests: boolean; require_source_security: boolean; require_container_security: boolean; require_approval: boolean
  stop_on_failure: boolean; max_concurrent_runs: number; max_retries: number
  required_scanners: string[]; severity_threshold: 'low' | 'medium' | 'high' | 'critical' | null
}
export interface StageRun {
  id: string; key: string; status: Status; attempt_count: number
  started_at: string | null; completed_at: string | null; failure: string | null
}
interface GitHubJob {
  id: number; status: string; conclusion: string | null; runner_name: string | null; runner_group_name: string | null
  started_at: string | null; completed_at: string | null
  steps: { number: number; name: string; status: string; conclusion: string | null }[]
}
export interface Run {
  github?: { run_id: number | null; attempt: number | null; workflow_id: string; url: string | null
    jobs: Record<string, GitHubJob>; evidence: Record<string, object>; logs_status?: string
    rate_limited_until?: string | null; last_event_at?: string | null } | null
  id: string; project_id: string; project_name?: string; status: Status; trigger: string; pipeline_version_id: string
  configuration_id: string; created_at: string; started_at: string | null; completed_at: string | null
  failure: string | null; sequence: number; graph?: Graph; stages?: StageRun[]; policy: Policy
  workflow_yaml?: string | null; capabilities?: ExecutionCapabilities
  source: { repository: string; provider: string; branch: string; environment: Environment; commit_sha: string
    variable_versions: { name: string; id: string; version: number }[] }
}
export interface ExecutionEvent { sequence: number; kind: string; created_at: string; data: Record<string, unknown> }
export interface LogItem { sequence: number; stage_id: string; attempt_id: string; level: string; text: string; created_at: string }
export interface Artifact { id: string; stage_id?: string; attempt_id?: string; kind: string; filename: string; size: number; sha256: string; expires_at: string; created_at?: string }
export interface Results {
  artifacts: Artifact[]
  tests: { attempt_id: string; stage_id: string; framework: string; passed: number; failed: number; skipped: number; details: string[]; seconds: number | null
    coverage?: { format: string; line_percent: number | null; branch_percent?: number | null; lines_covered?: number | null; lines_total?: number | null } }[]
  attempts: { id: string; stage_id: string; number: number; status: Status; created_at: string; finished_at: string | null; reason: string | null }[]
}
export interface Metrics {
  total: number; successful: number; failed: number; queued: number; active: number
  success_rate: number | null; average_seconds: number | null
  trend: { date: string; runs: number; average_seconds: number | null }[]
  failing_stages: { stage: string; count: number }[]
  health: { id: string; name: string; status: Status }[]
  recent: Run[]
}
export const terminal = new Set<Status>(['succeeded', 'failed', 'blocked', 'canceled', 'skipped', 'timed_out'])

export function duration(seconds: number | null | undefined) {
  if (seconds == null) return '—'
  if (seconds < 1) return '<1s'
  const rounded = Math.floor(seconds)
  return rounded < 60 ? `${rounded}s` : `${Math.floor(rounded / 60)}m ${rounded % 60}s`
}

export function elapsed(start: string | null, end: string | null) {
  if (!start || !end) return '—'
  return duration((Date.parse(end) - Date.parse(start)) / 1000)
}
