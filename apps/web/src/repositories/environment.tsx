import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, CircleAlert, Download, History, KeyRound, Plus, ShieldCheck, Upload } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { builder, dateLabel, manager, request } from '@/api'
import { Empty, Failure, Skeleton } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { Modal } from '@/components/ui/dialog'
import { useWorkspace } from '@/pages'
import { environmentNames, frontendExposure, projectPath, type Configuration, type Draft, type Environment,
  type Items, type Variable, type Variables } from './types'

type EnvEdit = { name: string; variable?: Variable }
type ImportPreview = { items: { name: string; collision: boolean; public_exposure: boolean }[]; revision: number }

type VarSyncStatus = { status: 'synchronized' | 'out_of_date' | 'revoked' | 'not_synced'; destination: string | null; kind: string; synchronized_at: string | null }
type VarSyncResponse = Items<{ version_id: string; name: string; destination: 'environment' | 'repository'; kind: 'secret' | 'variable'; synchronized_at: string; remote_deleted_at?: string | null }> & {
  status_by_variable?: Record<string, VarSyncStatus>; reproducibility_note?: string
}

function GitHubVariableSync({ project, repository, environment, items, hasProductionTarget }: {
  project: string; repository: string; environment: Environment; items: Variable[]; hasProductionTarget: boolean
}) {
  const { user } = useWorkspace()
  const path = `${project}/pipeline/github/variables/${environment}`
  const [selection, select] = useState('')
  const [destination, setDestination] = useState<'environment' | 'repository'>('environment')
  const [replace, setReplace] = useState(false)
  const [approve, setApprove] = useState(false)
  const status = useQuery({ queryKey: ['github-variable-sync', path], queryFn: () => request<VarSyncResponse>(path) })
  const sync = useMutation({ mutationFn: () => request(path, { method: 'POST', csrf: user.csrf_token,
    body: { version_id: selection, destination, replace_existing: replace },
  }), onSuccess: () => { void status.refetch(); setApprove(false); setReplace(false) } })
  const removeRemote = useMutation({
    mutationFn: (item: { name: string; destination: 'environment' | 'repository'; kind: 'secret' | 'variable' }) =>
      request(`${path}/${encodeURIComponent(item.name)}?destination=${item.destination}&kind=${item.kind}`, {
        method: 'DELETE', csrf: user.csrf_token,
      }),
    onSuccess: () => { void status.refetch() },
  })
  const productionBlocked = environment === 'production' && !hasProductionTarget
  return <section className="panel"><header className="panel-header"><div><h2>GitHub Actions synchronization</h2>
    <p>Publish the selected vault version to {repository}. {status.data?.reproducibility_note ?? 'Rotation affects future jobs that read that GitHub value.'}</p></div></header>
    <div className="panel-form pipeline-stack">
      {productionBlocked ? <p className="pipeline-pending">Production values require an enrolled deployment authorization boundary.</p> : <>
        <div className="form-grid"><label>Vault variable version<select value={selection} onChange={event => {
          select(event.target.value); setApprove(false); setReplace(false)
        }}><option value="">Select a version</option>{items.filter(item => item.configured && !item.revoked && !item.deleted)
          .map(item => <option value={item.version_id} key={item.version_id}>{item.name} · v{item.version} · {item.sensitive ? 'Secret' : 'Variable'}</option>)}</select></label>
          <label>GitHub destination<select value={destination} onChange={event => {
            setDestination(event.target.value as typeof destination); setApprove(false); setReplace(false)
          }}><option value="environment">{environmentNames[environment]} environment</option><option value="repository">Repository-wide</option></select></label></div>
        {selection && <><label className="checkbox-field"><input type="checkbox" checked={approve}
          onChange={event => setApprove(event.target.checked)} /> Approve synchronization to {repository} · {destination === 'environment' ? environment : 'repository-wide'}</label>
          <label className="checkbox-field"><input type="checkbox" checked={replace} onChange={event => setReplace(event.target.checked)} />
            Replace an existing value with the same name</label></>}
        <div><Button variant="outline" disabled={!selection || !approve || sync.isPending} onClick={() => sync.mutate()}>Synchronize selected version</Button></div>
      </>}
      {(sync.error || status.error || removeRemote.error) && <Failure error={sync.error ?? status.error ?? removeRemote.error} />}
      {!!status.data?.items.length && <ul>{status.data.items.map(item => <li key={`${item.version_id}/${item.destination}`}>
        <code>{item.name}</code> · {item.kind} · {item.destination} · {item.remote_deleted_at ? `Deleted ${dateLabel(item.remote_deleted_at)}` : `Synchronized ${dateLabel(item.synchronized_at)}`}
        {!item.remote_deleted_at && <Button variant="ghost" size="small" disabled={removeRemote.isPending}
          onClick={() => removeRemote.mutate(item)}>Reconcile delete</Button>}
      </li>)}</ul>}
    </div></section>
}

export function EnvironmentsPanel({ draft, onPublished }: { draft: Draft; onPublished?: (result: Configuration) => void }) {
  const { workspace, user } = useWorkspace()
  const queryClient = useQueryClient()
  const [environment, setEnvironment] = useState<Environment>('development')
  const [edit, setEdit] = useState<EnvEdit>()
  const [history, setHistory] = useState<string>()
  const [remove, setRemove] = useState<Variable>()
  const [bulk, setBulk] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [published, setPublished] = useState<Configuration>()
  const project = projectPath(workspace.id, draft.project_id)
  const base = project + '/environments/' + environment
  const canEdit = !draft.archived_at && (environment === 'production' ? manager(workspace.role) : builder(workspace.role))
  const key = ['variables', workspace.id, draft.project_id, environment]
  const vars = useQuery({
    queryKey: key, enabled: Boolean(draft.repository),
    queryFn: () => request<Variables>(base + '/variables'),
  })
  const githubConnected = draft.repository?.provider === 'github' && draft.repository.connection_status === 'connected'
  const syncPath = `${project}/pipeline/github/variables/${environment}`
  const syncStatus = useQuery({
    queryKey: ['github-variable-sync', syncPath], enabled: Boolean(githubConnected),
    queryFn: () => request<VarSyncResponse>(syncPath),
  })
  const targets = useQuery({
    queryKey: ['delivery-targets', project], enabled: Boolean(githubConnected),
    queryFn: () => request<Items<{ id: string; environment: string }>>(project + '/deployment-targets'),
  })
  const hasProductionTarget = Boolean(targets.data?.items.some(t => t.environment === 'production'))
  const data = vars.data
  const environmentTitle = environmentNames[environment]
  function update(result: Variables) {
    queryClient.setQueryData(key, result)
    void queryClient.invalidateQueries({ queryKey: ['overview', workspace.id] })
  }
  async function publish(skip: boolean) {
    if (!data) return
    setBusy(true)
    setError(undefined)
    try {
      const result = await request<Configuration>(project + '/onboarding/publish', {
        method: 'POST', csrf: user.csrf_token, body: {
          revision: draft.revision, environment, environment_revision: data.revision, skip_variables: skip,
        },
      })
      setPublished(result)
      void queryClient.invalidateQueries({ queryKey: ['onboarding', workspace.id, draft.project_id] })
      void queryClient.invalidateQueries({ queryKey: ['configuration-history', workspace.id, draft.project_id] })
      onPublished?.(result)
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  async function removeVariable() {
    if (!remove || !data) return
    setBusy(true)
    setError(undefined)
    try {
      update(await request<Variables>(`${base}/variables/${encodeURIComponent(remove.name)}/delete`, {
        method: 'POST', csrf: user.csrf_token, body: { revision: data.revision },
      }))
      setRemove(undefined)
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  if (!draft.repository) return <Empty icon={KeyRound} title="Import a repository first" detail="An imported project has separate development, preview, testing, staging, and production environments." />

  return <>
    <div className="environment-toolbar">
      <label>Environment<select aria-label="Environment" value={environment} disabled={busy} onChange={event => {
        setEnvironment(event.target.value as Environment)
        setPublished(undefined)
        setError(undefined)
      }}>
        {Object.entries(environmentNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {data && canEdit && <div className="toolbar-actions">
        <Button variant="outline" onClick={() => setBulk(true)}><Upload size={15} /> Bulk import</Button>
        <Button onClick={() => setEdit({ name: '' })}><Plus size={16} /> Add variable</Button>
      </div>}
    </div>
    {!canEdit && <div className="notice"><ShieldCheck size={16} /><p>{draft.archived_at ? 'Restore this project to edit environment settings.' : environment === 'production'
      ? 'Only workspace owners and administrators can change production variables.' : 'Your workspace role has read access to variables.'}</p></div>}
    {vars.isPending && <Skeleton />}
    {vars.isError && <Failure error={vars.error} retry={() => void vars.refetch()} />}
    {error != null && !remove && <Failure error={error} />}
    {data && githubConnected
      && manager(workspace.role) && !draft.archived_at && <GitHubVariableSync key={environment} project={project}
        repository={draft.repository!.full_name} environment={environment} items={data.items} hasProductionTarget={hasProductionTarget} />}
    {data && <>
      {data.missing_required.length > 0 && <div className="warning-block" role="alert"><CircleAlert size={17} /><div>
        <strong>Configuration required</strong><p>{data.missing_required.join(', ')} {data.missing_required.length === 1 ? 'is' : 'are'} missing in {environmentTitle}.</p>
      </div></div>}
      <section className="panel variable-panel">
        <header className="panel-header"><div><h2>Variables</h2><p>Values are write-only. Settings and version history show metadata.</p></div></header>
        {data.items.length ? <div className="data-scroll">
          <table className="variable-table">
            <thead><tr><th scope="col">Variable</th><th scope="col">Classification</th><th scope="col">Availability</th>
              <th scope="col">Status</th><th scope="col">Actions</th></tr></thead>
            <tbody>{data.items.map(variable => <tr key={variable.id}>
              <th scope="row"><code>{variable.name}</code>{variable.public_exposure && <small className="public-flag">Client exposure</small>}</th>
              <td>{variable.sensitive ? 'Sensitive' : 'Configuration'}<small>{variable.required ? 'Required' : 'Optional'}</small></td>
              <td className="capitalize">{variable.availability}</td>
              <td><span className={variable.configured ? 'tag state-good' : 'tag'}>{variable.deleted ? 'Deleted' : variable.revoked ? 'Revoked' : variable.configured ? 'Configured' : 'Missing'}</span>
                {githubConnected && syncStatus.data?.status_by_variable?.[variable.name] && (
                  <small>GitHub: {syncStatus.data.status_by_variable[variable.name].status.replaceAll('_', ' ')}</small>
                )}</td>
              <td><div className="table-actions">
                <Button variant="ghost" size="small" aria-label={`History for ${variable.name}`} onClick={() => setHistory(variable.name)}><History size={15} /></Button>
                {canEdit && <>
                  <Button variant="outline" size="small" aria-label={`Edit ${variable.name}`} onClick={() => setEdit({ name: variable.name, variable })}>Edit</Button>
                  <Button variant="ghost" size="small" aria-label={`Delete ${variable.name}`}
                    onClick={() => { setError(undefined); setRemove(variable) }}>Delete</Button>
                </>}
              </div></td>
            </tr>)}</tbody>
          </table>
        </div> : <Empty icon={KeyRound} title={`No variables in ${environmentTitle}`} detail="Add a value, import dotenv content, or save this environment without variables." />}
      </section>
      {data.hints.length > 0 && <section className="panel spaced-panel">
        <header className="panel-header"><div><h2>Detected variable names</h2><p>Confirm which references are required for this environment.</p></div></header>
        <ul className="detected-variable-list">{data.hints.map(hint => {
          const variable = data.items.find(item => item.name === hint.name)
          return <li key={hint.name}><div><code>{hint.name}</code>
            <small>{hint.evidence.map(item => `${item.file}:${item.line}`).join(' · ')}</small></div>
            {variable ? <span className="tag">{variable.required ? 'Required' : 'Optional'}</span> :
            canEdit ? <Button variant="outline" size="small" aria-label={`Configure ${hint.name}`}
              onClick={() => setEdit({ name: hint.name })}>Configure</Button> : <span className="tag">Review required</span>}</li>
        })}</ul>
      </section>}
      {published && <p className="success-message environment-success" role="status">
        <Check size={16} /> Saved {environmentNames[published.snapshot.environment]} configuration v{published.number}.
      </p>}
      {canEdit && draft.build && <div className="configuration-action">
        <p className="muted">Save an immutable version for the selected environment.</p>
        {!(data.items.some(item => item.configured || item.required)) && <Button variant="outline" disabled={busy} onClick={() => void publish(true)}>
          Skip variables and save<ArrowRight size={15} /></Button>}
        {data.items.length > 0 && <Button disabled={busy || data.missing_required.length > 0} onClick={() => void publish(false)}>
          {busy ? 'Saving…' : 'Save configuration'}<ArrowRight size={15} /></Button>}
      </div>}
      {edit && <EditVariable key={edit.name} edit={edit} base={base} revision={data.revision} close={() => setEdit(undefined)} onSaved={update} />}
      {bulk && <ImportVariables base={base} close={() => setBulk(false)} onSaved={update} />}
      {history && <VersionHistory name={history} base={base} editable={canEdit} revision={data.revision}
        close={() => setHistory(undefined)} update={update} />}
      {remove && <Modal open onOpenChange={open => { if (!open && !busy) setRemove(undefined) }} title="Delete variable"
        description={`Delete ${remove.name} from ${environmentTitle} and revoke its stored values. Existing configuration history is preserved.`}>
        {error != null && <Failure error={error} />}
        <div className="form-actions"><Button variant="outline" disabled={busy} onClick={() => setRemove(undefined)}>Cancel</Button>
          <Button variant="danger" disabled={busy} onClick={() => void removeVariable()}>{busy ? 'Deleting…' : 'Delete variable'}</Button></div>
      </Modal>}
    </>}
  </>
}

function EditVariable({ edit, base, revision, close, onSaved }: {
  edit: EnvEdit; base: string; revision: number; close: () => void; onSaved: (result: Variables) => void
}) {
  const { user } = useWorkspace()
  const [name, setName] = useState(edit.name)
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const isPublic = frontendExposure(name)
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const data = new FormData(form)
    const value = String(data.get('value'))
    const input = form.elements.namedItem('value')
    if (input instanceof HTMLInputElement) input.value = ''
    setBusy(true)
    setError(undefined)
    try {
      const result = await request<Variables>(base + '/variables/' + encodeURIComponent(name), {
        method: 'PUT', csrf: user.csrf_token, body: {
          revision, name, value: value || null, sensitive: data.get('sensitive') === 'on',
          required: data.get('required') === 'on', availability: data.get('availability'),
          public_ack: data.get('public_ack') === 'on',
        },
      })
      onSaved(result)
      close()
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  return <Modal open onOpenChange={open => { if (!open && !busy) close() }} title={edit.variable ? 'Edit variable' : 'Add environment variable'}
    description="Stored values stay masked. Enter a replacement only when you want a new value.">
    <form className="stack-form" onSubmit={submit}>
      <label>Variable name<input name="name" value={name} readOnly={Boolean(edit.variable)}
        onChange={event => setName(event.target.value)} pattern="[A-Za-z_][A-Za-z0-9_]{0,127}" maxLength={128} required placeholder="DATABASE_URL" /></label>
      <label>Value<input type="password" name="value" autoComplete="off" maxLength={12288}
        placeholder={edit.variable?.configured ? '•••••••• (leave blank to retain)' : 'Leave blank to declare a missing value'} /></label>
      <label>Availability<select name="availability" defaultValue={edit.variable?.availability ?? 'runtime'}>
        <option value="runtime">Runtime</option><option value="build">Build time</option><option value="both">Build time and runtime</option>
      </select></label>
      <div className="check-group">
        <label><input type="checkbox" name="sensitive" defaultChecked={edit.variable?.sensitive ?? !isPublic} /> Sensitive</label>
        <label><input type="checkbox" name="required" defaultChecked={edit.variable?.required ?? false} /> Required in this environment</label>
      </div>
      {isPublic && <div className="warning-block"><CircleAlert size={17} /><div><strong>Client exposure</strong>
        <p>This prefix can expose the value in a browser bundle. Use non-sensitive configuration.</p>
        <label className="check-inline"><input type="checkbox" name="public_ack" /> I confirm this value can be public.</label></div></div>}
      {error != null && <Failure error={error} />}
      <div className="form-actions"><Button type="button" variant="outline" disabled={busy} onClick={close}>Cancel</Button>
        <Button disabled={busy}>{busy ? 'Saving…' : 'Save variable'}</Button></div>
    </form>
  </Modal>
}

function ImportVariables({ base, close, onSaved }: { base: string; close: () => void; onSaved: (result: Variables) => void }) {
  const { user } = useWorkspace()
  const [mode, setMode] = useState<'paste' | 'file'>('paste')
  const [preview, setPreview] = useState<ImportPreview>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const input = new FormData(event.currentTarget)
    if (preview) input.set('revision', String(preview.revision))
    setBusy(true)
    setError(undefined)
    try {
      if (preview) {
        if (input.has('replace')) input.set('replace', 'true')
        if (input.has('public_ack')) input.set('public_ack', 'true')
        const data = await request<Variables>(base + '/variable-import/apply', {
          method: 'POST', csrf: user.csrf_token, body: input,
        })
        onSaved(data)
        close()
      } else {
        setPreview(await request<ImportPreview>(base + '/variable-import/validate', {
          method: 'POST', csrf: user.csrf_token, body: input,
        }))
      }
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  return <Modal open onOpenChange={open => { if (!open && !busy) close() }} title="Import environment variables"
    description="Preview names and collisions before saving values to the selected environment.">
    <div className="provider-switch">
      <Button variant="outline" aria-pressed={mode === 'paste'} disabled={busy} onClick={() => { setMode('paste'); setPreview(undefined) }}>
        <Download size={15} /> Paste dotenv</Button>
      <Button variant="outline" aria-pressed={mode === 'file'} disabled={busy} onClick={() => { setMode('file'); setPreview(undefined) }}>
        <Upload size={15} /> Upload dotenv</Button>
    </div>
    <form className="stack-form connect-form" onSubmit={submit}>
      {mode === 'paste' ? <label key="paste">Dotenv content<textarea name="content" rows={5} autoComplete="off"
        spellCheck={false} placeholder={'PORT=8080\nAPP_MODE=testing'} maxLength={65536} required onChange={() => setPreview(undefined)} /></label> :
        <label key="file">Dotenv file<input name="file" type="file" required onChange={() => setPreview(undefined)} /></label>}
      {preview && <div className="import-preview">
        <ul>{preview.items.map(item => <li key={item.name}><code>{item.name}</code>
          {item.collision && <span className="tag">Existing variable</span>}{item.public_exposure && <small className="public-flag">Client exposure</small>}</li>)}</ul>
        <div className="check-group">
          {preview.items.some(item => item.collision) && <label><input type="checkbox" name="replace" required /> Replace existing variables</label>}
          {preview.items.some(item => item.public_exposure) && <label><input type="checkbox" name="public_ack" required /> Confirm client-exposed values are non-sensitive</label>}
        </div>
      </div>}
      {error != null && <Failure error={error} />}
      <div className="form-actions"><Button type="button" variant="outline" disabled={busy} onClick={close}>Cancel</Button>
        <Button disabled={busy}>{busy ? 'Checking…' : preview ? 'Apply import' : 'Preview import'}</Button></div>
    </form>
  </Modal>
}

function VersionHistory({ name, base, editable, revision, close, update }: {
  name: string; base: string; editable: boolean; revision: number; close: () => void; update: (result: Variables) => void
}) {
  const { user } = useWorkspace()
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const [confirm, setConfirm] = useState<Variable>()
  const path = base + '/variables/' + encodeURIComponent(name) + '/versions'
  const history = useQuery({ queryKey: ['variable-versions', path],
    queryFn: () => request<Items<Variable>>(path) })
  async function revoke() {
    if (!confirm) return
    setBusy(true)
    setError(undefined)
    try {
      const data = await request<Variables>(path + '/' + confirm.version_id + '/revoke', {
        method: 'POST', csrf: user.csrf_token, body: { revision },
      })
      update(data)
      setConfirm(undefined)
      await history.refetch()
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }
  return <Modal open onOpenChange={open => { if (!open && !busy) close() }} title={`Version history for ${name}`}
    description="Review versions and revoke stored values without revealing them.">
    {history.isPending && <Skeleton />}
    {history.isError && <Failure error={history.error} retry={() => void history.refetch()} />}
    {error != null && <Failure error={error} />}
    {history.data && <ol className="history-list">{history.data.items.map(item => <li key={item.version_id}>
      <span><strong>Version {item.version}</strong><small>{dateLabel(item.updated_at)} · {item.availability}</small></span>
      <span className="tag">{item.deleted ? 'Deleted' : item.revoked ? 'Revoked' : item.configured ? 'Configured' : 'Missing'}</span>
      {editable && item.configured && <Button variant="outline" size="small" disabled={busy}
        onClick={() => setConfirm(item)}>Revoke</Button>}
    </li>)}</ol>}
    {confirm && <div className="warning-block"><CircleAlert size={16} /><div><strong>Revoke version {confirm.version}?</strong>
      <p>Any versions that share this value will also be revoked.</p>
      <Button variant="danger" size="small" disabled={busy} onClick={() => void revoke()}>Revoke stored value</Button>
    </div></div>}
  </Modal>
}
