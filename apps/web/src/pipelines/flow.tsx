import { Background, Controls, Handle, MiniMap, Panel, Position, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react'
import type { Edge, Node, NodeProps } from '@xyflow/react'
import { AlertCircle, Box, CircuitBoard, FlaskConical, GitBranch, LockKeyhole, Maximize, Minimize, Package, ShieldAlert, ShieldCheck, Workflow } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import '@xyflow/react/dist/style.css'
import { elapsed, type Graph, type Stage, type StageRun, type Status, type ValidationIssue } from './types'

const phaseIcons = [GitBranch, Box, FlaskConical, ShieldCheck, LockKeyhole, CircuitBoard, Package, Workflow]
const phases = ['Initialization', 'Build', 'Testing', 'Source security', 'Container security', 'Dynamic security', 'Packaging', 'Deployment']
const positions = [[0, 1], [1, 0], [1, 1], [1, 2], [2, 2], [3, 2], [2, 0], [3, 0]]
export const labels: Record<Status, string> = {
  pending: 'Pending', queued: 'Queued', preparing: 'Preparing', running: 'Running', waiting_for_approval: 'Awaiting approval',
  succeeded: 'Passed', failed: 'Failed', blocked: 'Blocked', canceled: 'Cancelled', skipped: 'Skipped', timed_out: 'Timed out',
}

export interface NodeMetrics {
  tests?: { passed: number; failed: number; skipped: number }
  findings?: number
  artifacts?: number
  progress?: { completed: number; total: number }
}

export function StatusPill({ status, unavailable = false, findings = 0 }: { status: Status; unavailable?: boolean; findings?: number }) {
  if (unavailable) {
    return <span className="pipeline-status" data-status="skipped"><i aria-hidden="true" />Unavailable</span>
  }
  if (findings > 0 && (status === 'succeeded' || status === 'blocked' || status === 'failed')) {
    return <span className="pipeline-status" data-status="findings"><i aria-hidden="true" />Findings detected ({findings})</span>
  }
  return <span className="pipeline-status" data-status={status}><i aria-hidden="true" />{labels[status]}</span>
}

type NodeData = { stage: Stage; run?: StageRun; metrics?: NodeMetrics; errors?: ValidationIssue[] }
type PipelineNode = Node<NodeData, 'pipeline'>
function StageCard({ data, selected }: NodeProps<PipelineNode>) {
  const { stage, run, metrics, errors } = data
  const Icon = phaseIcons[stage.phase - 1]
  const findings = metrics?.findings ?? 0
  const hasErrors = (errors?.length ?? 0) > 0
  const status: Status = run?.status ?? 'pending'
  return <article className="pipeline-node" data-active={selected || undefined} data-status={status}
    data-invalid={hasErrors || undefined} data-findings={findings > 0 || undefined}>
    <Handle type="target" position={Position.Left} />
    <div className="pipeline-node-heading"><span className="node-icon"><Icon size={15} /></span><div className="min-w-0 flex-1">
      <strong>{stage.name}</strong><small>{phases[stage.phase - 1]} · {stage.stage_group || stage.service}</small></div>
      {hasErrors && <span className="node-error-badge" title={errors?.map(e => e.message).join('; ')}><AlertCircle size={14} /></span>}
    </div>
    <p>{stage.description || stage.tools.join(' · ') || stage.reason || stage.stage_kind || 'Configured stage'}</p>
    {(metrics?.tests || (metrics?.artifacts ?? 0) > 0 || findings > 0 || stage.approval || run?.started_at || metrics?.progress) && (
      <div className="pipeline-node-telemetry">
        {metrics?.progress && metrics.progress.total > 0 && (
          <span>{metrics.progress.completed}/{metrics.progress.total} steps</span>
        )}
        {metrics?.tests && <span>{metrics.tests.passed}✓{metrics.tests.failed ? ` ${metrics.tests.failed}✕` : ''}</span>}
        {findings > 0 && <span className="telemetry-warn"><ShieldAlert size={11} /> {findings}</span>}
        {(metrics?.artifacts ?? 0) > 0 && <span>{metrics?.artifacts} artifact{metrics?.artifacts === 1 ? '' : 's'}</span>}
        {stage.approval && <span>Approval</span>}
        {run?.started_at && <span title={new Date(run.started_at).toLocaleString()}>
          {new Date(run.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>}
      </div>
    )}
    {metrics?.progress && metrics.progress.total > 0 && (
      <div className="node-progress" aria-label={`${metrics.progress.completed} of ${metrics.progress.total} steps completed`}>
        <span data-status={status} style={{ width: `${Math.round((metrics.progress.completed / metrics.progress.total) * 100)}%` }} />
      </div>
    )}
    <footer><StatusPill status={status} unavailable={stage.adapter === 'unavailable'} findings={findings} />
      <small>{run ? elapsed(run.started_at, run.completed_at) : stage.optional ? 'Optional' : stage.adapter === 'unavailable' ? 'Later phase' : 'Configured'}</small></footer>
    <Handle type="source" position={Position.Right} />
  </article>
}

const nodeTypes = { pipeline: StageCard }
export const autoPosition = (stage: Stage, index: number) => {
  const [x, y] = positions[stage.phase - 1]
  return { x: x * 270, y: y * 155 + index * 185 }
}

function GraphBody({ graph, runs = [], metricsByStage = {}, validationErrors = [], editable = false, opened, select, change, onDropComponent }: {
  graph: Graph; runs?: StageRun[]; metricsByStage?: Record<string, NodeMetrics>; validationErrors?: ValidationIssue[]
  editable?: boolean; opened?: string; select: (key: string) => void; change?: (graph: Graph) => void
  onDropComponent?: (catalogId: string, position: { x: number; y: number }) => void
}) {
  const [expanded, expand] = useState(false)
  const [measured, setMeasured] = useState<Record<string, { width: number; height: number }>>({})
  const [moving, setMoving] = useState<Record<string, { x: number; y: number }>>({})
  const flow = useReactFlow()
  const canvas = useRef<HTMLDivElement>(null)
  const { fitView } = flow
  const fittedWidth = useRef<number | undefined>(undefined)
  useEffect(() => {
    const element = canvas.current
    if (!element) return
    let frame = 0
    const observer = new ResizeObserver(() => {
      const width = element.clientWidth
      if (width === fittedWidth.current) return
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => {
        fittedWidth.current = width
        void fitView({ duration: 180, padding: .12, maxZoom: 1 })
      })
    })
    observer.observe(element)
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [fitView])
  const grouped = new Map<number, number>()
  const byKey = new Map(runs.map(run => [run.key, run]))
  const errorsByNode = new Map<string, ValidationIssue[]>()
  for (const issue of validationErrors) {
    if (issue.stage_id) errorsByNode.set(issue.stage_id, [...(errorsByNode.get(issue.stage_id) ?? []), issue])
  }
  const nodes: PipelineNode[] = graph.stages.map(stage => {
    const number = grouped.get(stage.phase) ?? 0
    grouped.set(stage.phase, number + 1)
    const run = byKey.get(stage.id)
    return { id: stage.id, type: 'pipeline', data: {
      stage, run, metrics: (run && metricsByStage[run.id]) ?? metricsByStage[stage.id], errors: errorsByNode.get(stage.id),
    }, selected: opened === stage.id,
      initialWidth: 242, initialHeight: 132, measured: measured[stage.id],
      position: moving[stage.id] ?? stage.position ?? autoPosition(stage, number) }
  })
  const edges: Edge[] = graph.stages.flatMap(stage => stage.dependencies.map(source => ({
    source, target: stage.id, id: `${source}-${stage.id}`, type: 'smoothstep',
    animated: byKey.get(stage.id)?.status === 'running',
    deletable: editable && stage.optional,
    style: { strokeWidth: 1.75, stroke: byKey.get(stage.id)?.status === 'running' ? 'var(--primary)' : 'var(--pipeline-edge)' },
  })))
  function resetLayout() {
    setMoving({})
    if (editable && change) change({ stages: graph.stages.map(stage => ({ ...stage, position: null })) })
    requestAnimationFrame(() => void flow.fitView({ duration: 180, padding: .12, maxZoom: 1 }))
  }
  return <div ref={canvas} className={expanded ? 'pipeline-canvas pipeline-expanded' : 'pipeline-canvas'}
    onDragOver={event => {
      if (!editable || !onDropComponent) return
      event.preventDefault()
      event.dataTransfer.dropEffect = 'copy'
    }}
    onDrop={event => {
      if (!editable || !onDropComponent) return
      const catalogId = event.dataTransfer.getData('application/x-devsecops-stage')
      if (!catalogId) return
      event.preventDefault()
      const position = flow.screenToFlowPosition({ x: event.clientX, y: event.clientY })
      onDropComponent(catalogId, position)
    }}>
    <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} nodesDraggable={editable} nodesConnectable={editable}
      onNodeClick={(_, node) => select(node.id)}
      onNodesChange={changes => {
        const updates = Object.fromEntries(changes.toArray().flatMap(update =>
          update.type === 'position' && update.position ? [[update.id, update.position]] : []))
        if (Object.keys(updates).length) setMoving(current => ({ ...current, ...updates }))
        const sizes = changes.toArray().flatMap(update => update.type === 'dimensions' && update.dimensions
          ? [[update.id, update.dimensions] as const] : [])
        if (sizes.length) setMeasured(current => sizes.every(([id, size]) =>
          current[id]?.width === size.width && current[id]?.height === size.height)
          ? current : { ...current, ...Object.fromEntries(sizes) })
      }}
      onNodeDragStop={(_, node) => change?.({ stages: graph.stages.map(stage => stage.id === node.id
        ? { ...stage, position: node.position } : stage) })}
      onEdgesDelete={deleted => {
        if (!editable || !change) return
        const byTarget = new Map<string, Set<string>>()
        for (const edge of deleted) {
          byTarget.set(edge.target, new Set([...(byTarget.get(edge.target) ?? []), edge.source]))
        }
        change({ stages: graph.stages.map(stage => byTarget.has(stage.id)
          ? { ...stage, dependencies: stage.dependencies.filter(d => !byTarget.get(stage.id)?.has(d)) } : stage) })
      }}
      onConnect={({ source, target }) => {
        if (source === target || !source || !target) return
        change?.({ stages: graph.stages.map(stage => stage.id === target
          ? { ...stage, dependencies: [...new Set([...stage.dependencies, source])] } : stage) })
      }}
      fitView fitViewOptions={{ padding: .12, maxZoom: 1, duration: 150 }} minZoom={.17} maxZoom={2.2}
      proOptions={{ hideAttribution: true }} aria-label="Pipeline dependency graph">
      <Background gap={18} color="var(--pipeline-grid)" />
      <Controls showInteractive={false} position="bottom-left" />
      <MiniMap position="bottom-right" pannable zoomable nodeColor="var(--pipeline-edge)" style={{ width: 120, height: 80 }} />
      <Panel position="top-right"><div className="graph-controls">
        <button type="button" onClick={() => void flow.fitView({ duration: 180, padding: .12, maxZoom: 1 })}>Fit view</button>
        {editable && <button type="button" onClick={resetLayout}>Auto layout</button>}
        <button type="button" aria-label={expanded ? 'Exit full screen' : 'Full screen'} onClick={() => expand(!expanded)}>
          {expanded ? <Minimize size={16} /> : <Maximize size={16} />}</button>
      </div></Panel>
    </ReactFlow>
  </div>
}

export function PipelineFlow(props: Parameters<typeof GraphBody>[0]) {
  return <ReactFlowProvider><GraphBody {...props} /></ReactFlowProvider>
}
