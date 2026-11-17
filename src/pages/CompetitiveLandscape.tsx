import { ArrowDownRight, ArrowRight, ArrowUpRight, Grid3x3, Info, ScatterChart as ScatterIcon } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CartesianGrid, ReferenceArea, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from 'recharts'
import type { Competitor } from '@/data/types'
import { findingsForCompetitor, positionOf, positionStyle, sourcesMentioning, type Position } from '@/lib/intel'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Panel, Segmented, Tip } from '@/components/ui/primitives'
import { PageHeader } from '@/components/shared/intel'
import { Inspector, type Selection } from '@/components/inspector/Inspector'
import { AnalysisGate } from '@/components/shared/live'
import { BenchmarkView } from '@/components/visual/workflow'

type View = 'matrix' | 'map'

function TrendIcon({ t, className }: { t: 'up' | 'flat' | 'down'; className?: string }) {
  const Icon = t === 'up' ? ArrowUpRight : t === 'down' ? ArrowDownRight : ArrowRight
  return <Icon className={cn('size-3', className)} aria-label={t === 'up' ? 'improving' : t === 'down' ? 'weakening' : 'stable'} />
}

export default function CompetitiveLandscape() {
  const { project } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const [view, setView] = useState<View>('matrix')
  const [selection, setSelection] = useState<Selection | null>(null)

  useEffect(() => {
    const c = params.get('c')
    if (c && project.competitors.some((x) => x.id === c)) setSelection({ kind: 'competitor', id: c })
    else setSelection(null)
  }, [params, project])

  const close = () => {
    setSelection(null)
    if (params.get('c')) setParams({}, { replace: true })
  }
  const activeCompetitor = selection?.kind === 'competitor' ? selection.id : selection?.kind === 'cell' ? selection.competitorId : null
  // The positioning map needs analyst-coded placements, which exist only in the synthetic demo.
  const hasMap = !!project.axes && project.competitors.length > 0 && project.competitors.every((c) => c.x !== undefined && c.y !== undefined)

  return (
    <AnalysisGate page="the Competitive Landscape">
    <div className={cn('transition-[padding]', selection && '2xl:pr-[440px]')}>
      <PageHeader
        eyebrow="Intelligence"
        title="Competitive Landscape"
        description={roleSummary(project.competitors) + (project.benchmark ? '' : ` · ${project.themes.length} strategic themes`)}
        actions={
          hasMap && <Segmented
            value={view}
            onChange={setView}
            options={[
              { value: 'matrix', label: <><Grid3x3 /> Comparison</> },
              { value: 'map', label: <><ScatterIcon /> Positioning</> },
            ]}
          />
        }
      />
      <div className="mx-auto max-w-[1440px] space-y-5 px-6 py-5">
        <div className="grid gap-3 md:grid-cols-3">
          {project.landscapeInsights.map((t, i) => (
            <div key={t} className="flex animate-rise-in items-start gap-3 rounded-lg border border-line bg-white px-4 py-3 shadow-panel" style={{ animationDelay: `${i * 60}ms` }}>
              <span className="tnum mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded bg-[#EEF0FC] text-[10.5px] font-semibold text-signal-indigo">{i + 1}</span>
              <div>
                <div className="text-[13.5px] font-semibold leading-snug text-ink-900">{t}</div>
                <div className="mt-0.5 text-2xs text-signal-indigo">AI interpretation</div>
              </div>
            </div>
          ))}
        </div>

        {project.benchmark && (
          <Panel className="p-4" data-benchmark-panel>
            <h2 className="text-sm font-semibold text-ink-900">Like-for-like benchmark</h2>
            <p className="mb-3 mt-0.5 text-[12px] text-ink-500">Figures stated in the documents, compared only where metric, unit, period and geography match. Everything else is listed below with the reason it was not compared.</p>
            <BenchmarkView onSelect={setSelection} />
          </Panel>
        )}

        {project.competitors.length === 0 && (
          <Panel className="px-5 py-8 text-center text-sm text-ink-500">The analysed sources did not contain enough evidence to compare companies.</Panel>
        )}

        {project.competitors.length === 0 || project.benchmark ? null : view === 'matrix' || !hasMap ? <Matrix active={activeCompetitor} selection={selection} onSelect={setSelection} /> : <PositionMap active={activeCompetitor} onSelect={setSelection} />}

        <section>
          <h2 className="mb-2.5 text-sm font-semibold text-ink-900">Company profiles</h2>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6">
            {project.competitors.map((c) => {
              const fCount = findingsForCompetitor(project, c).length
              const sCount = sourcesMentioning(project, c).length
              return (
                <button
                  key={c.id}
                  onClick={() => setSelection({ kind: 'competitor', id: c.id })}
                  className={cn(
                    'rounded-lg border bg-white p-3.5 text-left shadow-panel transition-all hover:-translate-y-0.5 hover:shadow-[0_8px_20px_-10px_rgba(16,24,40,0.2)]',
                    activeCompetitor === c.id ? 'border-navy-900 ring-1 ring-navy-900' : 'border-line hover:border-line-strong',
                  )}
                >
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[10.5px] font-semibold text-white">{c.name.slice(0, 2).toUpperCase()}</span>
                    <div className="min-w-0">
                      <div className="truncate text-[13px] font-semibold text-ink-900">{c.name}</div>
                      <div className="truncate text-2xs text-ink-500">{c.roleLabel ? `${c.roleLabel}${c.segment && c.segment !== 'Not stated' ? ` · ${c.segment}` : ''}` : c.segment}</div>
                    </div>
                  </div>
                  {c.roleBasis && <div className="mt-1 text-[10.5px] text-ink-400" title={c.roleBasis}>Role {c.roleBasis.startsWith('tagged') ? 'stated by the AI' : 'classified by Meridian Intelligence from the AI’s wording'}</div>}
                  {(c.profile?.length ?? 0) > 0 && (
                    <ul className="mt-2 space-y-1 text-[11.5px] leading-snug text-ink-700" data-profile={c.id}>
                      {c.profile!.slice(0, 4).map((x, i) => (
                        <li key={i}>
                          <span className="font-semibold text-ink-800">{x.dimension}:</span> {x.text}
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="mt-3 flex gap-1">
                    {project.themes.map((t) => {
                      const cell = project.matrix[c.id]?.[t]
                      if (!cell) return null
                      return <span key={t} title={`${t}: ${cell.label}`} className={cn('h-1.5 flex-1 rounded-full', positionStyle[positionOf(cell)].dot, cell.sourceIds.length === 0 && 'opacity-35')} />
                    })}
                  </div>
                  <div className="mt-2.5 flex items-center gap-2 text-2xs text-ink-500">
                    <span>{fCount} findings</span>
                    <span>·</span>
                    <span>{sCount} sources</span>
                    {c.momentum && <TrendIcon t={c.momentum} className={cn('ml-auto', c.momentum === 'up' ? 'text-accent-600' : c.momentum === 'down' ? 'text-signal-rose' : 'text-ink-400')} />}
                  </div>
                </button>
              )
            })}
          </div>
        </section>
      </div>
      <Inspector selection={selection} onSelect={setSelection} onClose={close} />
    </div>
    </AnalysisGate>
  )
}

function Legend({ live }: { live: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-2xs text-ink-600">
      {(['Advantage', 'Parity', 'Gap'] as Position[]).map((p) => (
        <span key={p} className="flex items-center gap-1.5">
          <span className={cn('h-3 w-5 rounded-sm ring-1 ring-inset', positionStyle[p].cell)} />
          <span className="font-medium">{positionStyle[p].label}</span>
        </span>
      ))}
      {!live && <span className="flex items-center gap-1.5">
        <span className="h-3 w-5 rounded-sm border border-dashed border-ink-400 bg-white" />
        <span className="font-medium">Inferred</span>
      </span>}
      {!live && <span className="flex items-center gap-1 text-ink-400">
        <ArrowUpRight className="size-3" />
        <ArrowRight className="size-3" />
        <ArrowDownRight className="size-3" /> direction of change
      </span>}
    </div>
  )
}

function Matrix({ active, selection, onSelect }: { active: string | null; selection: Selection | null; onSelect: (s: Selection) => void }) {
  const { project } = useWorkspace()
  return (
    <Panel className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line-soft px-4 py-2.5">
        <div className="flex items-center gap-1.5 text-xs text-ink-500">
          <Info className="size-3.5 shrink-0" />
          {project.mode === 'live'
            ? project.benchmark
              ? 'Position computed by Meridian Intelligence from the stated values within each like-for-like comparison (same metric, unit, period and geography), not assessed by the AI.'
              : 'Relative position within this peer set, assessed by AI from verified quotations — not a measured score. Unsupported cells are left blank.'
            : 'Relative position within this peer set, analyst-coded from cited sources — not a measured score.'}
        </div>
        <Legend live={project.mode === 'live'} />
      </div>
      <div className="scroll-thin overflow-x-auto">
        <table className="w-full min-w-[820px] table-fixed border-collapse">
          <thead>
            <tr className="border-b border-line">
              <th className="w-[196px] px-4 py-2.5 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">Company</th>
              {project.themes.map((t) => (
                <th key={t} className="truncate px-1.5 py-2.5 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">
                  {t}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {project.competitors.map((c) => (
              <tr key={c.id} className={cn('border-b border-line-soft last:border-0', active === c.id && 'bg-canvas/70')}>
                <td className="px-4 py-1.5">
                  <button onClick={() => onSelect({ kind: 'competitor', id: c.id })} className="flex w-full items-center gap-2.5 text-left">
                    <span className="inline-flex size-7 shrink-0 items-center justify-center rounded-md bg-navy-900 text-[10px] font-semibold text-white">{c.name.slice(0, 2).toUpperCase()}</span>
                    <span className="min-w-0">
                      <span className="block truncate text-[13px] font-semibold text-ink-900 hover:text-accent-700">{c.name}</span>
                      <span className="block truncate text-2xs text-ink-500">{c.segment}</span>
                    </span>
                  </button>
                </td>
                {project.themes.map((t) => {
                  const cell = project.matrix[c.id]?.[t]
                  if (!cell) return <td key={t} />
                  const p = positionOf(cell)
                  const inferred = cell.sourceIds.length === 0
                  const on = selection?.kind === 'cell' && selection.competitorId === c.id && selection.theme === t
                  return (
                    <td key={t} className="px-1 py-1.5">
                      <Tip content={cell.signal}>
                        <button
                          onClick={() => onSelect({ kind: 'cell', competitorId: c.id, theme: t })}
                          className={cn(
                            'flex h-[44px] w-full min-w-0 flex-col justify-center rounded-md px-2.5 text-left transition-all',
                            inferred ? 'border border-dashed border-ink-300 bg-white' : cn('ring-1 ring-inset', positionStyle[p].cell),
                            on ? 'outline outline-2 outline-offset-1 outline-navy-900' : 'hover:brightness-[0.97]',
                          )}
                        >
                          <span className={cn('flex min-w-0 items-center gap-1 text-xs font-semibold', inferred ? 'text-ink-500' : positionStyle[p].text)}>
                            <span className="truncate">{cell.label}</span>
                            {cell.trend && <TrendIcon t={cell.trend} className="shrink-0 opacity-70" />}
                          </span>
                          <span className="flex items-center gap-[3px] pt-1">
                            {inferred ? (
                              <span className="text-[10px] italic text-ink-400">inferred</span>
                            ) : (
                              cell.sourceIds.map((id) => <span key={id} className={cn('size-1.5 rounded-full opacity-70', positionStyle[p].dot)} />)
                            )}
                          </span>
                        </button>
                      </Tip>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="border-t border-line-soft px-4 py-2 text-2xs text-ink-500">Dots under each label = number of cited sources. Click any cell for the assessment and its evidence.</div>
    </Panel>
  )
}

function PositionMap({ active, onSelect }: { active: string | null; onSelect: (s: Selection) => void }) {
  const { project } = useWorkspace()
  const data = project.competitors.map((c) => {
    const n = sourcesMentioning(project, c).length
    return { ...c, z: Math.max(n, 1), n }
  })
  const axes = project.axes ?? { x: '', y: '' }
  const [xLow, xHigh] = splitAxis(axes.x)
  return (
    <Panel>
      <div className="flex items-center gap-1.5 border-b border-line-soft px-4 py-2.5 text-xs text-ink-500">
        <Info className="size-3.5 shrink-0" /> Qualitative, analyst-coded placement. Bubble size = number of sources mentioning the company.
      </div>
      <div className="h-[460px] px-2 py-3">
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 12, right: 48, bottom: 28, left: 12 }}>
            <CartesianGrid stroke="#F1F3F6" />
            <XAxis type="number" dataKey="x" domain={[0, 100]} ticks={[3, 97]} tickFormatter={(v) => (v < 50 ? xLow : xHigh)} tick={{ fill: '#6B7280', fontSize: 11 }} tickLine={false} axisLine={{ stroke: '#E4E7EC' }} label={{ value: axes.x.split('(')[0].trim(), position: 'insideBottom', offset: -14, fill: '#374151', fontSize: 11.5, fontWeight: 600 }} />
            <YAxis type="number" dataKey="y" domain={[0, 100]} ticks={[4, 96]} tickFormatter={(v) => (v < 50 ? 'Lower' : 'Higher')} tick={{ fill: '#6B7280', fontSize: 11 }} tickLine={false} axisLine={{ stroke: '#E4E7EC' }} width={56} label={{ value: axes.y, angle: -90, position: 'insideLeft', offset: 2, fill: '#374151', fontSize: 11.5, fontWeight: 600, style: { textAnchor: 'middle' } }} />
            <ZAxis type="number" dataKey="z" range={[260, 1300]} />
            <ReferenceLine x={50} stroke="#D3D8E0" strokeDasharray="4 4" />
            <ReferenceLine y={50} stroke="#D3D8E0" strokeDasharray="4 4" />
            <ReferenceArea x1={0} x2={50} y1={50} y2={100} fill="transparent" stroke="none" label={{ value: `${xLow.toUpperCase()} · HIGHER`, position: 'insideTopLeft', fill: '#B4BCC8', fontSize: 10, fontWeight: 600 }} />
            <ReferenceArea x1={50} x2={100} y1={50} y2={100} fill="transparent" stroke="none" label={{ value: `${xHigh.toUpperCase()} · HIGHER`, position: 'insideTopRight', fill: '#B4BCC8', fontSize: 10, fontWeight: 600 }} />
            <Tooltip
              cursor={false}
              content={({ active: a, payload }) => {
                if (!a || !payload?.length) return null
                const c = payload[0].payload as Competitor & { n: number }
                return (
                  <div className="max-w-[240px] rounded-md border border-line bg-white px-3 py-2 shadow-pop">
                    <div className="text-sm font-semibold text-ink-900">{c.name}</div>
                    <div className="text-xs text-ink-500">{c.segment}</div>
                    <div className="mt-1 text-xs text-ink-700">{c.summary}</div>
                    <div className="mt-1.5 text-2xs text-ink-500">
                      Mentioned in {c.n} source{c.n === 1 ? '' : 's'}
                    </div>
                  </div>
                )
              }}
            />
            <Scatter
              data={data}
              onClick={(d: { payload?: { id: string } }) => d.payload && onSelect({ kind: 'competitor', id: d.payload.id })}
              shape={(props: unknown) => {
                const p = props as { cx: number; cy: number; size: number; payload: Competitor }
                const r = Math.sqrt(p.size / Math.PI)
                const on = p.payload.id === active
                return (
                  <g className="cursor-pointer">
                    <circle cx={p.cx} cy={p.cy} r={r} fill={on ? '#0B1528' : '#14917F'} fillOpacity={on ? 0.95 : 0.8} stroke="#fff" strokeWidth={2} />
                    <text x={p.cx + r + 6} y={p.cy + 4} fontSize={12} fontWeight={600} fill="#1F2937">
                      {p.payload.name}
                    </text>
                  </g>
                )
              }}
            />
          </ScatterChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  )
}

function splitAxis(label: string): [string, string] {
  const m = label.match(/\(([^→]+)→([^)]+)\)/)
  return m ? [cap(m[1].trim()), cap(m[2].trim())] : ['Low', 'High']
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

function roleSummary(cs: { roleLabel?: string }[]): string {
  if (!cs.some((c) => c.roleLabel)) return `${cs.length} companies`
  const n: Record<string, number> = {}
  cs.forEach((c) => (n[c.roleLabel ?? 'Role not stated'] = (n[c.roleLabel ?? 'Role not stated'] ?? 0) + 1))
  return Object.entries(n).map(([k, v]) => `${v} ${k.toLowerCase()}${v === 1 ? '' : 's'}`).join(' · ')
}
