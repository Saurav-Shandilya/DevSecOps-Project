import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle, ArrowLeft, ArrowRight, Check, CircleAlert, Copy, Download, GitBranch,
  GitPullRequest, Plus, Redo2, RefreshCw, Rocket, Sparkles, Undo2, Workflow,
} from 'lucide-react'
import { lazy, Suspense, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, builder, dateLabel, manager, request, scope, workspaceUrl } from '@/api'
import { Empty, Failure, PageHeading, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/dialog'
import { useWorkspace } from '@/pages'
import { environmentNames, projectPath, type Build, type Connection, type Draft, type Environment, type Items, type Service, type Variables } from '@/repositories/types'
import { PipelineFlow, StatusPill } from './flow'
import { GitHubWorkflowReview, useGitHubWorkflows, type WorkflowReview } from './github'
import type {
  Graph, Policy, Provider, RecommendationResponse, Run, Stage,
  StageCatalogItem, ValidationReport, Version,
} from './types'
import './styles.css'

const YamlEditor = lazy(() => import('./editor').then(module => ({ default: module.YamlEditor })))
const VersionDiff = lazy(() => import('./editor').then(module => ({ default: module.VersionDiff })))
const human = { memory_mb: 'Memory (MiB)', storage_mb: 'Workspace (MiB)', cpus: 'CPU cores', processes: 'Process limit' }

function StageSettings({ stage, graph, editable, errors, projectUrl, update, onDuplicate }: {
  stage: Stage; graph: Graph; editable: boolean; errors: { field: string; message: string }[]; projectUrl: string
  update: (value: Graph) => void; onDuplicate: (stage: Stage) => void
}) {
  function patch(values: Partial<Stage>) {
    update({ stages: graph.stages.map(item => item.id === stage.id ? { ...item, ...values } : item) })
  }
  const commandsEditable = editable && stage.optional && stage.adapter !== 'scan' && stage.adapter !== 'checkout'
  return <section className="panel pipeline-node-detail" aria-label="Stage configuration">
    <div className="pipeline-details-title">
      <div><h3>{stage.name}</h3><p className="muted">{stage.service} · {stage.optional ? 'Optional' : 'Mandatory'} · Phase {stage.phase}</p></div>
      {editable && stage.adapter !== 'checkout' && stage.adapter !== 'unavailable' && (
        <Button type="button" size="small" variant="outline" onClick={() => onDuplicate(stage)} title="Duplicate stage">
          <Copy size={13} /> Duplicate
        </Button>
      )}
    </div>
    {errors.length > 0 && (
      <div className="error-block" role="alert" style={{ marginBottom: 10 }}>
        <CircleAlert size={15} />
        <div>{errors.map((err, i) => <div key={i}>{err.message}</div>)}</div>
      </div>
    )}
    {stage.selection_reason && <p className="muted" style={{ marginBottom: 8 }}>{stage.selection_reason}</p>}
    {stage.reason && stage.adapter === 'unavailable' ? <p className="pipeline-pending">{stage.reason}</p> : (
      <form onSubmit={event => event.preventDefault()}>
        {stage.runtime_image && <small>Runtime image <code>{stage.runtime_image}</code></small>}
        {stage.scanner && <small>Scanner <code>{stage.scanner}</code> (pinned version &amp; ruleset)</small>}
        <fieldset disabled={!editable || stage.adapter === 'unavailable'} className="pipeline-stack">
          <label>Stage name<input value={stage.name} onChange={event => patch({ name: event.target.value })} maxLength={90} /></label>
          {stage.adapter !== 'checkout' && stage.adapter !== 'scan' && (
            <label>Commands {commandsEditable ? '' : <small className="muted">(locked to approved project build settings)</small>}
              {commandsEditable ? (
                <textarea rows={3} className="monospace-input" value={stage.commands.join('\n')}
                  onChange={event => patch({ commands: event.target.value.split('\n').map(s => s.trim()).filter(Boolean) })} />
              ) : (
                <pre className="monospace-input">{stage.commands.join('\n') || 'Managed by platform'}</pre>
              )}
              {!commandsEditable && editable && (
                <small><Link className="section-link" to={projectUrl}>Edit commands in Project settings</Link></small>
              )}
            </label>
          )}
          <div className="form-grid">
            <label>Timeout (seconds)<input type="number" min={5} max={3600} value={stage.timeout_seconds}
              onChange={event => patch({ timeout_seconds: Number(event.target.value) })} /></label>
            <label>Retries<input type="number" min={0} max={3} value={stage.retries}
              onChange={event => patch({ retries: Number(event.target.value) })} /></label>
          </div>
          <label>Execution condition<select value={stage.condition} onChange={event => patch({ condition: event.target.value as Stage['condition'] })}>
            <option value="on_success">Dependencies succeeded</option><option value="always">Dependencies completed</option>
          </select></label>
          <label>Dependencies<select multiple value={stage.dependencies} onChange={event => patch({
            dependencies: Array.from(event.target.selectedOptions, option => option.value),
          })}>{graph.stages.filter(item => item.id !== stage.id).map(item => <option key={item.id} value={item.id}>
            {item.name} · {item.service}</option>)}</select></label>
          <details><summary className="muted" style={{ cursor: 'pointer', fontSize: 12 }}>Advanced stage options</summary>
            <div className="pipeline-stack" style={{ marginTop: 8 }}>
              <label>Description<input placeholder="Stage purpose or notes" value={stage.description ?? ''}
                onChange={event => patch({ description: event.target.value })} maxLength={240} /></label>
              <div className="form-grid">
                <label>Stage group<input placeholder="e.g. Core CI, Security" value={stage.stage_group ?? ''}
                  onChange={event => patch({ stage_group: event.target.value })} maxLength={60} /></label>
                <label>Working directory<input value={stage.root} disabled={!commandsEditable}
                  onChange={event => patch({ root: event.target.value })} maxLength={250} /></label>
              </div>
              <div className="form-grid">
                <label>Runner override<select value={stage.runner?.kind ?? ''} onChange={event => {
                  const kind = event.target.value as '' | 'github-hosted' | 'self-hosted'
                  patch({ runner: kind ? { kind, group: kind === 'self-hosted' ? (stage.runner?.group ?? 'default') : null } : null })
                }}>
                  <option value="">Workflow default</option>
                  <option value="github-hosted">GitHub-hosted Linux</option>
                  <option value="self-hosted">Self-hosted Linux</option>
                </select></label>
                {stage.runner?.kind === 'self-hosted' && (
                  <label>Runner group<input value={stage.runner.group ?? ''} maxLength={80}
                    onChange={event => patch({ runner: { kind: 'self-hosted', group: event.target.value } })} /></label>
                )}
              </div>
              {(stage.adapter === 'build' || stage.adapter === 'test') && <>
                <label>Environment variable references
                  <input placeholder="PORT, NODE_ENV" defaultValue={stage.variables.join(', ')}
                    key={stage.id + ':v:' + stage.variables.join(':')} onBlur={event => patch({
                      variables: event.target.value.split(/[\s,]+/).filter(Boolean),
                    })} /><small>References only — stored plaintext secrets are never exposed.</small></label>
                <label>Secret references (GitHub Secrets)
                  <input placeholder="API_TOKEN, REGISTRY_PASSWORD" defaultValue={(stage.secret_variables ?? []).join(', ')}
                    key={stage.id + ':s:' + (stage.secret_variables ?? []).join(':')} onBlur={event => patch({
                      secret_variables: event.target.value.split(/[\s,]+/).filter(Boolean),
                    })} /></label>
              </>}
              {stage.adapter === 'build' && (
                <label>Artifact output directory<input placeholder="dist" value={stage.output} disabled={!commandsEditable}
                  onChange={event => patch({ output: event.target.value })} maxLength={250} /></label>
              )}
              <div className="form-grid">
                <label className="checkbox-field"><input type="checkbox" checked={stage.approval}
                  onChange={event => patch({ approval: event.target.checked })} /> Require approval</label>
                {stage.optional && (
                  <label className="checkbox-field"><input type="checkbox" checked={Boolean(stage.continue_on_error)}
                    onChange={event => patch({ continue_on_error: event.target.checked })} /> Continue on error</label>
                )}
              </div>
              <div className="form-grid">{(Object.keys(human) as (keyof typeof human)[]).map(key =>
                <label key={key}>{human[key]}<input type="number" min={1} step={key === 'cpus' ? .25 : 1}
                  value={stage.resources[key]} onChange={event => patch({
                    resources: { ...stage.resources, [key]: Number(event.target.value) },
                  })} /></label>)}</div>
            </div>
          </details>
          {stage.optional && <Button type="button" variant="outline" onClick={() => update({
            stages: graph.stages.filter(item => item.id !== stage.id).map(item => ({
              ...item, dependencies: item.dependencies.filter(key => key !== stage.id),
            })),
          })}>Remove optional stage</Button>}
        </fieldset>
      </form>
    )}
  </section>
}

function ServiceEditor({ service, approved, change }: { service: Service; approved?: Build; change: (value?: Build) => void }) {
  const initial = { project_name: service.name, framework: service.framework, root: service.root,
    runtime_version: service.runtime, ...service.commands, output_directory: service.output_directory,
    port: service.port, dockerfile: service.dockerfile, timeout_seconds: 600 }
  return <div className="pipeline-node-detail">
    <label className="checkbox-field"><input type="checkbox" checked={Boolean(approved)}
      onChange={event => change(event.target.checked ? initial : undefined)} /><strong>{service.name}</strong>
      <code>{service.root}</code><span className="muted">{service.framework}</span></label>
    {approved && <div className="form-grid">
      <label>Runtime version<input value={approved.runtime_version} maxLength={250}
        onChange={event => change({ ...approved, runtime_version: event.target.value })} /></label>
      {(['install', 'build', 'test', 'output_directory'] as const).map(field =>
        <label key={field}>{field.replace('_', ' ')}<input value={approved[field]}
          onChange={event => change({ ...approved, [field]: event.target.value })} /></label>)}
    </div>}
  </div>
}

async function refreshDraftAndSaveVersion(
  base: string,
  workspaceId: string,
  csrf: string,
  client: ReturnType<typeof useQueryClient>,
  current: Draft,
  graph: Graph,
  services: Build[],
  connectionOverride?: string,
) {
  if (!current.repository || !current.build) {
    throw new ApiError(409, 'onboarding_incomplete', 'Complete repository and build settings first.')
  }
  const d1 = await request<Draft>(base + '/onboarding/repository', {
    method: 'PUT',
    csrf,
    body: {
      provider: current.repository.provider,
      connection_id: connectionOverride ?? current.repository.connection_id,
      full_name: current.repository.full_name,
      branch: current.repository.branch,
      root: current.repository.root,
      revision: current.revision,
    },
  })
  const d2 = await request<Draft>(base + '/onboarding/detect', {
    method: 'POST',
    csrf,
    body: { revision: d1.revision },
  })
  const d3 = await request<Draft>(base + '/onboarding/build', {
    method: 'PUT',
    csrf,
    body: { configuration: current.build, revision: d2.revision },
  })
  const newVersion = await request<Version>(base + '/pipeline/versions', {
    method: 'POST',
    csrf,
    body: { revision: d3.revision, graph, services },
  })
  client.setQueryData(['onboarding', workspaceId, current.project_id], d3)
  void client.invalidateQueries({ queryKey: ['pipeline-versions', base] })
  return { activeDraft: d3, activeVersion: newVersion }
}

function GraphWorkspace({ draft, initialServices, start, preview, refresh, showExecutions = false, onboarding = false }: {
  draft: Draft; initialServices: Build[]; start: Graph; preview: { services: Service[]; primary_root: string }
  refresh: (value: Build[]) => void; showExecutions?: boolean; onboarding?: boolean
}) {
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const onboardingConfigureUrl = workspaceUrl(workspace.id, `/projects/${draft.project_id}/onboarding?step=2`)
  const editable = builder(workspace.role) && !draft.archived_at

  const [history, setHistory] = useState<Graph[]>([start])
  const [cursor, setCursor] = useState(0)
  const graph = history[cursor] ?? start

  const [services, setServices] = useState(initialServices)
  const [selected, setSelected] = useState(graph.stages[0]?.id)
  const [centerTab, setCenterTab] = useState<'visual' | 'yaml' | 'versions' | 'executions'>('visual')
  const [catalogSearch, setCatalogSearch] = useState('')
  const [provider, setProvider] = useState<Provider>('github')
  const [yaml, setYaml] = useState<{ path: string; text: string; unsupported?: string[] }>()
  const [copy, updateCopy] = useState('')
  const [message, setMessage] = useState('')
  const [compare, setCompare] = useState<Version>()
  const [seq, setSeq] = useState(1)
  const [validation, setValidation] = useState<ValidationReport>()
  const [aiRec, setAiRec] = useState<RecommendationResponse>()
  const [pendingPr, setPendingPr] = useState<{ id: string; url?: string; branch: string } | null>(null)
  const [launchChoiceOpen, setLaunchChoiceOpen] = useState(false)
  const [executionMode, setExecutionMode] = useState<'github-actions' | 'local'>('github-actions')
  const githubConnected = draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected'
  const connections = useQuery({
    queryKey: ['connections', workspace.id],
    enabled: draft.repository?.provider === 'github',
    queryFn: () => request<Items<Connection>>(scope(workspace.id) + '/connections'),
  })
  const workspaceGithub = connections.data?.items.find(item => item.provider === 'github' && item.status === 'connected')
  const githubAvailable = githubConnected || Boolean(draft.repository?.provider === 'github' && workspaceGithub)
  const useGitHubActions = githubAvailable && executionMode === 'github-actions' && manager(workspace.role)

  function commitGraph(next: Graph) {
    const trimmed = history.slice(0, cursor + 1)
    setHistory([...trimmed, next])
    setCursor(trimmed.length)
    setMessage('')
    setValidation(undefined)
    setYaml(undefined)
    setPendingPr(null)
  }

  const catalog = useQuery({
    queryKey: ['pipeline-catalog', base],
    queryFn: () => request<{ items: StageCatalogItem[] }>(base + '/pipeline/catalog'),
  })
  const versions = useQuery({
    queryKey: ['pipeline-versions', base],
    queryFn: () => request<Items<Version>>(base + '/pipeline/versions'),
  })
  const projectRuns = useQuery({
    queryKey: ['project-executions', base], enabled: showExecutions || centerTab === 'executions',
    queryFn: () => request<Items<Run>>(base + '/executions'),
  })

  const validateMut = useMutation({
    mutationFn: (g: Graph) => request<ValidationReport>(base + '/pipeline/validate', {
      method: 'POST', csrf: user.csrf_token, body: { graph: g, services },
    }),
    onSuccess: data => setValidation(data),
  })
  const recommendMut = useMutation({
    mutationFn: (useAi: boolean) => request<RecommendationResponse>(base + '/pipeline/recommend', {
      method: 'POST', csrf: user.csrf_token, body: { services, use_ai: useAi },
    }),
    onSuccess: data => setAiRec(data),
  })
  const save = useMutation({
    mutationFn: () => request<Version>(base + '/pipeline/versions', { method: 'POST', csrf: user.csrf_token,
      body: { revision: draft.revision, graph, services } }),
    onSuccess: value => {
      setMessage(`Pipeline version ${value.number} saved.`)
      void client.invalidateQueries({ queryKey: ['pipeline-versions', base] })
      void validateMut.mutateAsync(graph)
    },
  })
  const launchDirect = useMutation({
    mutationFn: async (mode: 'direct' | 'pr' = 'direct'): Promise<Run | null> => {
      const state = await request<Variables>(base + '/environments/testing/variables')
      if (state.missing_required.length) {
        throw new ApiError(422, 'variables_required', `Configure required Testing variables first: ${state.missing_required.join(', ')}`)
      }
      const allowSkip = !state.items.some(item => !item.deleted && (item.configured || item.required))

      async function startRun(activeDraft: Draft, versionId: string, providerMode: 'local' | 'github-actions', wfId?: string) {
        return request<Run>(base + '/executions', {
          method: 'POST',
          csrf: user.csrf_token,
          body: {
            pipeline_version_id: versionId,
            request_id: crypto.randomUUID(),
            revision: activeDraft.revision,
            environment: 'testing',
            environment_revision: state.revision,
            skip_variables: allowSkip,
            execution_provider: providerMode,
            ...(providerMode === 'github-actions' && wfId ? { github_workflow_id: wfId } : {}),
          },
        })
      }

      async function refreshDraftAndVersion(current: Draft, connectionOverride?: string) {
        return refreshDraftAndSaveVersion(base, workspace.id, user.csrf_token, client, current, graph, services, connectionOverride)
      }

      if (useGitHubActions) {
        let activeDraft = draft
        let activeVersion = latestVersion && !isDirty ? latestVersion : undefined
        if (!githubConnected && workspaceGithub) {
          const bound = await refreshDraftAndVersion(draft, workspaceGithub.id)
          activeDraft = bound.activeDraft
          activeVersion = bound.activeVersion
        }
        if (pendingPr) {
          const checked = await request<WorkflowReview & { remote_commit?: string; remote_blob?: string }>(
            `${base}/pipeline/github/workflows/${pendingPr.id}/check`,
            { method: 'POST', csrf: user.csrf_token },
          )
          if (checked.sync.status !== 'installed') {
            throw new ApiError(
              409,
              'github_workflow_pr_open',
              'Merge the workflow Pull Request on GitHub first, then click Launch again.',
            )
          }
          if (checked.remote_commit && checked.remote_commit !== activeDraft.repository?.commit_sha) {
            const refreshed = await refreshDraftAndVersion(activeDraft)
            activeDraft = refreshed.activeDraft
            activeVersion = refreshed.activeVersion
            const wf = await request<WorkflowReview>(base + '/pipeline/github/workflows', {
              method: 'POST',
              csrf: user.csrf_token,
              body: {
                pipeline_version_id: activeVersion.id,
                runner: { kind: 'github-hosted', group: null },
                environment: 'testing',
                target_id: null,
                snyk_enabled: false,
              },
            })
            const synced = await request<WorkflowReview>(`${base}/pipeline/github/workflows/${wf.id}/synchronize`, {
              method: 'POST',
              csrf: user.csrf_token,
              body: { digest: wf.digest, replace_existing: true },
            })
            if (synced.sync.status !== 'installed') {
              setPendingPr({ id: wf.id, url: synced.sync.url, branch: wf.branch })
              return null
            }
            return startRun(activeDraft, activeVersion.id, 'github-actions', wf.id)
          }
          const currentVersion = activeVersion ?? await save.mutateAsync()
          return startRun(activeDraft, currentVersion.id, 'github-actions', pendingPr.id)
        }

        const version = activeVersion ?? await save.mutateAsync()
        const wf = await request<WorkflowReview>(base + '/pipeline/github/workflows', {
          method: 'POST',
          csrf: user.csrf_token,
          body: {
            pipeline_version_id: version.id,
            runner: { kind: 'github-hosted', group: null },
            environment: 'testing',
            target_id: null,
            snyk_enabled: false,
          },
        })
        const synced = await request<WorkflowReview>(`${base}/pipeline/github/workflows/${wf.id}/synchronize`, {
          method: 'POST',
          csrf: user.csrf_token,
          body: { digest: wf.digest, replace_existing: true, direct_push: mode === 'direct' },
        })
        if (synced.sync.status === 'merge_required') {
          setPendingPr({ id: wf.id, url: synced.sync.url, branch: wf.branch })
          setLaunchChoiceOpen(false)
          return null
        }
        const syncedCommit = (synced.sync as { commit?: string }).commit
        if (syncedCommit && syncedCommit !== activeDraft.repository?.commit_sha) {
          const refreshed = await refreshDraftAndVersion(activeDraft)
          activeDraft = refreshed.activeDraft
          activeVersion = refreshed.activeVersion
          const freshWf = await request<WorkflowReview>(base + '/pipeline/github/workflows', {
            method: 'POST',
            csrf: user.csrf_token,
            body: {
              pipeline_version_id: activeVersion.id,
              runner: { kind: 'github-hosted', group: null },
              environment: 'testing',
              target_id: null,
              snyk_enabled: false,
            },
          })
          await request<WorkflowReview>(`${base}/pipeline/github/workflows/${freshWf.id}/synchronize`, {
            method: 'POST',
            csrf: user.csrf_token,
            body: { digest: freshWf.digest, replace_existing: true },
          })
          return startRun(activeDraft, activeVersion.id, 'github-actions', freshWf.id)
        }
        return startRun(activeDraft, version.id, 'github-actions', wf.id)
      }

      const version = latestVersion && !isDirty ? latestVersion : await save.mutateAsync()
      return startRun(draft, version.id, 'local')
    },
    onSuccess: data => {
      if (!data) return
      setPendingPr(null)
      setLaunchChoiceOpen(false)
      void client.invalidateQueries({ queryKey: ['onboarding', workspace.id, draft.project_id] })
      navigate(workspaceUrl(workspace.id, `/projects/${draft.project_id}/executions/${data.id}`))
    },
  })
  const render = useMutation({
    mutationFn: (validationMode: boolean) => request<{ path: string; text: string; unsupported_yaml?: string[] }>(base + '/pipeline/export', {
      method: 'POST', csrf: user.csrf_token, body: { graph, provider, services, ...(validationMode ? { text: yaml?.text } : {}) },
    }),
    onSuccess: (response, validated) => {
      if (!validated) setYaml({ path: response.path, text: response.text, unsupported: response.unsupported_yaml })
      updateCopy(validated ? 'YAML validated cleanly against canonical pipeline and actionlint.' : '')
    },
  })

  function addCatalogStage(item: StageCatalogItem, position?: { x: number; y: number }) {
    if (!editable) return
    const nextNum = seq
    setSeq(s => s + 1)
    const id = `${item.id}-${nextNum}`.replace(/[^a-z0-9_-]/g, '-').slice(0, 62)
    const nextStage: Stage = {
      ...item.template,
      id,
      optional: true,
      position: position ?? null,
    }
    commitGraph({ stages: [...graph.stages, nextStage] })
    setSelected(id)
  }

  function duplicateStage(stage: Stage) {
    if (!editable) return
    const nextNum = seq
    setSeq(s => s + 1)
    const id = `${stage.id}-copy-${nextNum}`.slice(0, 62)
    const pos = stage.position ? { x: stage.position.x + 36, y: stage.position.y + 42 } : null
    const copyStage: Stage = { ...stage, id, name: `${stage.name} (Copy)`, optional: true, position: pos }
    commitGraph({ stages: [...graph.stages, copyStage] })
    setSelected(id)
  }

  const active = graph.stages.find(stage => stage.id === selected) ?? graph.stages[0]
  const other = preview.services.filter(item => item.root !== preview.primary_root)
  const latestVersion = versions.data?.items[0]
  const isDirty = latestVersion ? JSON.stringify(latestVersion.graph) !== JSON.stringify(graph) : true

  const groupedCatalog = useMemo(() => {
    const map = new Map<string, StageCatalogItem[]>()
    const q = catalogSearch.trim().toLowerCase()
    for (const item of catalog.data?.items ?? []) {
      if (q && !item.name.toLowerCase().includes(q) && !item.category.toLowerCase().includes(q)) continue
      map.set(item.category, [...(map.get(item.category) ?? []), item])
    }
    return Array.from(map.entries())
  }, [catalog.data, catalogSearch])

  useEffect(() => {
    if (centerTab === 'yaml' && !yaml && !render.isPending) {
      render.mutate(false)
    }
  }, [centerTab, yaml, render])

  return <div className="pipeline-stack">
    {other.length > 0 && <details className="panel pipeline-fixtures"><summary>Additional detected services</summary>
      {other.map(service => <ServiceEditor key={service.root} service={service}
        approved={services.find(item => item.root === service.root)}
        change={value => setServices([...services.filter(item => item.root !== service.root), ...(value ? [value] : [])])} />)}
      <Button variant="outline" onClick={() => refresh(services)}>Apply service configuration</Button>
    </details>}

    <section className="panel">
      <div className="pipeline-toolbar">
        <div className="pipeline-tabs" role="tablist" aria-label="Pipeline workspace views" style={{ borderBottom: 0, padding: 0 }}>
          <button type="button" role="tab" aria-selected={centerTab === 'visual'} onClick={() => setCenterTab('visual')}>
            {onboarding ? 'Preview & Edit' : 'Visual Builder'}</button>
          <button type="button" role="tab" aria-selected={centerTab === 'yaml'} onClick={() => setCenterTab('yaml')}>
            {onboarding ? 'Generated YAML' : 'YAML Editor'}</button>
          {!onboarding && (
            <button type="button" role="tab" aria-selected={centerTab === 'versions'} onClick={() => setCenterTab('versions')}>
              Versions {versions.data?.items.length ? `(${versions.data.items.length})` : ''}</button>
          )}
          {!onboarding && (showExecutions || (projectRuns.data?.items.length ?? 0) > 0) && (
            <button type="button" role="tab" aria-selected={centerTab === 'executions'} onClick={() => setCenterTab('executions')}>Executions</button>
          )}
        </div>
        <div className="pipeline-filters">
          {latestVersion && <span className={isDirty ? 'tag' : 'tag state-good'}>
            {isDirty ? `Draft · based on v${latestVersion.number}` : `Published v${latestVersion.number}`}
          </span>}
          {editable && !onboarding && <>
            <Button size="small" variant="outline" disabled={cursor <= 0} onClick={() => setCursor(c => Math.max(0, c - 1))} title="Undo">
              <Undo2 size={14} /></Button>
            <Button size="small" variant="outline" disabled={cursor >= history.length - 1} onClick={() => setCursor(c => Math.min(history.length - 1, c + 1))} title="Redo">
              <Redo2 size={14} /></Button>
            <Button size="small" variant="outline" onClick={() => refresh(services)} title="Regenerate pipeline from project detection">
              <RefreshCw size={14} /> Regenerate</Button>
            <Button size="small" variant="outline" disabled={recommendMut.isPending} onClick={() => recommendMut.mutate(true)} title="Analyze recommended stages">
              <Sparkles size={14} /> {recommendMut.isPending ? 'Analyzing…' : 'Recommend'}</Button>
            <Button size="small" variant="outline" disabled={validateMut.isPending} onClick={() => validateMut.mutate(graph)}>
              {validateMut.isPending ? 'Checking…' : 'Validate graph'}</Button>
          </>}
          {editable && onboarding && githubAvailable && manager(workspace.role) && (
            <select aria-label="Execution runner" value={executionMode} onChange={event => {
              setExecutionMode(event.target.value as 'github-actions' | 'local')
              setPendingPr(null)
            }}>
              <option value="github-actions">GitHub Actions</option>
              <option value="local">Local worker</option>
            </select>
          )}
          {editable && <>
            <Button size="small" variant={onboarding ? 'outline' : 'default'} onClick={() => save.mutate()} disabled={save.isPending || launchDirect.isPending}>
              <Check size={15} />{save.isPending ? 'Saving…' : onboarding ? 'Save pipeline' : 'Validate and save'}</Button>
            {onboarding && (
              <Button size="small" onClick={() => {
                if (pendingPr) {
                  launchDirect.mutate('pr')
                } else if (useGitHubActions) {
                  launchDirect.reset()
                  setLaunchChoiceOpen(true)
                } else {
                  launchDirect.mutate('direct')
                }
              }} disabled={launchDirect.isPending || save.isPending}>
                {launchDirect.isPending ? 'Launching…' : pendingPr ? 'Check PR & launch' : useGitHubActions ? 'Launch on GitHub Actions' : 'Launch pipeline'}<ArrowRight size={15} /></Button>
            )}
          </>}
        </div>
      </div>

      {validation && (
        <div className="pipeline-tab-content" style={{ paddingBottom: 0 }}>
          {validation.valid ? (
            <div className="tag state-good">{validation.summary}</div>
          ) : (
            <div className="error-block" role="alert">
              <AlertTriangle size={16} />
              <div><strong>{validation.summary}</strong>
                <ul style={{ margin: '4px 0 0 16px' }}>{validation.blocking_errors.map((e, i) => <li key={i}>{e.message}</li>)}</ul>
              </div>
            </div>
          )}
          {validation.warnings.length > 0 && (
            <p className="pipeline-pending" style={{ marginTop: 8 }}>
              {validation.warnings.map(w => w.message).join(' · ')}
            </p>
          )}
        </div>
      )}

      {aiRec && (
        <div className="pipeline-tab-content" style={{ paddingBottom: 0 }}>
          <div className="pipeline-pending" style={{ borderLeftColor: 'var(--primary)', background: '#2563eb0c' }}>
            <strong>{aiRec.ai_used ? 'AI-assisted recommendation' : 'Deterministic technology recommendations'}</strong>
            <p className="muted">{aiRec.ai_summary ?? `${aiRec.recommendations.length} stages matched your repository manifest and policy.`}</p>
          </div>
        </div>
      )}

      {message && <p className="pipeline-tab-content" style={{ paddingBottom: 0 }} role="status">{message}</p>}
      {pendingPr && (
        <div className="pipeline-tab-content" style={{ paddingBottom: 0 }}>
          <div className="pipeline-pending pipeline-toolbar" style={{ padding: '10px 14px', borderBottom: 0 }}>
            <span>Workflow Pull Request created for <code>{pendingPr.branch}</code>. Merge it on GitHub, then click <strong>Check PR &amp; launch</strong>.</span>
            <div className="pipeline-filters">
              {pendingPr.url && <a className="section-link" href={pendingPr.url} target="_blank" rel="noreferrer">Open PR on GitHub</a>}
              <Button size="small" onClick={() => launchDirect.mutate('pr')} disabled={launchDirect.isPending}>
                {launchDirect.isPending ? 'Checking…' : 'I merged the PR — Launch'}
              </Button>
            </div>
          </div>
        </div>
      )}
      {(save.error || launchDirect.error) && (
        <div className="pipeline-tab-content" style={{ paddingBottom: 0 }}>
          <Failure error={save.error ?? launchDirect.error} />
        </div>
      )}

      {centerTab === 'visual' && (
        <div className="pipeline-three-panel">
          <aside className="pipeline-library panel-form" aria-label="Stage library">
            <div className="pipeline-details-title" style={{ marginBottom: 4 }}>
              <h3>Stage Library</h3>
              <small className="muted">Drag or add</small>
            </div>
            <input aria-label="Search stage library" placeholder="Search stages & scanners…" value={catalogSearch}
              onChange={e => setCatalogSearch(e.target.value)} />
            {catalog.isPending && <Skeleton />}
            <div className="pipeline-library-list">
              {groupedCatalog.map(([category, items]) => (
                <details key={category} open>
                  <summary>{category} ({items.length})</summary>
                  <ul>
                    {items.map(item => (
                      <li key={item.id} className="library-item" draggable={editable && item.available}
                        data-disabled={!item.available || undefined}
                        onDragStart={e => e.dataTransfer.setData('application/x-devsecops-stage', item.id)}>
                        <div className="min-w-0 flex-1">
                          <strong>{item.name}</strong>
                          <small className="muted">{item.available ? item.description : item.reason}</small>
                        </div>
                        {editable && (
                          <Button type="button" size="small" variant="outline" disabled={!item.available}
                            onClick={() => addCatalogStage(item)} title={item.available ? `Add ${item.name}` : item.reason}>
                            <Plus size={13} />
                          </Button>
                        )}
                      </li>
                    ))}
                  </ul>
                </details>
              ))}
            </div>
          </aside>

          <div className="pipeline-center-canvas">
            <PipelineFlow graph={graph} editable={editable} select={setSelected} opened={active?.id}
              validationErrors={validation?.blocking_errors}
              onDropComponent={(id, pos) => {
                const found = catalog.data?.items.find(c => c.id === id)
                if (found && found.available) addCatalogStage(found, pos)
              }}
              change={value => commitGraph(value)} />
            <div className="pipeline-toolbar">
              <div className="pipeline-filters">{graph.stages.map(stage => <button type="button" className="tag" key={stage.id}
                aria-pressed={active?.id === stage.id} onClick={() => setSelected(stage.id)}>{stage.name}{stage.service !== 'Workspace' ? ` · ${stage.service}` : ''}</button>)}</div>
            </div>
          </div>

          {active && (
            <StageSettings key={active.id} graph={graph} stage={active} editable={editable}
              projectUrl={onboardingConfigureUrl}
              errors={(validation?.blocking_errors ?? []).filter(e => e.stage_id === active.id)}
              onDuplicate={duplicateStage}
              update={value => commitGraph(value)} />
          )}
        </div>
      )}

      {centerTab === 'yaml' && (
        <div className="pipeline-tab-content pipeline-stack">
          <div className="pipeline-toolbar" style={{ padding: '0 0 12px', borderBottom: '1px solid var(--border)' }}>
            <div className="pipeline-filters">
              <select aria-label="Workflow provider" value={provider} onChange={event => {
                setProvider(event.target.value as Provider); setYaml(undefined); render.reset()
              }}><option value="github">GitHub Actions</option><option value="gitlab">GitLab CI</option></select>
              <Button size="small" variant="outline" onClick={() => render.mutate(false)} disabled={render.isPending}>
                {render.isPending ? 'Generating…' : 'Sync YAML from graph'}</Button>
            </div>
            {yaml && <code>{yaml.path}</code>}
          </div>
          {render.error && <Failure error={render.error} />}
          {yaml && <>
            <Suspense fallback={<Skeleton />}><YamlEditor value={yaml.text}
              onChange={text => { setYaml({ ...yaml, text }); updateCopy('') }} dark={user.theme === 'dark'} /></Suspense>
            <div className="pipeline-toolbar" style={{ borderBottom: 0, padding: 0 }}>
              <div className="pipeline-filters">
                <Button size="small" variant="outline" onClick={() => render.mutate(true)} disabled={render.isPending}>Validate YAML (actionlint)</Button>
                <Button size="small" variant="outline" onClick={() => {
                  void navigator.clipboard.writeText(yaml.text)
                    .then(() => updateCopy('Copied to clipboard.'), () => updateCopy('Clipboard access unavailable.'))
                }}>Copy</Button>
                <Button size="small" variant="outline" onClick={() => {
                  const url = URL.createObjectURL(new Blob([yaml.text], { type: 'text/yaml' }))
                  const link = Object.assign(document.createElement('a'), { href: url, download: yaml.path.split('/').at(-1) ?? 'pipeline.yml' })
                  link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
                }}><Download size={15} /> Download</Button>
              </div>
              <small role="status">{copy}</small>
            </div>
          </>}
        </div>
      )}

      {centerTab === 'versions' && (
        <div className="pipeline-tab-content pipeline-stack">
          <header className="panel-header" style={{ padding: 0, border: 0 }}>
            <div><h3>Pipeline versions</h3><p className="muted">Versions are immutable. Restoring loads a draft; editing never alters historical runs.</p></div>
          </header>
          {versions.isPending && <Skeleton />}
          {versions.error && <Failure error={versions.error} />}
          {versions.data?.items.length === 0 && <p className="muted">Save a valid graph to create the first version.</p>}
          {versions.data?.items.map(item => <div key={item.id} className="pipeline-toolbar">
            <div><strong>Version {item.number}</strong> <code>{item.digest.slice(0, 12)}</code>{' '}
              <small className="muted">{dateLabel(item.created_at)}</small></div>
            <div className="pipeline-filters">
              <Button size="small" variant="outline" onClick={() => setCompare(compare?.id === item.id ? undefined : item)}>
                {compare?.id === item.id ? 'Close comparison' : 'Compare'}</Button>
              {editable && <Button size="small" variant="outline" onClick={() => {
                commitGraph(item.graph)
                setServices(item.service_configurations.slice(1))
                setCenterTab('visual')
                setMessage(`Version ${item.number} restored to draft. Validate and save to publish a new version.`)
              }}>Restore to editor</Button>}
            </div>
          </div>)}
          {compare && <Suspense fallback={<Skeleton />}><VersionDiff original={JSON.stringify(compare.graph, null, 2)}
            modified={JSON.stringify(graph, null, 2)} dark={user.theme === 'dark'} /></Suspense>}
        </div>
      )}

      {centerTab === 'executions' && (
        <div className="pipeline-tab-content pipeline-stack">
          {projectRuns.isPending && <Skeleton />}
          {projectRuns.error && <Failure error={projectRuns.error} />}
          {!projectRuns.isPending && !projectRuns.data?.items.length && (
            <Empty icon={Workflow} title="No executions yet" detail="Launch this pipeline from Review & Launch to track live GitHub Actions or local runs." />
          )}
          {projectRuns.data?.items.map(r => (
            <div className="pipeline-list-row" key={r.id}>
              <div>
                <Link className="section-link" to={workspaceUrl(workspace.id, `/projects/${draft.project_id}/executions/${r.id}`)}>
                  Run {r.id.slice(0, 8)}</Link>
                <small>{r.trigger} · {r.source.environment} · {dateLabel(r.created_at)}</small>
              </div>
              <div><code>{r.source.commit_sha.slice(0, 12)}</code></div>
              <div><StatusPill status={r.status} /></div>
              <small>Version {versions.data?.items.find(v => v.id === r.pipeline_version_id)?.number ?? r.pipeline_version_id.slice(0, 6)}</small>
            </div>
          ))}
        </div>
      )}
    </section>

    {!onboarding && draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected' &&
      <GitHubWorkflowReview base={base} versionId={latestVersion?.id} />}
    {launchChoiceOpen && (
      <Modal open onOpenChange={open => { if (!open && !launchDirect.isPending) setLaunchChoiceOpen(false) }}
        title="Launch on GitHub Actions"
        description={`Choose how to publish .github/workflows/devsecops.yml to ${draft.repository?.branch ?? 'main'}.`}>
        <div className="pipeline-stack">
          <div className="pipeline-node-detail">
            <strong>Direct Launch</strong>
            <p className="muted">Directly push <code>.github/workflows/devsecops.yml</code> to <code>{draft.repository?.branch ?? 'main'}</code> and trigger GitHub Actions immediately.</p>
            <div style={{ marginTop: 10 }}>
              <Button onClick={() => launchDirect.mutate('direct')} disabled={launchDirect.isPending}>
                <Rocket size={15} /> {launchDirect.isPending ? 'Pushing & launching…' : 'Direct launch'}
              </Button>
            </div>
          </div>
          <div className="pipeline-node-detail">
            <strong>Pull Request</strong>
            <p className="muted">Open a Pull Request on GitHub to review and merge the workflow before triggering.</p>
            <div style={{ marginTop: 10 }}>
              <Button variant="outline" onClick={() => launchDirect.mutate('pr')} disabled={launchDirect.isPending}>
                <GitPullRequest size={15} /> {launchDirect.isPending ? 'Creating PR…' : 'Create Pull Request'}
              </Button>
            </div>
          </div>
          {launchDirect.error != null && <Failure error={launchDirect.error} />}
        </div>
      </Modal>
    )}
  </div>
}

export function PipelineBuilder({ draft, showExecutions = false, onboarding = false }: { draft: Draft; showExecutions?: boolean; onboarding?: boolean }) {
  const { workspace, user } = useWorkspace()
  const base = projectPath(workspace.id, draft.project_id)
  const versions = useQuery({ queryKey: ['pipeline-versions', base], queryFn: () => request<Items<Version>>(base + '/pipeline/versions') })
  const first = versions.data?.items[0]
  const [override, setOverride] = useState<Build[] | null>(null)
  const extra = override ?? first?.service_configurations.slice(1) ?? []
  const preview = useQuery({
    queryKey: ['pipeline-preview', base, draft.revision, extra], enabled: !!draft.build && !versions.isPending,
    queryFn: () => request<{ graph: Graph; services: Service[]; primary_root: string }>(base + '/pipeline/preview', {
      method: 'POST', csrf: user.csrf_token, body: { services: extra },
    }),
  })
  if (!draft.build) return <Empty icon={Workflow} title="Approve build configuration first"
    detail="Pipeline generation uses the commands and application root you select during onboarding." />
  if (preview.isPending) return <Skeleton />
  if (preview.error instanceof ApiError && preview.error.code === 'runtime_version_unavailable') {
    const editable = builder(workspace.role) && !draft.archived_at
    const field = preview.error.issues.find(issue => issue.code === 'runtime_version_unavailable')?.field
    const index = field?.match(/^services\.(\d+)\.runtime_version$/)?.[1]
    const service = index === undefined ? undefined : extra[Number(index)]
    if (service) return <div className="pipeline-stack">
      <Failure error={preview.error} />
      <section className="panel">
        <header className="panel-header"><div><h2>{service.project_name} runtime</h2><code>{service.root}</code></div></header>
        {editable && <form className="pipeline-tab-content stack-form" key={service.root} onSubmit={event => {
          event.preventDefault()
          const runtimeVersion = new FormData(event.currentTarget).get('runtime_version')
          if (typeof runtimeVersion === 'string') {
            setOverride(extra.map(item => item.root === service.root ? { ...item, runtime_version: runtimeVersion } : item))
          }
        }}>
          <label>Runtime version<input name="runtime_version" defaultValue={service.runtime_version} maxLength={250} /></label>
          <div className="form-actions"><Button>Apply service configuration</Button></div>
        </form>}
      </section>
    </div>
    return <Failure error={preview.error} action={editable &&
      <Button asChild variant="outline" size="small"><Link to={workspaceUrl(workspace.id, `/projects/${draft.project_id}/onboarding?step=2`)}>
        Edit build settings</Link></Button>} />
  }
  if (preview.error) return <Failure error={preview.error} retry={() => void preview.refetch()} />
  const matches = first && preview.data.graph.stages.every(stage => first.graph.stages.some(item =>
    item.id === stage.id && item.root === stage.root && item.adapter === stage.adapter &&
    item.runtime_image === stage.runtime_image && item.commands.join('\0') === stage.commands.join('\0')))
  return <GraphWorkspace key={JSON.stringify(override)} draft={draft} initialServices={extra}
    start={override ? preview.data.graph : matches ? first.graph : preview.data.graph} preview={preview.data}
    refresh={value => setOverride([...value])} showExecutions={showExecutions} onboarding={onboarding} />
}

const policyChecks = [
  ['require_tests', 'Require tests for every service'],
  ['require_approval', 'Require administrator approval before execution'],
  ['stop_on_failure', 'Stop scheduling dependent work after a failure'],
  ['require_source_security', 'Require completed source security scans'],
  ['require_container_security', 'Require an image vulnerability report'],
] as const

export function PipelinePolicy({ draft }: { draft: Draft }) {
  const { workspace, user } = useWorkspace()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const key = ['pipeline-policy', base]
  const query = useQuery({ queryKey: key, queryFn: () => request<{ number: number; policy: Policy }>(base + '/pipeline/policy') })
  const [values, setValues] = useState<Policy>()
  const rules = values ?? query.data?.policy
  const save = useMutation({
    mutationFn: (policy: Policy) => request<{ number: number; policy: Policy }>(base + '/pipeline/policy', {
      method: 'PUT', body: policy, csrf: user.csrf_token,
    }),
    onSuccess: data => { client.setQueryData(key, data); setValues(undefined) },
  })
  if (query.error) return <Failure error={query.error} />
  if (!rules) return <Skeleton />
  const editable = manager(workspace.role) && !draft.archived_at
  return <section className="panel">
    <header className="panel-header"><div><h2>Execution policy</h2>
      <p>{query.data?.number ? `Saved policy v${query.data.number}` : 'Workspace defaults'} · Only workspace managers can update this policy.</p></div></header>
    <form onSubmit={event => { event.preventDefault(); save.mutate(rules) }} className="panel-form">
      <fieldset className="pipeline-policy" disabled={!editable || save.isPending}>
        {policyChecks.map(([key, name]) => <label className="flex items-center gap-2" key={key}>
          <input type="checkbox" checked={rules[key]} onChange={event => setValues({ ...rules, [key]: event.target.checked })} />{name}</label>)}
        <label>Block at severity<select value={rules.severity_threshold ?? ''} onChange={event => setValues({
          ...rules, severity_threshold: (event.target.value || null) as Policy['severity_threshold'],
        })}><option value="">Record findings only</option>
          <option value="low">Low or higher</option><option value="medium">Medium or higher</option>
          <option value="high">High or higher</option><option value="critical">Critical</option></select></label>
        <div className="form-grid"><label>Concurrent project runs<input type="number" min={1} max={8} value={rules.max_concurrent_runs}
          onChange={event => setValues({ ...rules, max_concurrent_runs: Number(event.target.value) })} /></label>
          <label>Automatic retries per stage<input type="number" min={0} max={3} value={rules.max_retries}
            onChange={event => setValues({ ...rules, max_retries: Number(event.target.value) })} /></label></div>
      </fieldset>
      {(rules.require_source_security || rules.require_container_security) && <p className="pipeline-pending">
        Missing or incomplete required scan coverage blocks packaging.</p>}
      {editable && <Button disabled={!values || save.isPending}>Save execution policy</Button>}
      {save.error && <Failure error={save.error} />}
      {save.isSuccess && !values && <small role="status">Policy saved.</small>}
    </form>
  </section>
}

export function PipelineReview({ draft, onEditPipeline }: { draft: Draft; onEditPipeline?: () => void }) {
  const { workspace, user } = useWorkspace()
  const navigate = useNavigate()
  const client = useQueryClient()
  const base = projectPath(workspace.id, draft.project_id)
  const [environment, setEnvironment] = useState<Environment>('testing')
  const [versionId, setVersion] = useState('')
  const [workflowId, setWorkflow] = useState('')
  const [prBanner, setPrBanner] = useState<{ url?: string; branch: string } | null>(null)
  const githubConnected = draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected'
  const connections = useQuery({
    queryKey: ['connections', workspace.id],
    enabled: draft.repository?.provider === 'github',
    queryFn: () => request<Items<Connection>>(scope(workspace.id) + '/connections'),
  })
  const workspaceGithub = connections.data?.items.find(item => item.provider === 'github' && item.status === 'connected')
  const githubAvailable = githubConnected || Boolean(draft.repository?.provider === 'github' && workspaceGithub)
  const [executionProvider, setExecutionProvider] = useState<'github-actions' | 'local'>(
    draft.repository?.provider === 'github' ? 'github-actions' : (draft.repository?.execution_provider ?? 'local'),
  )
  const workflows = useGitHubWorkflows(base, githubAvailable)
  const [skip, setSkip] = useState(true)
  const [requestId, setRequestId] = useState(() => crypto.randomUUID())
  const versions = useQuery({ queryKey: ['pipeline-versions', base], queryFn: () => request<Items<Version>>(base + '/pipeline/versions') })
  const chosen = versions.data?.items.find(item => item.id === versionId) ?? versions.data?.items[0]
  const allWorkflowsForVersion = workflows.data?.items.filter(item => item.pipeline_version_id === chosen?.id) ?? []
  const synchronized = allWorkflowsForVersion.filter(item => item.sync.status !== 'review')
  const workflow = synchronized.find(item => item.id === workflowId) ?? synchronized[0]
  const latestRevision = allWorkflowsForVersion[0]
  const managed = executionProvider === 'github-actions' && githubAvailable
  const rules = useQuery({ queryKey: ['pipeline-policy', base], queryFn: () => request<{ number: number; policy: Policy }>(base + '/pipeline/policy') })
  const variables = useQuery({ queryKey: ['pipeline-review-variables', base, environment],
    queryFn: () => request<Variables>(base + '/environments/' + environment + '/variables') })
  const delivery = useQuery({ queryKey: ['delivery-targets', base], queryFn: () =>
    request<{ items: { id: string; name: string; environment: string; require_approval: boolean }[] }>(base + '/deployment-targets') })
  const validate = useQuery({
    queryKey: ['pipeline-review-validate', base, chosen?.id, environment],
    enabled: Boolean(chosen),
    queryFn: () => request<ValidationReport>(base + '/pipeline/validate', {
      method: 'POST', csrf: user.csrf_token,
      body: { graph: chosen?.graph, services: chosen?.service_configurations.slice(1) ?? [], environment },
    }),
  })
  const checkSync = useMutation({
    mutationFn: (revId: string) => request(base + `/pipeline/github/workflows/${revId}/check`, { method: 'POST', csrf: user.csrf_token }),
    onSuccess: () => void workflows.refetch(),
  })
  const start = useMutation({
    mutationFn: async (mode: 'direct' | 'pr' = 'direct'): Promise<Run | null> => {
      if (!chosen) throw new ApiError(409, 'pipeline_version_missing', 'Save a pipeline version first.')
      const envAllowSkip = !variables.data?.items.some(item => !item.deleted && (item.configured || item.required))
      let activeDraft = draft
      let activeVersion = chosen
      let targetWorkflowId = workflow?.id

      if (managed && (!targetWorkflowId || mode === 'pr')) {
        if (!githubConnected && workspaceGithub) {
          const bound = await refreshDraftAndSaveVersion(
            base, workspace.id, user.csrf_token, client, draft,
            chosen.graph, chosen.service_configurations.slice(1), workspaceGithub.id,
          )
          activeDraft = bound.activeDraft
          activeVersion = bound.activeVersion
        }
        const wf = await request<WorkflowReview>(base + '/pipeline/github/workflows', {
          method: 'POST',
          csrf: user.csrf_token,
          body: {
            pipeline_version_id: activeVersion.id,
            runner: { kind: 'github-hosted', group: null },
            environment,
            target_id: null,
            snyk_enabled: false,
          },
        })
        const synced = await request<WorkflowReview>(`${base}/pipeline/github/workflows/${wf.id}/synchronize`, {
          method: 'POST',
          csrf: user.csrf_token,
          body: { digest: wf.digest, replace_existing: true, direct_push: mode === 'direct' },
        })
        if (synced.sync.status === 'merge_required') {
          setPrBanner({ url: synced.sync.url, branch: wf.branch })
          void workflows.refetch()
          return null
        }
        targetWorkflowId = wf.id
        const syncedCommit = (synced.sync as { commit?: string }).commit
        if (syncedCommit && syncedCommit !== activeDraft.repository?.commit_sha) {
          const refreshed = await refreshDraftAndSaveVersion(
            base, workspace.id, user.csrf_token, client, activeDraft,
            activeVersion.graph, activeVersion.service_configurations.slice(1),
          )
          activeDraft = refreshed.activeDraft
          activeVersion = refreshed.activeVersion
          const freshWf = await request<WorkflowReview>(base + '/pipeline/github/workflows', {
            method: 'POST',
            csrf: user.csrf_token,
            body: {
              pipeline_version_id: activeVersion.id,
              runner: { kind: 'github-hosted', group: null },
              environment,
              target_id: null,
              snyk_enabled: false,
            },
          })
          await request<WorkflowReview>(`${base}/pipeline/github/workflows/${freshWf.id}/synchronize`, {
            method: 'POST',
            csrf: user.csrf_token,
            body: { digest: freshWf.digest, replace_existing: true },
          })
          targetWorkflowId = freshWf.id
        }
      }

      return request<Run>(base + '/executions', {
        method: 'POST',
        csrf: user.csrf_token,
        body: {
          pipeline_version_id: activeVersion.id,
          request_id: requestId,
          revision: activeDraft.revision,
          environment,
          environment_revision: variables.data?.revision,
          skip_variables: skip || envAllowSkip,
          execution_provider: managed ? 'github-actions' : 'local',
          ...(managed && targetWorkflowId ? { github_workflow_id: targetWorkflowId } : {}),
        },
      })
    },
    onSuccess: data => {
      setRequestId(crypto.randomUUID())
      if (!data) return
      setPrBanner(null)
      void client.invalidateQueries({ queryKey: ['onboarding', workspace.id, draft.project_id] })
      navigate(workspaceUrl(workspace.id, `/projects/${draft.project_id}/executions/${data.id}`))
    },
  })
  const state = variables.data
  const issue = variables.error ?? versions.error ?? rules.error
  if (issue) return <Failure error={issue} />
  if (!state || versions.isPending || rules.isPending) return <Skeleton />
  const required = state.missing_required
  const envNames = state.items.filter(item => item.configured && !item.deleted && !item.revoked)
  const allowSkip = !state.items.some(item => !item.deleted && (item.configured || item.required))
  const hasProdTarget = delivery.data?.items.some(t => t.environment === 'production')
  return <section className="panel">
    <header className="panel-header"><div><h2>4. Review &amp; Launch</h2>
      <p>Verify detected technologies, validation checks, workflow synchronization, and policies before starting execution.</p></div>
      {onEditPipeline && <Button size="small" variant="outline" onClick={onEditPipeline}><ArrowLeft size={14} /> Edit Pipeline</Button>}
    </header>
    <div className="panel-form pipeline-stack">
      {!chosen && <p className="pipeline-pending">Save a validated pipeline version in Step 3 before launching.</p>}
      <div className="form-grid">
        <label>Execution environment<select value={environment} onChange={event => {
          setEnvironment(event.target.value as Environment); setSkip(true); start.reset()
        }}>{Object.entries(environmentNames).filter(([name]) => name !== 'production' || manager(workspace.role))
          .map(([name, label]) => <option key={name} value={name}>{label}</option>)}</select></label>
        <label>Pipeline version<select value={chosen?.id ?? ''} onChange={event => setVersion(event.target.value)}>
          {!chosen && <option value="">No saved pipeline</option>}
          {versions.data?.items.map(item => <option key={item.id} value={item.id}>Version {item.number} ({item.digest.slice(0, 8)})</option>)}</select></label>
      </div>
      {githubAvailable && <div className="form-grid"><label>Execution provider<select value={executionProvider}
        onChange={event => setExecutionProvider(event.target.value as typeof executionProvider)}>
        <option value="github-actions">GitHub Actions</option><option value="local">Local isolated runner</option>
      </select></label>{managed && <label>Reviewed workflow<select value={workflow?.id ?? ''} onChange={event => setWorkflow(event.target.value)}>
        {!workflow && <option value="">Auto-push workflow on launch</option>}
        {synchronized.map(item => <option value={item.id} key={item.id}>{item.digest.slice(0, 12)} · {item.branch} · {item.sync.status}</option>)}
      </select></label>}</div>}

      {managed && ((latestRevision && latestRevision.sync.status === 'merge_required') || prBanner) && (
        <div className="pipeline-pending pipeline-toolbar" style={{ padding: '10px 14px', borderBottom: 0 }}>
          <span>Pull request awaiting merge on <code>{prBanner?.branch ?? latestRevision?.branch}</code>.</span>
          <div className="pipeline-filters">
            {(prBanner?.url ?? latestRevision?.sync.url) && (
              <a className="section-link" href={prBanner?.url ?? latestRevision?.sync.url} target="_blank" rel="noreferrer">Open PR</a>
            )}
            {latestRevision && (
              <Button size="small" variant="outline" disabled={checkSync.isPending} onClick={() => checkSync.mutate(latestRevision.id)}>
                {checkSync.isPending ? 'Checking…' : 'Refresh PR status'}</Button>
            )}
          </div>
        </div>
      )}

      <div className="pipeline-review-grid">
        <div><small>Repository and branch</small><strong>{draft.repository?.full_name}</strong><br />{draft.repository?.branch} · <code>{draft.repository?.commit_sha.slice(0, 12)}</code></div>
        <div><small>Detected technologies</small><strong>{draft.detection?.languages.join(', ') || draft.build?.framework || 'Custom'}</strong><br />
          <code>{draft.build?.build || 'No build command'}</code></div>
        <div><small>Environment &amp; variables</small><strong>{envNames.length} configured in {environmentNames[environment]}</strong><br />{envNames.map(item => item.name).join(', ') || 'None required'}</div>
        <div><small>Deployment readiness</small>{delivery.error ? 'Targets unavailable' :
          delivery.data?.items.filter(target => target.environment === environment).map(target =>
            <p key={target.id}>{target.name}{target.require_approval ? ' · Approval required' : ''}</p>)
          ?? 'Checking targets'}{delivery.data && !delivery.data.items.some(t => t.environment === environment) && 'No target enrolled'}</div>
        <div><small>Security policy</small>{rules.data?.policy.require_approval || chosen?.graph.stages.some(item => item.approval)
          ? 'Administrator approval required' : 'Standard policy'} · {rules.data?.policy.severity_threshold ? `Block >= ${rules.data.policy.severity_threshold}` : 'Record findings'}</div>
        <div><small>Runner configuration</small>{managed ? (workflow ? `${workflow.runner.kind}${workflow.runner.group ? ` (${workflow.runner.group})` : ''}` : 'GitHub Actions (auto-sync on launch)') : draft.repository?.provider === 'fixture' ? 'Trusted synthetic fixture' : 'Isolated gVisor runner'}</div>
      </div>

      {validate.data && (
        <div className={validate.data.valid ? 'tag state-good' : 'error-block'}>
          {validate.data.valid ? <Check size={14} /> : <CircleAlert size={14} />} {validate.data.summary}
          {!validate.data.valid && validate.data.blocking_errors.map((e, i) => <span key={i}> · {e.message}</span>)}
        </div>
      )}

      {chosen && <details><summary className="muted" style={{ cursor: 'pointer' }}>Preview generated pipeline graph ({chosen.graph.stages.length} stages)</summary>
        <div style={{ marginTop: 10 }}><PipelineFlow graph={chosen.graph} select={() => {}} /></div>
      </details>}

      {required.length > 0 && <p className="pipeline-pending"><CircleAlert size={15} /> Configure required variables: {required.join(', ')}</p>}
      {allowSkip && <label className="flex items-center gap-2"><input type="checkbox" checked={skip}
        onChange={event => setSkip(event.target.checked)} /> This environment does not require variables</label>}
      {managed && environment === 'production' && !hasProdTarget && (
        <p className="pipeline-pending">Deployment blocked: GitHub production runs require an enrolled production deployment target and authorization boundary.</p>
      )}
      {managed && environment === 'production' && hasProdTarget && (
        <p className="pipeline-pending">Approval required: GitHub production deployment enforces OIDC identity verification and independent human approval before credentials are issued.</p>
      )}
      {start.error && <Failure error={start.error} />}
      <div className="form-actions">
        {onEditPipeline && <Button type="button" variant="outline" onClick={onEditPipeline}><ArrowLeft size={15} /> Back to Pipeline Builder</Button>}
        {managed && manager(workspace.role) && (
          <Button type="button" variant="outline" disabled={
            !chosen || (validate.data && !validate.data.valid) || (environment === 'production' && !hasProdTarget) || !!required.length || start.isPending
          } onClick={() => start.mutate('pr')}>
            <GitPullRequest size={15} /> Create Pull Request
          </Button>
        )}
        <Button onClick={() => start.mutate('direct')} disabled={
          !chosen || (validate.data && !validate.data.valid) || (managed && environment === 'production' && !hasProdTarget) || (managed && !workflow && !manager(workspace.role)) || !!required.length || (!allowSkip && !state.items.some(item => !item.deleted) && !skip) || start.isPending || !builder(workspace.role)
        }>
          {start.isPending
            ? (managed ? 'Syncing & launching on GitHub Actions…' : 'Queuing execution…')
            : (managed ? 'Launch on GitHub Actions' : 'Start DevSecOps Pipeline')}
          <ArrowRight size={16} />
        </Button>
      </div>
    </div>
  </section>
}

export function ProjectPipelinePage() {
  const { projectId = '' } = useParams()
  const { workspace } = useWorkspace()
  const base = projectPath(workspace.id, projectId)
  const draft = useQuery({ queryKey: ['onboarding', workspace.id, projectId], queryFn: () => request<Draft>(base + '/onboarding') })
  if (draft.error) return <Failure error={draft.error} />
  if (!draft.data) return <Skeleton />
  return <><PageHeading title="Pipeline builder" description={draft.data.project_name}
    actions={<Button asChild variant="outline"><Link to={workspaceUrl(workspace.id, `/projects/${projectId}/onboarding?step=3`)}>
      <GitBranch size={15} /> Project onboarding</Link></Button>} />
    <PipelineBuilder draft={draft.data} showExecutions /></>
}
