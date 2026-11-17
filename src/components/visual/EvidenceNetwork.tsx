// Evidence relationship network: analysed documents → findings → research themes, drawn in three columns so it stays
// readable. Links are only recorded relationships (a verified quotation from a document for a finding, with its stance,
// and the finding's theme); nothing is linked by similarity. Plain React + SVG, so it needs no graph library.
import { RotateCcw } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import type { Finding, FindingCategory, VerificationStatus } from '@/data/types'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import type { Selection } from '@/components/inspector/Inspector'
import { FloatTip } from '@/components/charts/evidence'
import { byPriority, evidenceNetwork, neighbourhood, reviewLabel, type NetEdge, type NetNode } from '@/lib/visual'
import { reviewColor } from './blocks'

const EDGE: Record<NetEdge['kind'], { stroke: string; dash?: string; width: number; label: string }> = {
  supports: { stroke: '#14917F', width: 1.75, label: 'Supporting quotation' },
  contradicts: { stroke: '#C2547A', dash: '6 4', width: 1.75, label: 'Verified conflicting quotation' },
  context: { stroke: '#9CA3AF', dash: '2 3', width: 1.5, label: 'Context quotation' },
  theme: { stroke: '#CBD2DC', width: 1, label: 'Finding belongs to theme' },
}

const FR = 46 // finding row pitch
const DR = 42 // minimum document spacing
const FH = 38
const DH = 34
const TH = 28
const PAD = 14 // plus 16px for the column labels at the top
const MIN_W = 680
const MAX_DOCS = 14

type StatusFilter = 'active' | VerificationStatus

export function EvidenceNetwork({
  findings: all,
  onSelect,
  excluded,
  limit = 10,
  footer,
}: {
  findings: Finding[]
  onSelect: (s: Selection) => void
  /** Evidence Stress Test: documents set aside in the scenario are dimmed with their links. */
  excluded?: Set<string>
  limit?: number
  footer?: ReactNode
}) {
  const { project, verification } = useWorkspace()
  const { excerptById } = indexProject(project)
  const [theme, setTheme] = useState<FindingCategory | 'all'>('all')
  const [status, setStatus] = useState<StatusFilter>('active')
  const [showAll, setShowAll] = useState(false)
  const [picked, setPicked] = useState<string | null>(null)
  const [tip, setTip] = useState<{ edge: NetEdge; at: { x: number; y: number } } | null>(null)
  const wrap = useRef<HTMLDivElement>(null)
  const [W, setW] = useState(900)

  useLayoutEffect(() => {
    const el = wrap.current
    if (!el) return
    const ro = new ResizeObserver(() => setW(Math.max(MIN_W, el.clientWidth)))
    ro.observe(el)
    setW(Math.max(MIN_W, el.clientWidth))
    return () => ro.disconnect()
  }, [])
  useEffect(() => setPicked(null), [project.id])

  const st = (f: Finding) => verification(f.id).status
  const themesAll = useMemo(() => Array.from(new Set(all.map((f) => f.category))), [all])
  const filtered = byPriority(all).filter((f) => (theme === 'all' || f.category === theme) && (status === 'active' ? st(f) !== 'rejected' : st(f) === status))
  const visible = showAll ? filtered : filtered.slice(0, limit)
  const net = evidenceNetwork(project, visible)

  // Layout: findings grouped by theme (themes in priority order), each theme beside its findings, documents placed
  // at the average height of the findings they are linked to, so lines stay short and rarely cross.
  const layout = useMemo(() => {
    const order: FindingCategory[] = []
    visible.forEach((f) => !order.includes(f.category) && order.push(f.category))
    const fs = order.flatMap((t) => visible.filter((f) => f.category === t))
    const fy = new Map(fs.map((f, i) => [`f:${f.id}`, PAD + 16 + i * FR + FR / 2]))
    const ty = new Map(order.map((t) => [`t:${t}`, avg(fs.filter((f) => f.category === t).map((f) => fy.get(`f:${f.id}`)!))]))
    const linked = (d: NetNode) => net.edges.filter((e) => e.from === d.id).map((e) => fy.get(e.to)!)
    let docs = net.docs.map((d) => ({ d, ys: linked(d) }))
    // Large collections hide documents with no link to the findings shown; a document set aside in a scenario always stays visible.
    const hiddenDocs = docs.length > MAX_DOCS ? docs.filter((x) => x.ys.length === 0 && !excluded?.has(x.d.ref)).map((x) => x.d.ref) : []
    if (hiddenDocs.length) docs = docs.filter((x) => !hiddenDocs.includes(x.d.ref))
    const fH = fs.length * FR + 2 * PAD + 16
    const H = Math.max(fH, docs.length * DR + 2 * PAD + 16, order.length * (TH + 10) + 2 * PAD + 16, 160)
    // Linked documents in the order of their findings' average height, unlinked ones last, spread evenly down the column.
    const sorted = docs.map((x) => ({ ...x, want: x.ys.length ? avg(x.ys) : Infinity })).sort((a, b) => a.want - b.want)
    const step = sorted.length ? (H - 2 * PAD - 16) / sorted.length : 0
    const ys = sorted.map((_, i) => PAD + 16 + (i + 0.5) * step)
    const dy = new Map(sorted.map((x, i) => [x.d.id, ys[i]]))
    return { fs, order, fy, ty, dy, docs: sorted.map((x) => x.d), H, hiddenDocs }
  }, [visible.map((f) => f.id).join(','), net.edges.length, project, excluded]) // eslint-disable-line react-hooks/exhaustive-deps

  const docW = clamp(W * 0.25, 150, 230)
  const themeW = clamp(W * 0.17, 112, 160)
  const findW = clamp(W * 0.36, 220, 360)
  const gap = (W - docW - findW - themeW) / 2
  const X = { doc: 0, find: docW + gap, theme: docW + gap + findW + gap }
  const yOf = (id: string) => (id.startsWith('f:') ? layout.fy.get(id) : id.startsWith('t:') ? layout.ty.get(id) : layout.dy.get(id))
  const edges = net.edges.filter((e) => yOf(e.from) !== undefined && yOf(e.to) !== undefined)
  const focus = picked ? neighbourhood(edges, picked) : null
  const isOff = (docId?: string) => !!docId && !!excluded?.has(docId)

  const path = (e: NetEdge) => {
    const a = yOf(e.from)!
    const b = yOf(e.to)!
    // Two stances between the same document and finding are drawn side by side.
    const twin = e.kind !== 'theme' && edges.some((o) => o !== e && o.from === e.from && o.to === e.to)
    const off = twin ? (e.kind === 'supports' ? -3 : 3) : 0
    const [x1, x2] = e.kind === 'theme' ? [X.find + findW, X.theme] : [X.doc + docW, X.find]
    const m = (x2 - x1) / 2
    return `M${x1},${a + off} C${x1 + m},${a + off} ${x2 - m},${b + off} ${x2},${b + off}`
  }

  const reset = () => {
    setTheme('all')
    setStatus('active')
    setShowAll(false)
    setPicked(null)
  }
  const pickedNode = picked ? [...net.docs, ...net.findings, ...net.themes].find((n) => n.id === picked) : null
  const pickedEdges = picked ? edges.filter((e) => e.from === picked || e.to === picked) : []
  const quote = (id: string) => {
    const ex = excerptById.get(id)
    const t = ex?.highlight || ex?.text || ''
    return t.length > 180 ? `${t.slice(0, 180)}…` : t
  }
  const openEdge = (e: NetEdge) => (e.kind === 'theme' ? onSelect({ kind: 'theme', id: e.to.slice(2) }) : onSelect({ kind: 'evidence', findingId: e.findingId, excerptId: e.excerptIds[0] }))
  const edgeText = (e: NetEdge) =>
    e.kind === 'theme' ? `${e.findingId} belongs to the theme ${e.to.slice(2)}` : `${e.docId} → ${e.findingId}: ${e.excerptIds.length} ${EDGE[e.kind].label.toLowerCase()}${e.excerptIds.length === 1 ? '' : 's'}`

  return (
    <div data-chart="evidence-network">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <label className="flex items-center gap-1.5 text-ink-600">
          Theme
          <select value={theme} onChange={(e) => { setTheme(e.target.value as FindingCategory | 'all'); setPicked(null) }} className="h-7 rounded-md border border-line bg-white px-2 text-xs text-ink-800" data-net-theme>
            <option value="all">All themes</option>
            {themesAll.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-1.5 text-ink-600">
          Analyst review
          <select value={status} onChange={(e) => { setStatus(e.target.value as StatusFilter); setPicked(null) }} className="h-7 rounded-md border border-line bg-white px-2 text-xs text-ink-800" data-net-status>
            <option value="active">All except rejected</option>
            <option value="pending">Not reviewed</option>
            <option value="verified">Verified</option>
            <option value="flagged">Flagged</option>
            <option value="rejected">Rejected</option>
          </select>
        </label>
        {filtered.length > limit && (
          <button type="button" onClick={() => setShowAll(!showAll)} className="h-7 rounded-md border border-line bg-white px-2.5 font-medium text-ink-700 hover:border-line-strong" data-net-all>
            {showAll ? `Show top ${limit}` : `Show all ${filtered.length} findings`}
          </button>
        )}
        <button type="button" onClick={reset} className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-ink-500 hover:bg-canvas hover:text-ink-800" data-net-reset>
          <RotateCcw className="size-3.5" /> Reset
        </button>
        <span className="ml-auto text-[11px] text-ink-500" data-net-count>
          {visible.length} of {filtered.length} finding{filtered.length === 1 ? '' : 's'}
          {!showAll && filtered.length > limit ? ', highest priority first' : ''} · {layout.docs.length} document{layout.docs.length === 1 ? '' : 's'}
        </span>
      </div>

      <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink-600" aria-label="Legend">
        {(['supports', 'contradicts', 'context', 'theme'] as const).map((k) => (
          <span key={k} className="flex items-center gap-1.5">
            <svg width="22" height="8" aria-hidden>
              <line x1="1" y1="4" x2="21" y2="4" stroke={EDGE[k].stroke} strokeWidth={k === 'theme' ? 1.5 : 2} strokeDasharray={EDGE[k].dash} />
            </svg>
            {EDGE[k].label}
          </span>
        ))}
        {excluded && excluded.size > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="inline-block h-3 w-5 rounded-sm border border-dashed border-ink-300" style={{ background: 'repeating-linear-gradient(135deg,#EEF0F3 0 3px,#fff 3px 6px)' }} /> Set aside in scenario
          </span>
        )}
      </div>

      {visible.length === 0 ? (
        <p className="mt-4 rounded-md border border-dashed border-line-strong bg-canvas/60 px-4 py-6 text-center text-sm text-ink-500">No finding matches these filters.</p>
      ) : (
        <div ref={wrap} className="scroll-thin mt-3 overflow-x-auto rounded-md border border-line bg-[#FBFCFD]" onMouseLeave={() => setTip(null)}>
          <div className="relative" style={{ width: W, height: layout.H }} onClick={(e) => e.target === e.currentTarget && setPicked(null)}>
            <div className="pointer-events-none absolute left-0 right-0 top-0 flex text-[10px] font-semibold uppercase tracking-[0.08em] text-ink-400">
              <span style={{ position: 'absolute', left: X.doc + 6, top: 2 }}>Documents</span>
              <span style={{ position: 'absolute', left: X.find + 6, top: 2 }}>Findings</span>
              <span style={{ position: 'absolute', left: X.theme + 6, top: 2 }}>Themes</span>
            </div>
            <svg width={W} height={layout.H} className="absolute inset-0" role="img" aria-label="Recorded links between documents, findings and themes">
              {edges.map((e) => {
                const s = EDGE[e.kind]
                const off = isOff(e.docId)
                const dim = (focus && !focus.links.has(e.id)) || off
                return (
                  <g key={e.id} data-edge={e.id} data-edge-kind={e.kind} data-edge-off={off ? '1' : undefined}>
                    <path d={path(e)} fill="none" stroke={off ? '#C9CFD8' : s.stroke} strokeWidth={focus?.links.has(e.id) ? s.width + 0.75 : s.width} strokeDasharray={off ? '3 4' : s.dash} opacity={dim ? 0.14 : 0.9} />
                    <path
                      d={path(e)}
                      fill="none"
                      stroke="transparent"
                      strokeWidth={12}
                      className="cursor-pointer"
                      onMouseMove={(ev) => setTip({ edge: e, at: { x: ev.clientX, y: ev.clientY } })}
                      onMouseLeave={() => setTip(null)}
                      onClick={() => openEdge(e)}
                    />
                  </g>
                )
              })}
            </svg>

            {layout.docs.map((d) => {
              const y = layout.dy.get(d.id)!
              const off = isOff(d.ref)
              const linked = edges.some((e) => e.from === d.id)
              return (
                <NodeButton key={d.id} node={d} x={X.doc} y={y - DH / 2} w={docW} h={DH} picked={picked} focus={focus?.nodes} onPick={setPicked} off={off} faint={!linked}>
                  <span className={cn('font-mono text-[11px] font-semibold', off ? 'text-ink-400 line-through' : 'text-ink-900')}>{d.ref}</span>
                  <span className={cn('min-w-0 truncate text-[11.5px]', off ? 'text-ink-400' : 'text-ink-700')}>{linked ? d.label : `${d.label} · no recorded link`}</span>
                </NodeButton>
              )
            })}
            {layout.fs.map((f) => {
              const id = `f:${f.id}`
              const y = layout.fy.get(id)!
              const s = st(f)
              return (
                <NodeButton key={id} node={{ id, kind: 'finding', ref: f.id, label: f.title }} x={X.find} y={y - FH / 2} w={findW} h={FH} picked={picked} focus={focus?.nodes} onPick={setPicked} strong>
                  <span className="size-2 shrink-0 rounded-full" style={{ background: reviewColor[s], boxShadow: s === 'pending' ? 'inset 0 0 0 1px #9CA3AF' : undefined }} title={reviewLabel[s]} aria-label={reviewLabel[s]} />
                  <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
                  <span className="min-w-0 truncate text-[12px] font-medium text-ink-900">{f.title}</span>
                </NodeButton>
              )
            })}
            {layout.order.map((t) => {
              const id = `t:${t}`
              const y = layout.ty.get(id)!
              return (
                <NodeButton key={id} node={{ id, kind: 'theme', ref: t, label: t }} x={X.theme} y={y - TH / 2} w={themeW} h={TH} picked={picked} focus={focus?.nodes} onPick={setPicked} theme>
                  <span className="min-w-0 truncate text-[11.5px] font-medium">{t}</span>
                </NodeButton>
              )
            })}
          </div>
        </div>
      )}
      {layout.hiddenDocs.length > 0 && <p className="mt-1.5 text-[11px] text-ink-500">Analysed documents with no recorded link to the findings shown are hidden: {layout.hiddenDocs.join(', ')}.</p>}

      <div className="mt-3 min-h-[44px] rounded-md border border-line bg-white px-3.5 py-2.5 text-[12px]" aria-live="polite" data-net-panel>
        {!pickedNode ? (
          <p className="text-ink-500">Select a finding to highlight its documents, or a document to highlight its findings. Select a line to open the recorded quotation. Tab and Enter work too.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-wide text-ink-400">{pickedNode.kind}</span>
              <span className="font-mono text-[11px] font-semibold text-ink-900">{pickedNode.kind === 'theme' ? '' : pickedNode.ref}</span>
              <span className="font-medium text-ink-900">{pickedNode.label}</span>
              <button
                type="button"
                onClick={() => onSelect(pickedNode.kind === 'finding' ? { kind: 'finding', id: pickedNode.ref } : pickedNode.kind === 'document' ? { kind: 'source', id: pickedNode.ref } : { kind: 'theme', id: pickedNode.ref })}
                className="ml-auto font-medium text-accent-700 hover:underline"
              >
                Open in inspector
              </button>
            </div>
            <ul className="mt-1.5 flex flex-wrap gap-1.5">
              {pickedEdges.length === 0 && <li className="text-ink-500">No recorded link among the findings shown.</li>}
              {pickedEdges.map((e) => (
                <li key={e.id}>
                  <button
                    type="button"
                    onClick={() => openEdge(e)}
                    data-net-link={e.id}
                    className={cn('inline-flex items-center gap-1.5 rounded border border-line px-1.5 py-0.5 text-[11px] text-ink-700 hover:border-ink-400', isOff(e.docId) && 'opacity-50')}
                  >
                    <svg width="14" height="6" aria-hidden>
                      <line x1="0" y1="3" x2="14" y2="3" stroke={EDGE[e.kind].stroke} strokeWidth="2" strokeDasharray={EDGE[e.kind].dash} />
                    </svg>
                    {e.kind === 'theme' ? `Theme: ${e.to.slice(2)}` : `${pickedNode.kind === 'document' ? e.findingId : e.docId} · ${e.excerptIds.length} ${e.kind === 'supports' ? 'supporting' : e.kind === 'contradicts' ? 'conflicting' : 'context'}`}
                  </button>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {footer}

      <FloatTip at={tip?.at ?? null}>
        {tip && (
          <>
            <div className="font-medium text-ink-900">{edgeText(tip.edge)}</div>
            {tip.edge.kind !== 'theme' && <div className="mt-1 font-serif italic text-ink-600">“{quote(tip.edge.excerptIds[0])}”</div>}
            {isOff(tip.edge.docId) && <div className="mt-1 text-ink-500">{tip.edge.docId} is set aside in this scenario.</div>}
            <div className="mt-1 text-ink-400">Select to open {tip.edge.kind === 'theme' ? 'the theme' : 'the recorded evidence'}.</div>
          </>
        )}
      </FloatTip>
    </div>
  )
}

function NodeButton({
  node,
  x,
  y,
  w,
  h,
  picked,
  focus,
  onPick,
  off,
  faint,
  strong,
  theme,
  children,
}: {
  node: NetNode
  x: number
  y: number
  w: number
  h: number
  picked: string | null
  focus?: Set<string>
  onPick: (id: string | null) => void
  off?: boolean
  faint?: boolean
  strong?: boolean
  theme?: boolean
  children: ReactNode
}) {
  const on = picked === node.id
  const dim = (focus && !focus.has(node.id)) || faint
  return (
    <button
      type="button"
      data-node={node.id}
      aria-pressed={on}
      aria-label={`${node.kind} ${node.kind === 'theme' ? '' : node.ref} ${node.label}${off ? ', set aside' : ''}`}
      onClick={() => onPick(on ? null : node.id)}
      className={cn(
        'absolute flex items-center gap-1.5 overflow-hidden px-2.5 text-left transition-[opacity,box-shadow] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent-400',
        theme ? 'rounded-full bg-navy-900 text-white' : 'rounded-md border bg-white',
        strong && 'shadow-[0_1px_2px_rgba(16,24,40,0.06)]',
        !theme && (on ? 'border-navy-900 ring-1 ring-navy-900' : 'border-line hover:border-ink-400'),
        theme && on && 'ring-2 ring-accent-400',
        off && 'border-dashed',
        dim && 'opacity-35',
      )}
      style={{ left: x, top: y, width: w, height: h, background: off ? 'repeating-linear-gradient(135deg,#F1F3F6 0 4px,#fff 4px 8px)' : undefined }}
    >
      {children}
    </button>
  )
}

const avg = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : 0)
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
