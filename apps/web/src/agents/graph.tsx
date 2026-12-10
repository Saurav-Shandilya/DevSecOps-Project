import { Background, Controls, MiniMap, Position, ReactFlow, ReactFlowProvider, useNodesInitialized,
  useReactFlow } from '@xyflow/react'
import type { Edge, Node } from '@xyflow/react'
import { Bot, Database, Frame, Maximize, Minimize, ShieldCheck } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { label, type AiEvent, type Task } from './data'
import '@xyflow/react/dist/style.css'

function Graph({ tasks, events, pick, finished }: { tasks: Task[]; events: AiEvent[]; finished: boolean; pick: (name: string) => void }) {
  const [expanded, setExpanded] = useState(false)
  const { fitView } = useReactFlow()
  const initialized = useNodesInitialized()
  const recent = events.at(-1)
  useEffect(() => {
    if (!initialized) return
    const next = requestAnimationFrame(() => void fitView({ padding: .24, maxZoom: 1 }))
    return () => cancelAnimationFrame(next)
  }, [expanded, fitView, initialized, tasks.length])
  const nodes: Node[] = [{
    id: 'orchestrator', data: { label: <><Bot size={17} /> Orchestrator</> }, position: { x: 0, y: 115 }, type: 'input',
    className: 'ai-flow-node ai-flow-root', sourcePosition: Position.Right,
  }]
  const edges: Edge[] = []
  const columns = new Map<string, number>()
  const rows = new Map<number, number>()
  function level(task: Task): number {
    if (columns.has(task.agent)) return columns.get(task.agent)!
    const depth = task.dependencies.length ? 1 + Math.max(...task.dependencies.map(dep => {
      const parent = tasks.find(item => item.agent === dep)
      return parent ? level(parent) : 0
    })) : 1
    columns.set(task.agent, depth)
    return depth
  }
  for (const task of tasks) {
    const depth = level(task)
    const columnRow = rows.get(depth) ?? 0
    rows.set(depth, columnRow + 1)
    nodes.push({ id: task.agent, data: { label: <div><strong>{label(task.agent)}</strong><small>{label(task.state)}</small></div> },
      className: 'ai-flow-node', position: { x: depth * 215, y: 40 + columnRow * 94 },
      sourcePosition: Position.Right, targetPosition: Position.Left })
    for (const source of task.dependencies.length ? task.dependencies : ['orchestrator']) {
      const handoff = events.some(event => event.kind === 'agent.handoff' && event.agent === task.agent &&
        Array.isArray(event.payload.from_agents) && event.payload.from_agents.includes(source))
      const activated = source === 'orchestrator' ? events.some(event => event.agent === task.agent) : handoff
      edges.push({ id: source + ':' + task.agent, source, target: task.agent, type: 'smoothstep',
        animated: !finished && activated && recent?.agent === task.agent,
        style: { stroke: activated ? 'var(--primary)' : 'var(--secondary)', strokeWidth: activated ? 2 : 1 } })
    }
  }
  const memory = events.some(event => event.kind === 'tool.completed' && event.payload.tool === 'search_memory')
  const validations = events.filter(event => event.kind.startsWith('validation.')).length
  nodes.push({ id: 'memory', type: 'output', className: 'ai-flow-node ai-flow-support', position: { x: 215, y: 256 },
    data: { label: <><Database size={15} /> Shared memory{memory ? ' accessed' : ''}</> } },
  { id: 'validation', type: 'output', className: 'ai-flow-node ai-flow-support', position: { x: 440, y: 256 },
    data: { label: <><ShieldCheck size={15} /> {validations ? `${validations} validations` : 'Evidence validation'}</> } })
  for (const source of tasks) {
    if (events.some(item => item.agent === source.agent && item.payload.tool === 'search_memory' && item.kind === 'tool.completed'))
      edges.push({ id: source.agent + ':memory', source: source.agent, target: 'memory', type: 'smoothstep' })
    if (events.some(item => item.agent === source.agent && item.kind.startsWith('validation.')))
      edges.push({ id: source.agent + ':validation', source: source.agent, target: 'validation', type: 'smoothstep' })
  }
  return <div className={expanded ? 'ai-graph ai-graph-expanded' : 'ai-graph'} aria-label="Investigation orchestration graph">
    <div className="ai-graph-actions"><Button size="small" variant="outline" onClick={() => void fitView({ padding: .24, maxZoom: 1 })}>
      <Frame size={15} /> Auto layout</Button>
      <Button size="small" variant="outline" onClick={() => setExpanded(!expanded)}>
        {expanded ? <Minimize size={15} /> : <Maximize size={15} />}{expanded ? 'Exit fullscreen' : 'Fullscreen'}</Button></div>
    <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: .24, maxZoom: 1 }} minZoom={.25} maxZoom={2.5} nodesDraggable={false}
      nodesConnectable={false} onNodeClick={(_, node) => pick(node.id)} proOptions={{ hideAttribution: true }}
      aria-label="Investigation task graph">
      <Background gap={22} /><Controls showInteractive={false} /><MiniMap pannable zoomable />
    </ReactFlow>
  </div>
}

export function AgentGraph(props: Parameters<typeof Graph>[0]) {
  return <ReactFlowProvider><Graph {...props} /></ReactFlowProvider>
}
