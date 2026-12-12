import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { request, scope, workspaceUrl } from '@/api'
import { useWorkspace } from '@/pages'

export type AiState = 'queued' | 'planning' | 'retrieving_context' | 'invoking_tool' | 'analyzing' |
  'waiting_for_agent' | 'validating_output' | 'completed' | 'failed' | 'cancelled' | 'blocked'
export const finalStates: AiState[] = ['completed', 'failed', 'cancelled', 'blocked']
export const label = (value: string) => value.replaceAll(/[_-]/g, ' ').replace(/^./, letter => letter.toUpperCase())
export interface Usage { input_tokens?: number; output_tokens?: number; charged_tokens?: number; tools?: number }
export interface Section {
  agent: string
  status: 'analyzed' | 'insufficient_evidence'
  problem: string
  observations: { evidence_id: string; fact: string }[]
  hypotheses: { description: string; evidence_ids: string[] }[]
  recommendations: { action: string; evidence_ids: string[]; affected_files: string[]; expected_outcome: string;
    risks: string[]; required_checks: string[]; requires_human_approval: true }[]
  missing_information: string[]
}
export interface Task { agent: string; state: AiState; dependencies: string[]; error: string | null; usage: Usage;
  started_at: string | null; completed_at: string | null; result: Section | null }
export interface Investigation {
  id: string; project_id: string; run_id: string | null; finding_id: string | null; conversation_id: string | null
  trigger: string; state: AiState; model: { provider?: string; model?: string }; error: string | null; usage: Usage
  created_at: string; started_at: string | null; completed_at: string | null; result?: { status: string; sections: Section[] } | null
  question?: string; tasks?: Task[]
}
export interface Evidence { id: string; tool: string; available: boolean;
  source: { kind: string; id: string; run_id?: string } | null; facts: Record<string, string | number | boolean | string[]> }
export interface AgentDefinition { id: string; responsibility: string; tools: string[] }
export interface AiEvent { id: number; kind: string; agent: string | null; created_at: string; payload: Record<string, unknown> }
export interface AiOverview { counts: Record<string, number>; active_agents: number; average_recent_seconds: number | null;
  recent_tokens: number; recent_recommendations: number; enabled: boolean; validation: Record<string, number>;
  definitions: AgentDefinition[]; items: Investigation[] }
export interface Items<T> { items: T[] }
export interface Profile {
  enabled: boolean; provider: string; model: string; endpoint: string; external_evidence: boolean
  connection_mode?: 'same_host' | 'private_network' | 'remote_tunnel'
  temperature?: number; output_tokens: number; context_chars: number; timeout_seconds: number; retries: number; deadline_seconds: number
  investigation_tokens: number; daily_tokens: number; daily_cost_micros: number; tool_limit: number
  input_price_micros_per_million: number; output_price_micros_per_million: number
  automatic: boolean; manual: boolean; agents: string[]; notifications: string; retain_days: number
}
export interface ProfileView { revision: number; catalog_default?: boolean; profile: Profile; has_key: boolean;
  health: { status: string; checked_at?: string; reason?: string; models?: string[]; capabilities?: string[]
    verification?: { adapter_implemented?: boolean; connection_verified?: boolean; model_execution_verified?: boolean } } }
export const aiPath = (workspaceId: string, projectId: string) => scope(workspaceId) + '/projects/' + projectId + '/ai'
export const detailUrl = (workspaceId: string, job: Investigation) => workspaceUrl(workspaceId, `/agents/${job.project_id}/${job.id}`)
export const totalTokens = (usage: Usage) => (usage.input_tokens ?? 0) + (usage.output_tokens ?? 0)

export function useStartInvestigation() {
  const { user, workspace } = useWorkspace()
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ projectId, run_id, finding_id, question, intent, conversation_id }: {
      projectId: string; run_id?: string; finding_id?: string; question?: string;
      intent?: 'manual' | 'assistant' | 'readiness'; conversation_id?: string
    }) => request<Investigation>(aiPath(workspace.id, projectId) + '/investigations',
      { method: 'POST', csrf: user.csrf_token, body: { request_id: crypto.randomUUID(), run_id, finding_id, question,
        intent, conversation_id } }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ['ai'] }) },
  })
}

export function useAiOverview() {
  const { workspace } = useWorkspace()
  return useQuery({ queryKey: ['ai', workspace.id, 'overview'],
    queryFn: () => request<AiOverview>(scope(workspace.id) + '/ai/overview'), refetchInterval: 5500 })
}

export function useInvestigation(projectId: string, id: string) {
  const client = useQueryClient()
  const { workspace } = useWorkspace()
  const path = aiPath(workspace.id, projectId) + '/investigations/' + id
  const key = ['ai', workspace.id, projectId, id]
  const query = useQuery({ queryKey: key, enabled: Boolean(id),
    queryFn: () => request<Investigation>(path), refetchInterval: result =>
      result.state.data && finalStates.includes(result.state.data.state) ? false : 4000 })
  const history = useQuery({ queryKey: [...key, 'events'], enabled: Boolean(query.data),
    queryFn: () => request<Items<AiEvent>>(path + '/events') })
  const evidence = useQuery({ queryKey: [...key, 'evidence'], enabled: Boolean(query.data),
    queryFn: () => request<Items<Evidence>>(path + '/evidence') })
  const [replay, setReplay] = useState<{ id: string; events: AiEvent[] }>({ id: '', events: [] })
  const active = !!query.data && !finalStates.includes(query.data.state)
  useEffect(() => {
    if (!active || !id) return
    const source = new EventSource('/api/v1' + path + '/stream')
    source.onmessage = event => {
      const value = JSON.parse(event.data) as AiEvent
      setReplay(previous => ({ id, events: [...(previous.id === id ? previous.events : []).slice(-299), value] }))
      void client.invalidateQueries({ queryKey: ['ai', workspace.id, projectId, id] })
    }
    source.addEventListener('finished', () => {
      source.close()
      void client.invalidateQueries({ queryKey: ['ai', workspace.id, projectId, id] })
    })
    source.addEventListener('access-revoked', () => {
      source.close()
      void client.resetQueries({ queryKey: ['ai', workspace.id, projectId, id] })
    })
    return () => source.close()
  }, [active, client, id, path, projectId, workspace.id])
  const events = new Map((history.data?.items ?? []).map(event => [event.id, event]))
  if (replay.id === id) replay.events.forEach(event => events.set(event.id, event))
  return { query, evidence, events: [...events.values()].sort((left, right) => left.id - right.id), path }
}
