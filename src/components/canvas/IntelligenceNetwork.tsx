import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { Building2, Compass, FileText, Tag } from 'lucide-react'
import { memo, useMemo, useState } from 'react'
import type { Project } from '@/data/types'
import { buildGraph, type GEdge, type GNode, type GraphFilters } from '@/lib/graph'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import type { Selection } from '@/components/inspector/Inspector'
import { StatusDot } from '@/components/inspector/Inspector'
import { categoryDot } from '@/components/shared/intel'

type NData = { g: GNode; dim: boolean; on: boolean; status?: string; conflict?: boolean }
type FlowNode = Node<NData>

const hidden = { opacity: 0, width: 6, height: 6, border: 0, minWidth: 0, minHeight: 0 }

const SourceNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div className={cn('flex h-full items-center gap-2 rounded-md border bg-white px-2 shadow-[0_1px_2px_rgba(16,24,40,0.05)] transition-all', data.on ? 'border-navy-900 ring-2 ring-navy-900/10' : 'border-line-strong')}>
    <Handle type="target" position={Position.Left} id="lt" style={hidden} />
    <Handle type="source" position={Position.Left} id="ls" style={hidden} />
    <span className="inline-flex size-6 shrink-0 items-center justify-center rounded bg-canvas text-ink-500">
      <FileText className="size-3" />
    </span>
    <div className="min-w-0 leading-tight">
      <div className="flex items-center gap-1.5">
        <span className="font-mono text-[10px] font-medium text-ink-500">{data.g.ref}</span>
        <span className="truncate text-[11.5px] font-medium text-ink-800">{data.g.label}</span>
      </div>
      <div className="truncate text-[10px] text-ink-400">{data.g.sub}</div>
    </div>
    <Handle type="source" position={Position.Right} style={hidden} />
  </div>
))

const FindingNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div
    className={cn(
      'relative flex h-full flex-col justify-center overflow-hidden rounded-lg border bg-white pl-3.5 pr-3 shadow-[0_1px_3px_rgba(16,24,40,0.08)] transition-all',
      data.on ? 'border-navy-900 ring-2 ring-navy-900/15' : 'border-line-strong',
    )}
  >
    <span className="absolute inset-y-0 left-0 w-[3px] bg-navy-900" />
    <Handle type="target" position={Position.Left} style={hidden} />
    <div className="flex items-center gap-1.5">
      <span className="font-mono text-[10px] font-semibold text-ink-500">{data.g.ref}</span>
      <span className={cn('size-1.5 rounded-full', categoryDot[data.g.sub as keyof typeof categoryDot])} />
      <span className="text-[10px] text-ink-400">{data.g.sub}</span>
      {data.conflict && <span className="rounded bg-[#FBEEF3] px-1 text-[9px] font-semibold uppercase text-[#9C3A5E]">conflict</span>}
      <span className="ml-auto">
        <StatusDot status={data.status ?? 'pending'} />
      </span>
    </div>
    <div className="mt-0.5 line-clamp-2 text-[11.5px] font-semibold leading-[1.3] text-ink-900">{data.g.label}</div>
    <Handle type="source" position={Position.Right} style={hidden} />
  </div>
))

const ThemeNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div className={cn('flex h-full items-center gap-2 rounded-full border px-3 transition-all', data.on ? 'border-accent-600 bg-accent-100' : 'border-accent-200 bg-accent-50')}>
    <Handle type="target" position={Position.Left} style={hidden} />
    <Tag className="size-3 text-accent-600" />
    <span className="truncate text-[11.5px] font-semibold text-accent-700">{data.g.label}</span>
  </div>
))

const CompetitorNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div className={cn('flex h-full items-center gap-2 rounded-full border bg-white pl-1 pr-3 transition-all', data.on ? 'border-signal-indigo ring-2 ring-signal-indigo/15' : 'border-[#D6DAF7]')}>
    <Handle type="target" position={Position.Left} style={hidden} />
    <span className="inline-flex size-6 items-center justify-center rounded-full bg-signal-indigo text-[9px] font-semibold text-white">{data.g.label.slice(0, 2).toUpperCase()}</span>
    <span className="truncate text-[11.5px] font-semibold text-ink-800">{data.g.label}</span>
  </div>
))

const ImplicationNode = memo(({ data }: NodeProps<FlowNode>) => (
  <div
    className={cn(
      'relative flex h-full flex-col justify-center overflow-hidden rounded-md border bg-[#FFFBF3] pl-3.5 pr-2.5 transition-all',
      data.on ? 'border-signal-amber ring-2 ring-signal-amber/15' : 'border-[#F0DDB4]',
    )}
  >
    <span className="absolute inset-y-0 left-0 w-[3px] bg-signal-amber" />
    <Handle type="target" position={Position.Left} style={hidden} />
    <div className="flex items-center gap-1 text-[9.5px] font-semibold uppercase tracking-wide text-[#8A5D0A]">
      <Compass className="size-2.5" /> {data.g.sub}
    </div>
    <div className="mt-0.5 line-clamp-2 text-[11px] font-medium leading-[1.3] text-ink-800">{data.g.label}</div>
  </div>
))

const HeadingNode = memo(({ data }: NodeProps<FlowNode>) => <div className="flex h-full items-end text-[10px] font-semibold uppercase tracking-[0.1em] text-ink-400">{data.g.label}</div>)

const nodeTypes = { source: SourceNode, finding: FindingNode, theme: ThemeNode, competitor: CompetitorNode, implication: ImplicationNode, heading: HeadingNode }

const edgeStyle = (e: GEdge) => {
  switch (e.kind) {
    case 'evidence':
      return e.stance === 'contradicts'
        ? { stroke: '#C2547A', strokeWidth: 1.6, strokeDasharray: '5 4' }
        : e.stance === 'context'
          ? { stroke: '#A3B0C6', strokeWidth: 1.25, strokeDasharray: '2 3' }
          : { stroke: '#14917F', strokeWidth: 1.6 }
    case 'theme':
      return { stroke: '#93D3C7', strokeWidth: 1.25 }
    case 'competitor':
      return { stroke: '#8E96E3', strokeWidth: 1.25 }
    case 'implication':
      return { stroke: '#D9B262', strokeWidth: 1.25 }
    case 'connection':
      return { stroke: '#4F5BD5', strokeWidth: 1.6 }
    case 'contradiction':
      return { stroke: '#C2547A', strokeWidth: 1.6, strokeDasharray: '5 4' }
  }
}

export function selectionNodeId(s: Selection | null): string | null {
  if (!s) return null
  const prefix: Partial<Record<Selection['kind'], string>> = { finding: 'f', source: 's', theme: 't', competitor: 'c', implication: 'i' }
  const p = prefix[s.kind]
  return p && 'id' in s ? `${p}:${s.id}` : null
}

function selectionEdgeId(s: Selection | null): string | null {
  if (!s) return null
  if (s.kind === 'evidence') return `ev:${s.excerptId}:${s.findingId}`
  if (s.kind === 'connection') return `k:${s.id}`
  if (s.kind === 'contradiction') return `x:${s.id}`
  if (s.kind === 'relation') return s.target === 'theme' ? `th:${s.findingId}` : s.target === 'competitor' ? `co:${s.findingId}:${s.id}` : `im:${s.findingId}:${s.id}`
  return null
}

function edgeToSelection(e: GEdge): Selection {
  switch (e.kind) {
    case 'evidence':
      return { kind: 'evidence', findingId: e.findingId!, excerptId: e.ref }
    case 'connection':
      return { kind: 'connection', id: e.ref }
    case 'contradiction':
      return { kind: 'contradiction', id: e.ref }
    default:
      return { kind: 'relation', findingId: e.findingId!, target: e.kind, id: e.ref }
  }
}

function nodeToSelection(g: GNode): Selection | null {
  if (g.kind === 'heading') return null
  return { kind: g.kind, id: g.ref } as Selection
}

export function IntelligenceNetwork({ project, filters, selection, onSelect }: { project: Project; filters: GraphFilters; selection: Selection | null; onSelect: (s: Selection) => void }) {
  const { verification } = useWorkspace()
  const [hover, setHover] = useState<string | null>(null)
  const graph = useMemo(() => buildGraph(project, filters), [project, filters])

  const conflictFindings = useMemo(() => {
    const ids = new Set(project.contradictions.flatMap((c) => [c.claimA.excerptId, c.claimB.excerptId]))
    return new Set(project.findings.filter((f) => f.evidence.some((e) => e.stance === 'contradicts' && ids.has(e.excerptId))).map((f) => f.id))
  }, [project])

  // Focus = hovered element, else selected element.
  const focus = useMemo(() => {
    const selNode = selectionNodeId(selection)
    const selEdge = selectionEdgeId(selection)
    const key = hover ?? selNode ?? (selEdge ? `edge:${selEdge}` : null)
    if (!key) return null
    const nodes = new Set<string>()
    const edges = new Set<string>()
    if (key.startsWith('edge:')) {
      const e = graph.edges.find((x) => x.id === key.slice(5))
      if (e) {
        edges.add(e.id)
        nodes.add(e.source).add(e.target)
      }
    } else {
      nodes.add(key)
      for (const e of graph.edges)
        if (e.source === key || e.target === key) {
          edges.add(e.id)
          nodes.add(e.source).add(e.target)
        }
    }
    return { nodes, edges, primary: key }
  }, [hover, selection, graph])

  const nodes: FlowNode[] = useMemo(
    () =>
      graph.nodes.map((g) => ({
        id: g.id,
        type: g.kind,
        position: { x: g.x, y: g.y },
        width: g.w,
        height: g.h,
        selectable: g.kind !== 'heading',
        draggable: g.kind !== 'heading',
        style: { width: g.w, height: g.h, opacity: focus && g.kind !== 'heading' && !focus.nodes.has(g.id) ? 0.28 : 1, transition: 'opacity 160ms' },
        data: {
          g,
          dim: false,
          on: focus?.primary === g.id || selectionNodeId(selection) === g.id,
          status: g.kind === 'finding' ? verification(g.ref).status : undefined,
          conflict: g.kind === 'finding' && conflictFindings.has(g.ref),
        },
      })),
    [graph, focus, selection, verification, conflictFindings],
  )

  const leftEdges = graph.edges.filter((e) => e.kind === 'connection' || e.kind === 'contradiction')
  const edges: Edge[] = useMemo(
    () =>
      graph.edges.map((e) => {
        const isLeft = e.kind === 'connection' || e.kind === 'contradiction'
        const active = focus?.edges.has(e.id)
        const base = edgeStyle(e)
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          type: isLeft ? 'smoothstep' : 'default',
          sourceHandle: isLeft ? 'ls' : undefined,
          targetHandle: isLeft ? 'lt' : undefined,
          pathOptions: isLeft ? { offset: 22 + leftEdges.indexOf(e) * 9, borderRadius: 10 } : undefined,
          interactionWidth: 14,
          style: {
            ...base,
            strokeWidth: active ? base.strokeWidth + 1 : base.strokeWidth,
            opacity: focus ? (active ? 1 : 0.1) : isLeft ? 0.85 : 0.6,
            transition: 'opacity 160ms',
          },
          zIndex: active ? 10 : 0,
        } as Edge
      }),
    [graph, focus, leftEdges],
  )

  return (
    <div className="relative h-full w-full">
      <ReactFlow
        key={`${project.id}:${JSON.stringify(filters)}`}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.1, maxZoom: 1.15 }}
        minZoom={0.3}
        maxZoom={2}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => {
          const s = nodeToSelection((n.data as NData).g)
          if (s) onSelect(s)
        }}
        onEdgeClick={(_, e) => {
          const ge = graph.edges.find((x) => x.id === e.id)
          if (ge) onSelect(edgeToSelection(ge))
        }}
        onNodeMouseEnter={(_, n) => n.type !== 'heading' && setHover(n.id)}
        onNodeMouseLeave={() => setHover(null)}
        onEdgeMouseEnter={(_, e) => setHover(`edge:${e.id}`)}
        onEdgeMouseLeave={() => setHover(null)}
        onPaneClick={() => setHover(null)}
      >
        <Background variant={BackgroundVariant.Dots} gap={16} size={1} color="#D7DCE4" />
        <Controls showInteractive={false} position="bottom-right" className="!rounded-md !border !border-line !shadow-panel" />
      </ReactFlow>
      {graph.findingCount === 0 && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
          <div className="rounded-lg border border-line bg-white px-5 py-4 text-center shadow-panel">
            <div className="text-sm font-medium text-ink-800">No findings match these filters</div>
            <div className="mt-0.5 text-xs text-ink-500">Clear a filter to restore the network.</div>
          </div>
        </div>
      )}
    </div>
  )
}

export function NetworkLegend() {
  const node = [
    { label: 'Source', el: <span className="inline-flex size-3.5 items-center justify-center rounded-sm border border-line-strong bg-white"><FileText className="size-2 text-ink-500" /></span> },
    { label: 'Finding', el: <span className="h-3.5 w-3.5 rounded-sm border border-line-strong border-l-[3px] border-l-navy-900 bg-white" /> },
    { label: 'Theme', el: <span className="h-3 w-4 rounded-full border border-accent-200 bg-accent-50" /> },
    { label: 'Competitor', el: <span className="inline-flex size-3.5 items-center justify-center rounded-full bg-signal-indigo"><Building2 className="size-2 text-white" /></span> },
    { label: 'Implication', el: <span className="h-3.5 w-3.5 rounded-sm border border-[#F0DDB4] border-l-[3px] border-l-signal-amber bg-[#FFFBF3]" /> },
  ]
  const edge = [
    { label: 'Supports', s: { stroke: '#14917F' } },
    { label: 'Context', s: { stroke: '#A3B0C6', strokeDasharray: '2 3' } },
    { label: 'Contradicts', s: { stroke: '#C2547A', strokeDasharray: '5 4' } },
    { label: 'Source link', s: { stroke: '#4F5BD5' } },
  ]
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-ink-600">
      {node.map((n) => (
        <span key={n.label} className="inline-flex items-center gap-1.5">
          {n.el}
          {n.label}
        </span>
      ))}
      <span className="h-3 w-px bg-line-strong" />
      {edge.map((e) => (
        <span key={e.label} className="inline-flex items-center gap-1.5">
          <svg width="18" height="6">
            <line x1="0" y1="3" x2="18" y2="3" strokeWidth="1.8" {...e.s} />
          </svg>
          {e.label}
        </span>
      ))}
    </div>
  )
}
