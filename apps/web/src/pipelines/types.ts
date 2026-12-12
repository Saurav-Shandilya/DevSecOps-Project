import type { Build, Environment } from '@/repositories/types'

export type Adapter = 'checkout' | 'build' | 'test' | 'package' | 'scan' | 'unavailable'
export type Status = 'pending' | 'queued' | 'preparing' | 'running' | 'waiting_for_approval' | 'succeeded' | 'failed' | 'blocked' | 'canceled' | 'skipped' | 'timed_out'
export type Provider = 'github' | 'gitlab'
export interface Stage {
  id: string; name: string; phase: number; adapter: Adapter; runtime: string; runtime_image: string; service: string; root: string
  output: string; tools: string[]; commands: string[]; dependencies: string[]; variables: string[]
  condition: 'always' | 'on_success'; timeout_seconds: number; retries: number; optional: boolean; approval: boolean
  resources: { cpus: number; memory_mb: number; processes: number; storage_mb: number }
  position: { x: number; y: number } | null; reason: string | null; report_format: string | null; scanner: string | null; selection_reason: string | null
}
export interface Graph { stages: Stage[] }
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
    jobs: Record<string, GitHubJob>; evidence: Record<string, object> } | null
  id: string; project_id: string; project_name?: string; status: Status; trigger: string; pipeline_version_id: string
  configuration_id: string; created_at: string; started_at: string | null; completed_at: string | null
  failure: string | null; sequence: number; graph?: Graph; stages?: StageRun[]; policy: Policy
  source: { repository: string; provider: string; branch: string; environment: Environment; commit_sha: string
    variable_versions: { name: string; id: string; version: number }[] }
}
export interface ExecutionEvent { sequence: number; kind: string; created_at: string; data: Record<string, unknown> }
export interface LogItem { sequence: number; stage_id: string; attempt_id: string; level: string; text: string; created_at: string }
export interface Artifact { id: string; kind: string; filename: string; size: number; sha256: string; expires_at: string }
export interface Results {
  artifacts: Artifact[]
  tests: { attempt_id: string; stage_id: string; framework: string; passed: number; failed: number; skipped: number; details: string[]; seconds: number | null }[]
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
