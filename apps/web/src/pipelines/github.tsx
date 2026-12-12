import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, GitPullRequest } from 'lucide-react'
import { useState } from 'react'
import { manager, request } from '@/api'
import { Failure } from '@/components/shared'
import { Button } from '@/components/ui/button'
import { useWorkspace } from '@/pages'
import { environmentNames, type Environment, type Items } from '@/repositories/types'

export interface WorkflowReview {
  id: string; path: string; branch: string; base_commit: string; base_blob: string | null; digest: string
  pipeline_version_id: string; text?: string; diff?: string | null; review_url?: string | null
  runner: { kind: 'github-hosted' | 'self-hosted'; group: string | null }
  unavailable: Record<string, string>; sync: { status: 'review' | 'merge_required' | 'installed'; url?: string }
}

const syncLabels: Record<WorkflowReview['sync']['status'], string> = {
  review: 'Workflow synchronization pending',
  merge_required: 'Pull request awaiting merge',
  installed: 'Workflow ready',
}

export function useGitHubWorkflows(base: string, enabled: boolean) {
  return useQuery({ queryKey: ['github-workflows', base], enabled,
    queryFn: () => request<Items<WorkflowReview>>(base + '/pipeline/github/workflows') })
}

export function GitHubWorkflowReview({ base, versionId }: { base: string; versionId?: string }) {
  const { user, workspace } = useWorkspace()
  const client = useQueryClient()
  const [runner, setRunner] = useState<WorkflowReview['runner']['kind']>('github-hosted')
  const [group, setGroup] = useState('')
  const [environment, setEnvironment] = useState<Environment>('testing')
  const [targetId, setTargetId] = useState('')
  const [snykEnabled, setSnykEnabled] = useState(false)
  const [review, setReview] = useState<WorkflowReview>()
  const [confirmed, setConfirmed] = useState(false)
  const [replace, setReplace] = useState(false)
  const path = base + '/pipeline/github/workflows'
  const versions = useGitHubWorkflows(base, true)
  const targets = useQuery({
    queryKey: ['delivery-targets', base],
    queryFn: () => request<Items<{ id: string; name: string; environment: Environment; provider: string }>>(base + '/deployment-targets'),
  })
  const prepare = useMutation({ mutationFn: () => request<WorkflowReview>(path, { method: 'POST', csrf: user.csrf_token,
    body: {
      pipeline_version_id: versionId,
      runner: { kind: runner, group: runner === 'self-hosted' ? group : null },
      environment,
      target_id: targetId || null,
      snyk_enabled: snykEnabled,
    } }),
  onSuccess: item => { setReview(item); setConfirmed(false); setReplace(false); void versions.refetch() } })
  const synchronize = useMutation({ mutationFn: () => request<WorkflowReview>(`${path}/${review?.id}/synchronize`, {
    method: 'POST', csrf: user.csrf_token, body: { digest: review?.digest, replace_existing: replace },
  }), onSuccess: item => { setReview(current => ({ ...current, ...item })); void client.invalidateQueries({ queryKey: ['github-workflows', base] }) } })
  const open = useMutation({ mutationFn: (id: string) => request<WorkflowReview>(`${path}/${id}`),
    onSuccess: item => { setReview(item); setConfirmed(false); setReplace(false) } })
  function download() {
    if (!review?.text) return
    const url = URL.createObjectURL(new Blob([review.text], { type: 'text/yaml' }))
    const link = Object.assign(document.createElement('a'), { href: url, download: 'devsecops.yml' })
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  const allowed = manager(workspace.role)
  const latestSync = review?.sync.status ?? versions.data?.items[0]?.sync.status
  return <section className="panel"><header className="panel-header"><div><h2>Managed GitHub workflow</h2>
    <p>Review the workflow GitHub Actions will run. Runner usage follows your GitHub plan.</p></div>
    {latestSync && <span className={latestSync === 'installed' ? 'tag state-good' : 'tag'}>{syncLabels[latestSync]}</span>}</header>
    <div className="panel-form pipeline-stack">
      {allowed && <><div className="form-grid"><label>Runner<select value={runner} onChange={event => setRunner(event.target.value as typeof runner)}>
        <option value="github-hosted">GitHub-hosted Linux</option><option value="self-hosted">Self-hosted Linux</option>
      </select></label>{runner === 'self-hosted' && <label>Dedicated runner group<input value={group}
        onChange={event => setGroup(event.target.value)} maxLength={80} /></label>}
        <label>Target environment<select value={environment} onChange={event => { setEnvironment(event.target.value as Environment); setTargetId('') }}>
          {Object.entries(environmentNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        <label>Deployment authorization target<select value={targetId} onChange={event => setTargetId(event.target.value)}>
          <option value="">No deployment job (CI/Security only)</option>
          {(targets.data?.items ?? []).filter(item => item.environment === environment).map(item =>
            <option key={item.id} value={item.id}>{item.name} ({item.provider})</option>)}
        </select></label></div>
      <label className="checkbox-field"><input type="checkbox" checked={snykEnabled}
        onChange={event => setSnykEnabled(event.target.checked)} /> Include optional Snyk scan (requires synced SNYK_TOKEN secret)</label>
      <div><Button onClick={() => prepare.mutate()} disabled={!versionId || prepare.isPending || runner === 'self-hosted' && !group}>
        {prepare.isPending ? 'Generating and linting…' : 'Generate workflow for review'}</Button></div></>}
      {versions.data?.items.length ? <label>Workflow history<select value={review?.id ?? ''} onChange={event => open.mutate(event.target.value)}>
        <option value="" disabled>Select a workflow revision</option>{versions.data.items.map(item => <option value={item.id} key={item.id}>
          {item.branch} · {item.digest.slice(0, 12)} · {syncLabels[item.sync.status]}</option>)}</select></label> : null}
      {(prepare.error || synchronize.error || versions.error || open.error) && <Failure error={prepare.error ?? synchronize.error ?? versions.error ?? open.error} />}
      {review && <><div className="pipeline-filters"><code>{review.path}</code><code>{review.digest.slice(0, 12)}</code>
        <span className="tag">{syncLabels[review.sync.status]}</span>
        <Button variant="outline" size="small" onClick={download}><Download size={15} /> Download YAML</Button>
        {review.review_url && <a className="section-link" href={review.review_url} target="_blank" rel="noreferrer">Open existing workflow</a>}</div>
        {review.diff != null && <details open><summary>Workflow changes</summary><pre className="monospace-input">{review.diff || 'Workflow is identical.'}</pre></details>}
        <details open={review.diff == null}><summary>Generated YAML</summary><pre className="monospace-input">{review.text}</pre></details>
        {!!Object.keys(review.unavailable).length && <details><summary>Unavailable stages</summary><ul>
          {Object.entries(review.unavailable).map(([stage, reason]) => <li key={stage}><strong>{stage}</strong> {reason}</li>)}
        </ul></details>}
        {review.sync.status === 'merge_required' && <p className="pipeline-pending">Pull request awaiting merge: merge the workflow pull request in GitHub before dispatch, then refresh repository detection at the branch head.</p>}
        {review.sync.status === 'installed' && <p role="status">Workflow ready: the reviewed workflow matches the target branch.</p>}
        {review.sync.url && <a className="section-link" href={review.sync.url} target="_blank" rel="noreferrer"><GitPullRequest size={15} /> Review pull request</a>}
        {allowed && review.sync.status === 'review' && <>
          <label className="checkbox-field"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />
            I approve this exact workflow revision for {review.branch}.</label>
          {review.base_blob && review.diff !== '' && <label className="checkbox-field"><input type="checkbox" checked={replace}
            onChange={event => setReplace(event.target.checked)} /> I approve replacing the existing workflow file through a pull request.</label>}
          <div><Button onClick={() => synchronize.mutate()} disabled={!confirmed || synchronize.isPending || !!review.base_blob && review.diff !== '' && !replace}>
            Approve and synchronize</Button></div>
        </>}
      </>}
    </div>
  </section>
}
