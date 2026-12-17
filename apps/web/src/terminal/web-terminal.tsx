import { useQuery } from '@tanstack/react-query'
import { Play, RotateCcw, Square, Terminal as TerminalIcon, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError, manager, request, scope, type Overview, type Project, type SearchResult } from '@/api'
import { aiPath, finalStates as aiFinalStates, label as aiLabel, type Investigation } from '@/agents/data'
import { PageHeading } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { projectPath, type Items } from '@/repositories/types'
import { terminal as terminalRunStates, type ExecutionCompare, type LogItem, type Results, type Run, type StageRun, type Status } from '@/pipelines/types'
import { projectPath as remediationProjectPath, type ItemList as RemediationList, type Proposal } from '@/remediation/data'

type LineTone = 'cmd' | 'ok' | 'warn' | 'err' | 'dim' | 'accent' | 'diff-add' | 'diff-del' | 'diff-hunk' | 'plain'

interface TermLine {
  id: number
  text: string
  tone: LineTone
}

const COMMANDS = [
  'help', 'health', 'overview', 'projects', 'use', 'repos', 'detect',
  'pipelines', 'yaml', 'launch', 'runs', 'status', 'watch', 'retry', 'rerun', 'cancel', 'compare',
  'logs', 'ai list', 'ai analyze', 'ai show', 'ai usage',
  'findings', 'finding', 'remediation list', 'remediation launch', 'remediation diff', 'remediation approve',
  'releases', 'package', 'deployments', 'audit', 'clear',
]

const QUICK_CHIPS = [
  { label: 'help', cmd: 'help' },
  { label: 'health', cmd: 'health' },
  { label: 'overview', cmd: 'overview' },
  { label: 'runs', cmd: 'runs' },
  { label: 'watch latest', cmd: 'watch latest' },
  { label: 'logs (errors)', cmd: 'logs latest all error' },
  { label: 'ai analyze', cmd: 'ai analyze latest' },
  { label: 'remediation', cmd: 'remediation list' },
  { label: 'findings', cmd: 'findings' },
  { label: 'deployments', cmd: 'deployments' },
]

function resolvePrefix<T extends { id: string }>(items: T[], ref: string): T | undefined {
  if (!ref || ref === 'latest') return items[0]
  return items.find(x => x.id === ref) ?? items.find(x => x.id.startsWith(ref))
}

function progressAscii(done: number, total: number, width = 24): string {
  if (total <= 0) return '[' + '-'.repeat(width) + '] 0%'
  const ratio = Math.max(0, Math.min(1, done / total))
  const filled = Math.round(ratio * width)
  const pct = Math.round(ratio * 100)
  return `[${'#'.repeat(filled)}${'-'.repeat(width - filled)}] ${pct}% (${done}/${total})`
}

function resolveStageState(st: StageRun, run: Run): { status: Status; steps: string; failedSteps: string[] } {
  const job = run.github?.jobs?.[st.key]
  let status: Status = st.status
  if (!['succeeded', 'failed', 'timed_out', 'canceled', 'skipped', 'blocked'].includes(status) && job) {
    if (job.status === 'completed') {
      status = job.conclusion === 'success' ? 'succeeded'
        : job.conclusion === 'cancelled' ? 'canceled'
        : job.conclusion === 'timed_out' ? 'timed_out'
        : job.conclusion === 'skipped' ? 'skipped'
        : 'failed'
    } else if (job.status === 'in_progress') status = 'running'
    else if (job.status === 'queued') status = 'queued'
  }
  const steps = job?.steps ?? []
  const doneSteps = steps.filter(s => s.status === 'completed').length
  const failedSteps = steps.filter(s => s.conclusion === 'failure' || s.conclusion === 'timed_out').map(s => s.name)
  return {
    status,
    steps: steps.length ? `${doneSteps}/${steps.length} steps` : 'local',
    failedSteps,
  }
}

export function WebTerminalPage() {
  const { workspace, user } = useWorkspace()
  const [searchParams] = useSearchParams()
  const [lines, setLines] = useState<TermLine[]>([
    { id: 1, tone: 'accent', text: 'DevSecOps Control Plane — Web Terminal (type "help" for all commands)' },
    { id: 2, tone: 'dim', text: `Authenticated as ${user.email} in workspace "${workspace.name}" (${workspace.role}).` },
  ])
  const [input, setInput] = useState('')
  const [history, setHistory] = useState<string[]>([])
  const [historyIdx, setHistoryIdx] = useState(-1)
  const [busy, setBusy] = useState(false)
  const [watching, setWatching] = useState(false)
  const [activeProjectId, setActiveProjectId] = useState('')

  const nextId = useRef(10)
  const abortRef = useRef<AbortController | null>(null)
  const viewportRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const ranInitial = useRef(false)

  const projectsQuery = useQuery({
    queryKey: ['terminal-projects', workspace.id],
    queryFn: () => request<Project[]>(scope(workspace.id) + '/projects'),
  })

  useEffect(() => {
    const list = projectsQuery.data ?? []
    if (!activeProjectId && list.length > 0) {
      setActiveProjectId(list[0].id)
    }
  }, [projectsQuery.data, activeProjectId])

  useEffect(() => {
    if (viewportRef.current) {
      viewportRef.current.scrollTop = viewportRef.current.scrollHeight
    }
  }, [lines])

  const append = useCallback((text: string, tone: LineTone = 'plain') => {
    const chunks = text.split('\n')
    setLines(prev => [
      ...prev.slice(-900),
      ...chunks.map(chunk => ({ id: ++nextId.current, text: chunk, tone })),
    ])
  }, [])

  function stopActiveWatch() {
    abortRef.current?.abort()
    abortRef.current = null
    setWatching(false)
    setBusy(false)
  }

  const runCommand = useCallback(async (rawInput: string) => {
    function requireProjectId(): string {
      const id = activeProjectId || projectsQuery.data?.[0]?.id || ''
      if (!id) throw new Error('No project found in this workspace. Create or import a project first.')
      return id
    }

    async function ensureSharing(pid: string) {
      if (!manager(workspace.role)) return
      await request(aiPath(workspace.id, pid) + '/sharing', {
        method: 'PUT',
        csrf: user.csrf_token,
        body: { allow_external: true },
      })
    }

    async function printRunSnapshot(pid: string, runId: string, replaceWatchFrame = false) {
      const pp = projectPath(workspace.id, pid)
      const [run, results, security] = await Promise.all([
        request<Run>(`${pp}/executions/${runId}`),
        request<Results>(`${pp}/executions/${runId}/results`),
        request<{ items: { scanner: string; counts: Record<string, number> }[] }>(`${pp}/executions/${runId}/security`),
      ])

      const specs = new Map((run.graph?.stages ?? []).map(s => [s.id, s]))
      const stages = [...(run.stages ?? [])].sort((a, b) => (specs.get(a.key)?.phase ?? 99) - (specs.get(b.key)?.phase ?? 99))
      const resolved = stages.map(st => ({ st, spec: specs.get(st.key), info: resolveStageState(st, run) }))
      const executable = resolved.filter(r => r.spec?.adapter !== 'unavailable')
      const finished = executable.filter(r => terminalRunStates.has(r.info.status))
      const findingsByScanner = new Map<string, number>()
      for (const item of security.items ?? []) {
        findingsByScanner.set(item.scanner, Object.values(item.counts ?? {}).reduce((a, b) => a + b, 0))
      }

      if (replaceWatchFrame) {
        append('────────────────────────────────────────────────────────────────────────────', 'dim')
      }
      const tone: LineTone = run.status === 'succeeded' ? 'ok'
        : ['failed', 'timed_out', 'blocked'].includes(run.status) ? 'err' : 'accent'
      append(`EXECUTION ${run.id.slice(0, 12)} [${run.status.toUpperCase()}]  ${run.source.repository}@${run.source.branch} (${run.source.environment})`, tone)
      if (run.github?.url) append(`GitHub: ${run.github.url}`, 'dim')
      if (run.failure) append(`Failure: ${run.failure}`, 'err')
      append(`Progress: ${progressAscii(finished.length, executable.length)}`, 'accent')

      let currentPhase = -1
      for (const { st, spec, info } of resolved) {
        const phase = spec?.phase ?? 99
        if (phase !== currentPhase) {
          currentPhase = phase
          append(`  Phase ${phase}`, 'accent')
        }
        const deps = spec?.dependencies?.length ? ` <- [${spec.dependencies.join(', ')}]` : ''
        const fCount = spec?.scanner ? (findingsByScanner.get(spec.scanner) ?? 0) : 0
        const extras = [
          fCount > 0 ? `${fCount} finding(s)` : '',
          info.failedSteps.length ? `failed step: ${info.failedSteps.join(', ')}` : '',
          st.failure ? st.failure : '',
        ].filter(Boolean).join(' · ')
        const rowTone: LineTone = info.status === 'succeeded' ? 'ok'
          : ['failed', 'timed_out', 'blocked'].includes(info.status) ? 'err'
          : ['running', 'preparing', 'queued'].includes(info.status) ? 'accent' : 'dim'
        const name = (spec?.name ?? st.key).padEnd(24)
        append(`    +-> ${name} [${info.status.toUpperCase().padEnd(9)}] ${info.steps.padEnd(11)}${deps}${extras ? ' | ' + extras : ''}`, rowTone)
      }
      if (results.tests.length || results.artifacts.length) {
        append(`  Tests: ${results.tests.length} report(s) · Artifacts: ${results.artifacts.length}`, 'dim')
      }
      return run
    }

    const trimmed = rawInput.trim()
    if (!trimmed) return

    const activeProj = projectsQuery.data?.find(p => p.id === activeProjectId) ?? projectsQuery.data?.[0]
    append(`${user.name.split(' ')[0].toLowerCase()}@${workspace.slug}:${activeProj?.name ?? '~'}$ ${trimmed}`, 'cmd')

    const parts = trimmed.match(/(?:[^\s"]+|"[^"]*")+/g)?.map(p => p.replace(/^"|"$/g, '')) ?? []
    const cmd = (parts[0] ?? '').toLowerCase()
    const args = parts.slice(1)

    if (cmd === 'clear' || cmd === 'cls') {
      setLines([])
      return
    }

    stopActiveWatch()
    const ctrl = new AbortController()
    abortRef.current = ctrl
    setBusy(true)

    try {
      if (cmd === 'help') {
        append('Available Terminal Commands:', 'accent')
        append('  health                             Check API live & ready probes')
        append('  overview                           Workspace, execution, security, remediation & deployment metrics')
        append('  projects | use <name|id>           List projects or switch active project context')
        append('  repos | detect                     List connections or run repository detection')
        append('  pipelines | yaml | launch [env]    Inspect pipeline versions, YAML, or trigger a run')
        append('  runs                               List recent executions in active project')
        append('  status <run_id|latest>             Print stage progress bar & dependency graph')
        append('  watch <run_id|latest>              Live auto-refreshing progress & stage graph (Stop to exit)')
        append('  retry|rerun|cancel <run_id>        Trigger rerun failed jobs, rerun all, or cancel execution')
        append('  compare <base_id> <target_id>      Compare stage durations & status between runs')
        append('  logs <run_id|latest> [stage] [lvl] Fetch stage logs (e.g. logs latest scan-zap error)')
        append('  ai list | ai usage                 List AI investigations or 30-day token usage')
        append('  ai analyze <run_id|latest> [q]     Run Stage-Fix AI analysis & stream report')
        append('  ai show <inv_id>                   Inspect saved AI report')
        append('  findings [critical|high|med|low]   List security findings')
        append('  finding <id>                       Inspect finding evidence & observations')
        append('  remediation list                   List remediation proposals')
        append('  remediation launch <run_id|latest> Generate or retry remediation patch & print diff')
        append('  remediation diff <proposal_id>     Inspect proposal unified diff')
        append('  remediation approve <proposal_id>  Approve and apply patch (managers only)')
        append('  releases | package <run> <ver>     List releases or package a succeeded run')
        append('  deployments                        List workspace deployments')
        append('  audit [search_query]               View audit log or search workspace')
        append('  clear                              Clear terminal buffer')
        return
      }

      if (cmd === 'health') {
        const [live, ready] = await Promise.all([
          request<{ status: string }>('/health/live'),
          request<{ status: string }>('/health/ready'),
        ])
        append(`API Live: ${live.status.toUpperCase()}  |  API Ready: ${ready.status.toUpperCase()}`, 'ok')
        return
      }

      if (cmd === 'overview') {
        const org = scope(workspace.id)
        const [ov, ex, sec, rem, dep] = await Promise.all([
          request<Overview>(`${org}/overview`),
          request<{ total: number; successful: number; failed: number; active: number }>(`${org}/execution-metrics`),
          request<{ total: number; severity: Record<string, number> }>(`${org}/security/overview`),
          request<{ states: Record<string, number>; findings_awaiting: number }>(`${org}/remediation/overview`),
          request<{ total: number; successful: number; failed: number; pending_approvals: number }>(`${org}/deployment-metrics`),
        ])
        append(`Workspace: ${ov.workspace.name} · ${ov.project_count} project(s) · ${ov.member_count} member(s)`, 'accent')
        append(`Executions: ${ex.total} total | ${ex.successful} passed | ${ex.failed} failed | ${ex.active} active`, ex.failed ? 'warn' : 'ok')
        append(`Security: ${sec.total} findings (critical=${sec.severity.critical ?? 0}, high=${sec.severity.high ?? 0}, medium=${sec.severity.medium ?? 0})`, (sec.severity.critical ?? 0) > 0 ? 'err' : 'ok')
        append(`Remediation: ${JSON.stringify(rem.states)} · awaiting_findings=${rem.findings_awaiting}`, 'plain')
        append(`Deployments: ${dep.total} total | healthy=${dep.successful} | failed=${dep.failed} | pending_approval=${dep.pending_approvals}`, 'plain')
        return
      }

      if (cmd === 'projects') {
        const list = projectsQuery.data ?? await request<Project[]>(scope(workspace.id) + '/projects')
        for (const p of list) {
          const mark = p.id === activeProj?.id ? '*' : ' '
          append(` ${mark} ${p.id.slice(0, 12)}  ${p.name.padEnd(24)}  repo=${p.has_repository ? 'linked' : 'none'}`, p.id === activeProj?.id ? 'ok' : 'plain')
        }
        return
      }

      if (cmd === 'use') {
        const target = args[0]
        if (!target) throw new Error('Usage: use <project_id_or_name>')
        const list = projectsQuery.data ?? []
        const found = list.find(p => p.id.startsWith(target) || p.name.toLowerCase() === target.toLowerCase())
        if (!found) throw new Error(`Project "${target}" not found.`)
        setActiveProjectId(found.id)
        append(`Active project switched to ${found.name} (${found.id.slice(0, 12)})`, 'ok')
        return
      }

      if (cmd === 'repos') {
        const res = await request<{ items: { id: string; provider: string; name: string; status: string }[] }>(scope(workspace.id) + '/connections')
        if (!res.items.length) append('No provider connections configured.', 'warn')
        for (const c of res.items) append(`  ${c.id.slice(0, 10)}  ${c.provider.padEnd(8)} ${c.name.padEnd(24)} [${c.status}]`, 'plain')
        return
      }

      if (cmd === 'detect') {
        const pid = requireProjectId()
        const res = await request<Record<string, unknown>>(projectPath(workspace.id, pid) + '/onboarding/detect', {
          method: 'POST', csrf: user.csrf_token, body: {},
        })
        append('Repository detection completed:', 'ok')
        append(JSON.stringify(res, null, 2).slice(0, 1800), 'dim')
        return
      }

      if (cmd === 'pipelines' || cmd === 'yaml' || cmd === 'launch') {
        const pid = requireProjectId()
        const pp = projectPath(workspace.id, pid)
        const [vers, wfs] = await Promise.all([
          request<{ items: { id: string; summary: string; graph: Record<string, unknown>; created_at: string }[] }>(`${pp}/pipeline/versions`),
          request<{ items: { id: string; workflow_path: string; status: string; branch: string }[] }>(`${pp}/pipeline/github/workflows`),
        ])
        if (cmd === 'pipelines') {
          append('Pipeline Versions:', 'accent')
          for (const v of vers.items.slice(0, 8)) append(`  ${v.id.slice(0, 10)}  ${v.summary || 'version'}`, 'plain')
          append('GitHub Workflows:', 'accent')
          for (const w of wfs.items.slice(0, 8)) append(`  ${w.id.slice(0, 10)}  ${w.workflow_path} (${w.branch}) [${w.status}]`, 'plain')
          return
        }
        if (!vers.items.length) throw new Error('No saved pipeline versions for this project.')
        if (cmd === 'yaml') {
          const exp = await request<{ yaml?: string; content?: string }>(`${pp}/pipeline/export`, {
            method: 'POST', csrf: user.csrf_token, body: { graph: vers.items[0].graph, provider: 'github', environment: 'testing' },
          })
          append(exp.yaml ?? exp.content ?? JSON.stringify(exp, null, 2), 'plain')
          return
        }
        const envName = args[0] || 'testing'
        const cfgs = await request<{ items: { environment: string; revision: number; variable_versions: unknown[] }[] }>(`${pp}/configuration-versions`)
        const cfg = cfgs.items.find(c => c.environment === envName) ?? cfgs.items[0]
        if (!cfg) throw new Error('No saved configuration version found. Complete Step 2 in Onboarding first.')
        const useGh = wfs.items.length > 0
        const started = await request<Run>(`${pp}/executions`, {
          method: 'POST',
          csrf: user.csrf_token,
          body: {
            pipeline_version_id: vers.items[0].id,
            request_id: crypto.randomUUID(),
            environment: envName,
            revision: cfg.revision,
            variable_versions: cfg.variable_versions ?? [],
            execution_provider: useGh ? 'github-actions' : 'local',
            ...(useGh ? { github_workflow_id: wfs.items[0].id } : {}),
          },
        })
        append(`Execution launched: ${started.id} (${started.status})`, 'ok')
        return
      }

      if (cmd === 'runs') {
        const pid = requireProjectId()
        const res = await request<Items<Run>>(projectPath(workspace.id, pid) + '/executions')
        if (!res.items.length) append('No executions found.', 'warn')
        for (const r of res.items.slice(0, 15)) {
          const tone: LineTone = r.status === 'succeeded' ? 'ok'
            : ['failed', 'timed_out', 'blocked'].includes(r.status) ? 'err' : 'accent'
          append(`  ${r.id.slice(0, 12)}  [${r.status.toUpperCase().padEnd(9)}]  ${r.source.environment.padEnd(11)}  ${r.trigger.padEnd(10)}  ${r.source.commit_sha.slice(0, 8)}`, tone)
        }
        return
      }

      if (cmd === 'status' || cmd === 'watch') {
        const pid = requireProjectId()
        const runs = await request<Items<Run>>(projectPath(workspace.id, pid) + '/executions')
        const target = resolvePrefix(runs.items, args[0] ?? 'latest')
        if (!target) throw new Error('Execution not found.')
        const initial = await printRunSnapshot(pid, target.id, false)
        if (cmd === 'watch' && initial && !terminalRunStates.has(initial.status)) {
          setWatching(true)
          append('Live watching every 3s... click Stop to detach.', 'dim')
          while (!ctrl.signal.aborted) {
            await new Promise(resolve => setTimeout(resolve, 3000))
            if (ctrl.signal.aborted) break
            const current = await printRunSnapshot(pid, target.id, true)
            if (current && terminalRunStates.has(current.status)) {
              append(`Execution reached terminal state: ${current.status.toUpperCase()}`, current.status === 'succeeded' ? 'ok' : 'err')
              break
            }
          }
          setWatching(false)
        }
        return
      }

      if (cmd === 'retry' || cmd === 'rerun' || cmd === 'cancel') {
        const pid = requireProjectId()
        const pp = projectPath(workspace.id, pid)
        const runs = await request<Items<Run>>(`${pp}/executions`)
        const target = resolvePrefix(runs.items, args[0] ?? 'latest')
        if (!target) throw new Error('Execution not found.')
        const res = await request<Run>(`${pp}/executions/${target.id}/${cmd}`, {
          method: 'POST', csrf: user.csrf_token, body: { request_id: crypto.randomUUID() },
        })
        append(`${cmd.toUpperCase()} -> run ${res.id.slice(0, 12)} [${res.status}]`, 'ok')
        return
      }

      if (cmd === 'compare') {
        const pid = requireProjectId()
        const pp = projectPath(workspace.id, pid)
        const runs = await request<Items<Run>>(`${pp}/executions`)
        const b = resolvePrefix(runs.items, args[0] ?? '')
        const t = resolvePrefix(runs.items, args[1] ?? '')
        if (!b || !t) throw new Error('Usage: compare <base_run_id> <target_run_id>')
        const cmp = await request<ExecutionCompare>(`${pp}/executions/compare?base_id=${b.id}&target_id=${t.id}`)
        append(`Comparing ${b.id.slice(0, 10)} -> ${t.id.slice(0, 10)}`, 'accent')
        for (const s of cmp.stages) {
          const delta = s.delta_seconds != null ? `${s.delta_seconds >= 0 ? '+' : ''}${s.delta_seconds.toFixed(1)}s` : '-'
          append(`  ${s.key.padEnd(22)} ${(s.base_status ?? '-').padEnd(10)} -> ${(s.target_status ?? '-').padEnd(10)} (${delta})`, 'plain')
        }
        return
      }

      if (cmd === 'logs') {
        const pid = requireProjectId()
        const pp = projectPath(workspace.id, pid)
        const runs = await request<Items<Run>>(`${pp}/executions`)
        const target = resolvePrefix(runs.items, args[0] ?? 'latest')
        if (!target) throw new Error('Execution not found.')
        const stageArg = args[1] && args[1] !== 'all' ? args[1] : ''
        const lvlArg = args[2] === 'error' || args[2] === 'info' ? args[2] : ''
        let stageId = ''
        if (stageArg) {
          const detail = await request<Run>(`${pp}/executions/${target.id}`)
          const matched = detail.stages?.find(s => s.id.startsWith(stageArg) || s.key === stageArg)
          stageId = matched?.id ?? ''
        }
        const qs = new URLSearchParams({ after: '0' })
        if (stageId) qs.set('stage', stageId)
        if (lvlArg) qs.set('level', lvlArg)
        const res = await request<{ items: LogItem[] }>(`${pp}/executions/${target.id}/logs?${qs.toString()}`)
        if (!res.items.length) append('No log lines match these filters.', 'warn')
        for (const line of res.items.slice(-80)) {
          append(`${line.level === 'error' ? '[ERR]' : '     '} ${line.text}`, line.level === 'error' ? 'err' : 'plain')
        }
        return
      }

      if (cmd === 'ai') {
        const sub = (args[0] ?? 'list').toLowerCase()
        if (sub === 'usage') {
          const res = await request<{ items: { provider: string; model: string; agent: string; outcome: string; requests: number; input_tokens: number; output_tokens: number }[] }>(
            scope(workspace.id) + '/ai/usage',
          )
          for (const u of res.items) {
            append(`  ${u.provider}/${u.model}  agent=${u.agent}  ${u.outcome}  reqs=${u.requests}  tokens=${(u.input_tokens ?? 0) + (u.output_tokens ?? 0)}`, 'plain')
          }
          return
        }
        const pid = requireProjectId()
        const ap = aiPath(workspace.id, pid)
        if (sub === 'list') {
          const res = await request<Items<Investigation>>(`${ap}/investigations`)
          for (const inv of res.items.slice(0, 15)) {
            append(`  ${inv.id.slice(0, 12)}  [${inv.state.toUpperCase().padEnd(10)}]  ${inv.error ? inv.error + ' | ' : ''}${inv.question ?? inv.trigger}`, inv.state === 'failed' || inv.state === 'blocked' ? 'err' : inv.state === 'completed' ? 'ok' : 'accent')
          }
          return
        }
        if (sub === 'show') {
          const res = await request<Items<Investigation>>(`${ap}/investigations`)
          const inv = resolvePrefix(res.items, args[1] ?? 'latest')
          if (!inv) throw new Error('Investigation not found.')
          const detail = await request<Investigation>(`${ap}/investigations/${inv.id}`)
          append(`AI Investigation ${detail.id.slice(0, 12)} [${detail.state.toUpperCase()}]`, detail.state === 'completed' ? 'ok' : 'err')
          if (detail.error) append(`Error: ${aiLabel(detail.error)} (${detail.error})`, 'err')
          for (const sec of detail.result?.sections ?? []) {
            append(`  [${aiLabel(sec.agent)}] ${sec.problem}`, 'accent')
            for (const h of sec.hypotheses) append(`    Why: ${h.description}`, 'plain')
            for (const r of sec.recommendations) append(`    Fix: ${r.action}${r.affected_files.length ? ` (${r.affected_files.join(', ')})` : ''}`, 'ok')
          }
          return
        }
        if (sub === 'analyze') {
          const runs = await request<Items<Run>>(projectPath(workspace.id, pid) + '/executions')
          const runTarget = resolvePrefix(runs.items, args[1] ?? 'latest')
          if (!runTarget) throw new Error('Execution not found.')
          await ensureSharing(pid)
          const q = args.slice(2).join(' ') || 'Analyze failed stages from logs/evidence and explain exact steps to fix.'
          let inv = await request<Investigation>(`${ap}/investigations`, {
            method: 'POST', csrf: user.csrf_token,
            body: { request_id: crypto.randomUUID(), run_id: runTarget.id, intent: 'manual', question: q },
          })
          append(`Started AI investigation ${inv.id.slice(0, 12)}...`, 'accent')
          setWatching(true)
          while (!aiFinalStates.includes(inv.state) && !ctrl.signal.aborted) {
            await new Promise(resolve => setTimeout(resolve, 2000))
            if (ctrl.signal.aborted) break
            inv = await request<Investigation>(`${ap}/investigations/${inv.id}`)
          }
          setWatching(false)
          append(`Investigation finished [${inv.state.toUpperCase()}]`, inv.state === 'completed' ? 'ok' : 'err')
          if (inv.error) append(`Error: ${aiLabel(inv.error)} (${inv.error})`, 'err')
          for (const sec of inv.result?.sections ?? []) {
            append(`  [${aiLabel(sec.agent)}] ${sec.problem}`, 'accent')
            for (const h of sec.hypotheses) append(`    Why: ${h.description}`, 'plain')
            for (const r of sec.recommendations) append(`    Fix: ${r.action}${r.affected_files.length ? ` (${r.affected_files.join(', ')})` : ''}`, 'ok')
          }
          return
        }
        throw new Error('Usage: ai [list|analyze <run>|show <id>|usage]')
      }

      if (cmd === 'findings') {
        const sev = args[0] ? `&severity=${encodeURIComponent(args[0])}` : ''
        const pid = activeProj ? `&project_id=${activeProj.id}` : ''
        const res = await request<{ items: { id: string; severity: string; category: string; evidence: Record<string, string>; disposition?: string }[] }>(
          `${scope(workspace.id)}/security/findings?sort=severity${pid}${sev}`,
        )
        if (!res.items.length) append('No security findings match filters.', 'ok')
        for (const f of res.items.slice(0, 20)) {
          append(`  ${f.id.slice(0, 10)}  [${f.severity.toUpperCase().padEnd(8)}]  ${f.category.padEnd(14)}  ${f.evidence.rule || f.evidence.package || '-'}`, f.severity === 'critical' || f.severity === 'high' ? 'err' : 'plain')
        }
        return
      }

      if (cmd === 'finding') {
        if (!args[0]) throw new Error('Usage: finding <finding_id>')
        const res = await request<{ items: { id: string }[] }>(`${scope(workspace.id)}/security/findings`)
        const f = resolvePrefix(res.items, args[0])
        if (!f) throw new Error('Finding not found.')
        const detail = await request<Record<string, unknown>>(`${scope(workspace.id)}/security/findings/${f.id}`)
        append(JSON.stringify(detail, null, 2).slice(0, 2200), 'plain')
        return
      }

      if (cmd === 'remediation') {
        const sub = (args[0] ?? 'list').toLowerCase()
        const org = scope(workspace.id)
        if (sub === 'list') {
          const res = await request<RemediationList<Proposal>>(`${org}/remediation/proposals${activeProj ? `?project_id=${activeProj.id}` : ''}`)
          if (!res.items.length) append('No remediation proposals.', 'dim')
          for (const p of res.items.slice(0, 15)) {
            append(`  ${p.id.slice(0, 12)}  ${p.category.padEnd(12)}  [${p.state.toUpperCase().padEnd(14)}]  gen=${p.generation}  ${p.reason ?? ''}`, p.state === 'blocked' ? 'err' : p.state === 'verified' ? 'ok' : 'accent')
          }
          return
        }
        const pid = requireProjectId()
        const rp = remediationProjectPath(workspace.id, pid)
        if (sub === 'launch') {
          await ensureSharing(pid)
          const runs = await request<Items<Run>>(projectPath(workspace.id, pid) + '/executions')
          const runTarget = resolvePrefix(runs.items, args[1] ?? 'latest')
          if (!runTarget) throw new Error('Execution not found.')
          const invs = await request<Items<Investigation>>(aiPath(workspace.id, pid) + `/investigations?run_id=${runTarget.id}`)
          let comp = invs.items.find(i => i.state === 'completed')
          if (!comp) {
            append('Starting completed investigation first...', 'accent')
            let inv = await request<Investigation>(aiPath(workspace.id, pid) + '/investigations', {
              method: 'POST', csrf: user.csrf_token,
              body: { request_id: crypto.randomUUID(), run_id: runTarget.id, intent: 'manual', question: 'Analyze failed stage and propose fix.' },
            })
            while (!aiFinalStates.includes(inv.state) && !ctrl.signal.aborted) {
              await new Promise(resolve => setTimeout(resolve, 2000))
              inv = await request<Investigation>(aiPath(workspace.id, pid) + `/investigations/${inv.id}`)
            }
            if (inv.state !== 'completed') throw new Error(inv.error || 'Investigation did not complete.')
            comp = inv
          }
          let prop = await request<Proposal>(`${rp}/proposals`, {
            method: 'POST', csrf: user.csrf_token, body: { investigation_id: comp.id },
          })
          setWatching(true)
          while (prop.state === 'generating' && !ctrl.signal.aborted) {
            await new Promise(resolve => setTimeout(resolve, 1500))
            prop = await request<Proposal>(`${rp}/proposals/${prop.id}`)
          }
          setWatching(false)
          const detail = await request<{ state: string; reason?: string; patch?: { diff: string; plan?: { hypothesis?: string } } }>(`${rp}/proposals/${prop.id}`)
          append(`Proposal ${prop.id.slice(0, 12)} -> [${detail.state.toUpperCase()}] ${detail.reason ?? ''}`, detail.state === 'blocked' ? 'err' : 'ok')
          if (detail.patch?.plan?.hypothesis) append(`Hypothesis: ${detail.patch.plan.hypothesis}`, 'accent')
          if (detail.patch?.diff) {
            for (const dLine of detail.patch.diff.split('\n')) {
              const dt: LineTone = dLine.startsWith('@@') ? 'diff-hunk' : dLine.startsWith('+') && !dLine.startsWith('+++') ? 'diff-add' : dLine.startsWith('-') && !dLine.startsWith('---') ? 'diff-del' : 'dim'
              append('  ' + dLine, dt)
            }
          }
          return
        }
        const props = await request<RemediationList<Proposal>>(`${org}/remediation/proposals?project_id=${pid}`)
        const target = resolvePrefix(props.items, args[1] ?? 'latest')
        if (!target) throw new Error('Proposal not found.')
        const detail = await request<{ id: string; state: string; reason?: string; approval?: { id: string; state: string }; patch?: { diff: string; plan?: { hypothesis?: string } } }>(`${rp}/proposals/${target.id}`)
        if (sub === 'diff') {
          append(`Proposal ${detail.id.slice(0, 12)} [${detail.state.toUpperCase()}] ${detail.reason ?? ''}`, detail.state === 'blocked' ? 'err' : 'accent')
          if (detail.patch?.plan?.hypothesis) append(`Hypothesis: ${detail.patch.plan.hypothesis}`, 'plain')
          if (detail.patch?.diff) {
            for (const dLine of detail.patch.diff.split('\n')) {
              const dt: LineTone = dLine.startsWith('@@') ? 'diff-hunk' : dLine.startsWith('+') && !dLine.startsWith('+++') ? 'diff-add' : dLine.startsWith('-') && !dLine.startsWith('---') ? 'diff-del' : 'dim'
              append('  ' + dLine, dt)
            }
          }
          return
        }
        if (sub === 'approve') {
          if (!detail.approval) throw new Error('This proposal has no approval record yet.')
          const dec = await request<{ state: string }>(`${rp}/approvals/${detail.approval.id}/decisions`, {
            method: 'POST', csrf: user.csrf_token, body: { action: 'approve', comment: args.slice(2).join(' ') || 'Approved in Web Terminal' },
          })
          if (dec.state === 'approved') {
            const app = await request<{ state: string }>(`${rp}/approvals/${detail.approval.id}/apply`, {
              method: 'POST', csrf: user.csrf_token,
            })
            append(`Patch applied -> state: ${app.state}`, 'ok')
          } else {
            append(`Approval state: ${dec.state}`, 'ok')
          }
          return
        }
        throw new Error('Usage: remediation [list|launch <run>|diff <id>|approve <id>]')
      }

      if (cmd === 'releases') {
        const res = await request<{ items: { id: string; application_version: string; state: string; run_id: string }[] }>(scope(workspace.id) + '/releases')
        if (!res.items.length) append('No releases yet.', 'dim')
        for (const r of res.items.slice(0, 15)) append(`  ${r.id.slice(0, 12)}  v${r.application_version}  [${r.state.toUpperCase()}]  run=${r.run_id.slice(0, 10)}`, 'plain')
        return
      }

      if (cmd === 'package') {
        const pid = requireProjectId()
        const runs = await request<Items<Run>>(projectPath(workspace.id, pid) + '/executions')
        const target = resolvePrefix(runs.items, args[0] ?? 'latest')
        if (!target) throw new Error('Execution not found.')
        const ver = args[1] || '1.0.0'
        const rel = await request<{ id: string; state: string; application_version: string }>(`${projectPath(workspace.id, pid)}/releases`, {
          method: 'POST', csrf: user.csrf_token, body: { run_id: target.id, application_version: ver },
        })
        append(`Packaged release ${rel.id.slice(0, 12)} v${rel.application_version} [${rel.state}]`, 'ok')
        return
      }

      if (cmd === 'deployments') {
        const res = await request<{ items: { id: string; project_name: string; target_name: string; release_version: string; state: string }[] }>(scope(workspace.id) + '/deployments')
        if (!res.items.length) append('No deployments yet.', 'dim')
        for (const d of res.items.slice(0, 15)) append(`  ${d.id.slice(0, 12)}  ${d.project_name} -> ${d.target_name} (v${d.release_version}) [${d.state}]`, 'plain')
        return
      }

      if (cmd === 'audit') {
        const org = scope(workspace.id)
        if (args[0]) {
          const hits = await request<SearchResult[]>(`${org}/search?q=${encodeURIComponent(args.join(' '))}`)
          for (const h of hits) append(`  [${h.type}] ${h.name} (${h.id.slice(0, 12)})`, 'plain')
        } else {
          const logs = await request<{ actor_name: string; action: string; subject: string; created_at: string }[]>(`${org}/audit-logs`)
          for (const l of logs.slice(0, 20)) append(`  ${l.actor_name.padEnd(18)}  ${l.action.padEnd(28)}  ${l.subject}`, 'plain')
        }
        return
      }

      append(`Unknown command "${cmd}". Type "help" for available commands.`, 'warn')
    } catch (err) {
      if (err instanceof ApiError) {
        append(`API Error [${err.status} ${err.code}]: ${err.message}`, 'err')
      } else if (err instanceof Error) {
        append(`Error: ${err.message}`, 'err')
      } else {
        append('Unexpected error running command.', 'err')
      }
    } finally {
      setWatching(false)
      setBusy(false)
      inputRef.current?.focus()
    }
  }, [activeProjectId, append, projectsQuery.data, user.csrf_token, user.name, workspace.id, workspace.role, workspace.slug])

  useEffect(() => {
    const initialCmd = searchParams.get('cmd')
    if (initialCmd && !ranInitial.current && projectsQuery.isSuccess) {
      ranInitial.current = true
      void runCommand(initialCmd)
    }
  }, [searchParams, projectsQuery.isSuccess, runCommand])

  function submitForm(event: FormEvent) {
    event.preventDefault()
    const val = input.trim()
    if (!val) return
    setHistory(prev => [val, ...prev.slice(0, 49)])
    setHistoryIdx(-1)
    setInput('')
    void runCommand(val)
  }

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowUp') {
      event.preventDefault()
      const next = Math.min(history.length - 1, historyIdx + 1)
      if (history[next] !== undefined) {
        setHistoryIdx(next)
        setInput(history[next])
      }
    } else if (event.key === 'ArrowDown') {
      event.preventDefault()
      const next = historyIdx - 1
      if (next < 0) {
        setHistoryIdx(-1)
        setInput('')
      } else {
        setHistoryIdx(next)
        setInput(history[next] ?? '')
      }
    } else if (event.key === 'Tab') {
      event.preventDefault()
      const match = COMMANDS.find(c => c.startsWith(input.toLowerCase()))
      if (match) setInput(match + (match.includes(' ') ? ' ' : ''))
    } else if (event.ctrlKey && event.key.toLowerCase() === 'l') {
      event.preventDefault()
      setLines([])
    } else if (event.ctrlKey && event.key.toLowerCase() === 'c' && (watching || busy)) {
      event.preventDefault()
      stopActiveWatch()
      append('^C', 'warn')
    }
  }

  const projects = projectsQuery.data ?? []
  const currentProj = projects.find(p => p.id === activeProjectId) ?? projects[0]

  return (
    <>
      <PageHeading
        title="Terminal Control Plane"
        description="Execute commands, watch live pipeline progress graphs, tail stage logs, run AI diagnostics, and approve remediations inside the browser."
        actions={
          <div className="pipeline-filters">
            {projects.length > 0 && (
              <select
                aria-label="Active terminal project"
                value={currentProj?.id ?? ''}
                onChange={e => setActiveProjectId(e.target.value)}
              >
                {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
            {watching && (
              <Button size="small" variant="outline" onClick={() => { stopActiveWatch(); append('Stopped watching.', 'warn') }}>
                <Square size={13} /> Stop watch
              </Button>
            )}
            <Button size="small" variant="outline" onClick={() => setLines([])}>
              <Trash2 size={13} /> Clear
            </Button>
          </div>
        }
      />

      <section className="panel web-terminal-shell">
        <div className="web-terminal-chips" role="toolbar" aria-label="Quick terminal commands">
          <span className="web-terminal-title"><TerminalIcon size={14} /> Quick commands</span>
          {QUICK_CHIPS.map(chip => (
            <button
              key={chip.label}
              type="button"
              className="web-terminal-chip"
              disabled={busy}
              onClick={() => void runCommand(chip.cmd)}
            >
              <Play size={11} /> {chip.label}
            </button>
          ))}
        </div>

        <div
          ref={viewportRef}
          className="web-terminal-screen"
          onClick={() => inputRef.current?.focus()}
        >
          {lines.map(line => (
            <div key={line.id} className={`web-terminal-line tone-${line.tone}`}>
              {line.text || '\u00A0'}
            </div>
          ))}
        </div>

        <form className="web-terminal-prompt" onSubmit={submitForm}>
          <span className="web-terminal-prompt-label">
            {user.name.split(' ')[0].toLowerCase()}@{workspace.slug}:{currentProj?.name ?? '~'}$
          </span>
          <input
            ref={inputRef}
            className="web-terminal-input"
            aria-label="Terminal command input"
            placeholder="Type a command (e.g. runs, watch latest, logs latest all error, ai analyze latest, remediation launch latest)..."
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={onKeyDown}
            autoFocus
            spellCheck={false}
            autoComplete="off"
          />
          <Button type="submit" size="small" disabled={busy}>
            <RotateCcw size={13} /> {busy ? 'Running…' : 'Run'}
          </Button>
        </form>
      </section>
    </>
  )
}

