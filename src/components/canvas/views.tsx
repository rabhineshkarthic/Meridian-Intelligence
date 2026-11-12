import { ArrowRight, ChevronDown, Info, Maximize2, TriangleAlert } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type { Contradiction, Stance } from '@/data/types'
import { findingSourceIds, shortDate, toTime } from '@/lib/intel'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Button, Panel, Segmented, Tip } from '@/components/ui/primitives'
import { LevelText, ReliabilityDots } from '@/components/shared/intel'
import { StatusDot, stanceMeta, type Selection } from '@/components/inspector/Inspector'

type Sel = (s: Selection) => void

function ViewIntro({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="mb-4 flex items-start gap-2">
      <div>
        <h2 className="text-[15px] font-semibold text-ink-900">{title}</h2>
        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-ink-500">
          <Info className="size-3" /> {children}
        </p>
      </div>
    </div>
  )
}

/* ================================================================ Trends */

function parseHorizon(h: string): [number, number] | null {
  // Only month ranges ("12–24 mo") can be drawn on the horizon scale; year ranges stay as text.
  if (!/mo/i.test(h)) return null
  const m = h.match(/(\d+)\s*[–-]\s*(\d+)/)
  return m ? [Number(m[1]), Number(m[2])] : null
}

export function TrendsView({ onSelect }: { onSelect: Sel }) {
  const { project } = useWorkspace()
  const { sourceById } = indexProject(project)
  const cited = new Set(project.trends.flatMap((t) => t.sourceIds))
  const times = project.sources.filter((s) => cited.has(s.id)).map((s) => toTime(s.date)).filter((t) => !Number.isNaN(t))
  const pad = 2 * 864e5
  const t0 = times.length ? Math.min(...times) - pad : 0
  const t1 = times.length ? Math.max(...times) + pad : 1
  const pct = (t: number) => ((t - t0) / (t1 - t0)) * 100
  const ticks = times.length ? Array.from({ length: 5 }, (_, i) => t0 + ((t1 - t0) * i) / 4) : []
  const maxH = Math.max(48, ...project.trends.map((t) => parseHorizon(t.horizon)?.[1] ?? 0))
  const anyHz = project.trends.some((t) => parseHorizon(t.horizon))

  return (
    <div>
      <ViewIntro title="Emerging trends">
        Each dot is a source document evidencing the trend, placed at its publication date.{' '}
        {project.mode === 'live' ? 'Horizons are as stated in the sources; undated sources are listed separately. No trend line is inferred.' : 'Horizons are analyst-coded.'}
      </ViewIntro>
      {project.trends.length === 0 && <Panel className="px-5 py-8 text-center text-sm text-ink-500">No trend in the analysis is supported by a verified quotation.</Panel>}
      <Panel className="overflow-hidden">
        <div className="grid grid-cols-[minmax(220px,1.1fr)_minmax(320px,2fr)_minmax(180px,0.9fr)] border-b border-line bg-canvas/60 text-2xs font-semibold uppercase tracking-wide text-ink-500">
          <div className="px-4 py-2">Trend</div>
          <div className="relative px-4 py-2">
            Source evidence over time
            <div className="relative mt-1 h-3 font-normal normal-case tracking-normal">
              {ticks.map((t, i) => (
                <span key={t} className={cn('absolute whitespace-nowrap text-[10px] text-ink-400', i === 0 ? '' : i === ticks.length - 1 ? '-translate-x-full' : '-translate-x-1/2')} style={{ left: `${pct(t)}%` }}>
                  {shortDate(t)}
                </span>
              ))}
            </div>
          </div>
          <div className="px-4 py-2">
            {anyHz ? 'Expected horizon' : 'Horizon (as stated)'}
            {anyHz && (
              <div className="mt-1 flex justify-between text-[10px] font-normal normal-case tracking-normal text-ink-400">
                <span>now</span>
                <span>{maxH / 2} mo</span>
                <span>{maxH} mo</span>
              </div>
            )}
          </div>
        </div>
        {project.trends.map((t, i) => {
          const all = t.sourceIds.map((id) => sourceById.get(id)).filter(Boolean) as NonNullable<ReturnType<typeof sourceById.get>>[]
          const srcs = all.filter((s) => !Number.isNaN(toTime(s.date)))
          const undated = all.filter((s) => Number.isNaN(toTime(s.date)))
          const publishers = new Set(srcs.map((s) => s.publisher)).size
          const hz = parseHorizon(t.horizon)
          return (
            <div key={t.id} className="group grid animate-rise-in grid-cols-[minmax(220px,1.1fr)_minmax(320px,2fr)_minmax(180px,0.9fr)] items-center border-b border-line-soft last:border-0 hover:bg-canvas/40" style={{ animationDelay: `${i * 50}ms` }}>
              <button onClick={() => onSelect({ kind: 'trend', id: t.id })} className="px-4 py-3.5 text-left">
                <div className="flex items-center gap-2">
                  <Badge tone={t.direction === 'Accelerating' ? 'accent' : t.direction === 'Emerging' ? 'indigo' : 'neutral'}>{t.direction}</Badge>
                  <span className="text-2xs text-ink-400">
                    {all.length} sources · {publishers + undated.length} publishers
                  </span>
                </div>
                <div className="mt-1 text-sm font-semibold text-ink-900 group-hover:text-accent-700">{t.title}</div>
              </button>
              <div className="relative mx-4 h-8">
                <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
                {ticks.map((tk) => (
                  <span key={tk} className="absolute top-1/2 h-2 w-px -translate-y-1/2 bg-line-strong" style={{ left: `${pct(tk)}%` }} />
                ))}
                {srcs.map((s) => (
                  <Tip
                    key={s.id}
                    content={
                      <span>
                        <span className="font-mono">{s.id}</span> · {s.publisher} · {s.date}
                      </span>
                    }
                  >
                    <button
                      onClick={() => onSelect({ kind: 'source', id: s.id })}
                      className="absolute top-1/2 flex size-[22px] -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 border-white bg-navy-800 font-mono text-[8.5px] font-semibold text-white shadow-sm transition-transform hover:scale-125 hover:bg-accent-600"
                      style={{ left: `${pct(toTime(s.date))}%` }}
                    >
                      {s.id.replace(/^[SD]/, '')}
                    </button>
                  </Tip>
                ))}
                {undated.length > 0 && (
                  <span className="absolute -bottom-1.5 right-0 flex items-center gap-1 text-[10px] text-ink-400">
                    Undated:
                    {undated.map((s) => (
                      <button key={s.id} onClick={() => onSelect({ kind: 'source', id: s.id })} className="font-mono text-ink-600 hover:text-accent-700">
                        {s.id}
                      </button>
                    ))}
                  </span>
                )}
              </div>
              <div className="px-4">
                {anyHz && <div className="relative h-2 rounded-full bg-ink-900/[0.05]">
                  {hz && <div className="absolute inset-y-0 rounded-full bg-signal-indigo/70" style={{ left: `${(hz[0] / maxH) * 100}%`, width: `${((hz[1] - hz[0]) / maxH) * 100}%` }} />}
                </div>}
                <div className={cn('text-2xs text-ink-500', anyHz && 'mt-1')}>{t.horizon}</div>
              </div>
            </div>
          )
        })}
      </Panel>
    </div>
  )
}

/* ================================================================ Corroboration */

function corroboration(f: { evidence: { excerptId: string; stance: Stance }[] }) {
  const supportSources = new Set(f.evidence.filter((e) => e.stance === 'supports').map((e) => e.excerptId.split('-')[0]))
  const contested = f.evidence.some((e) => e.stance === 'contradicts')
  if (contested) return { label: 'Contested', tone: 'rose' as const }
  if (supportSources.size === 0) return { label: 'Unsupported', tone: 'rose' as const }
  if (supportSources.size >= 2) return { label: 'Corroborated', tone: 'accent' as const }
  return { label: 'Single source', tone: 'amber' as const }
}

function StanceGlyph({ stance }: { stance: Stance }) {
  if (stance === 'supports') return <span className="block size-3 rounded-full bg-accent-500 ring-2 ring-accent-100" />
  if (stance === 'context') return <span className="block size-3 rounded-full border-2 border-ink-400 bg-white" />
  return <span className="block size-3 rotate-45 rounded-[2px] bg-signal-rose ring-2 ring-[#FBEEF3]" />
}

/** Findings × sources matrix. `columns` lists the documents to show (default: those cited); `bare` omits the intro and connection cards. */
export function CorroborationView({ onSelect, columns, bare }: { onSelect: Sel; columns?: string[]; bare?: boolean }) {
  const { project, verification } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)
  const cols = useMemo(() => {
    const ids = new Set(columns ?? project.findings.flatMap(findingSourceIds))
    return project.sources.filter((s) => ids.has(s.id)).sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true }))
  }, [project, columns])
  const summary = project.findings.reduce<Record<string, number>>((m, f) => {
    const c = corroboration(f).label
    m[c] = (m[c] ?? 0) + 1
    return m
  }, {})

  return (
    <div>
      {!bare && <ViewIntro title="Cross-source connections">Where independent documents support, add context to, or disagree with the same finding. A cell can hold several passages.</ViewIntro>}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {!bare &&
          (['Corroborated', 'Single source', 'Contested', ...(summary.Unsupported ? (['Unsupported'] as const) : [])] as const).map((k) => (
            <Badge key={k} tone={k === 'Corroborated' ? 'accent' : k === 'Contested' || k === 'Unsupported' ? 'rose' : 'amber'} className="h-6 px-2 text-xs">
              <span className="tnum font-semibold">{summary[k] ?? 0}</span> {k.toLowerCase()}
            </Badge>
          ))}
        <span className="ml-auto flex items-center gap-4 text-[11px] text-ink-600">
          {(['supports', 'context', 'contradicts'] as Stance[]).map((s) => (
            <span key={s} className="flex items-center gap-1.5">
              <StanceGlyph stance={s} /> {stanceMeta[s].label}
            </span>
          ))}
        </span>
      </div>
      <Panel className="overflow-hidden">
        <div className="scroll-thin overflow-x-auto">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-line bg-canvas/60">
                <th className="sticky left-0 z-10 min-w-[280px] bg-[#F9FAFB] px-4 py-2 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">Finding</th>
                {cols.map((s) => (
                  <th key={s.id} className="w-10 px-0 py-2">
                    <Tip content={`${s.publisher} — ${s.title}`}>
                      <button onClick={() => onSelect({ kind: 'source', id: s.id })} className="font-mono text-[10px] font-semibold text-ink-500 hover:text-accent-700">
                        {s.id}
                      </button>
                    </Tip>
                  </th>
                ))}
                <th className="min-w-[132px] px-4 py-2 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">Status</th>
              </tr>
            </thead>
            <tbody>
              {project.findings.map((f) => {
                const c = corroboration(f)
                return (
                  <tr key={f.id} className="group border-b border-line-soft last:border-0 hover:bg-canvas/40">
                    <td className="sticky left-0 z-10 bg-white px-4 py-2 group-hover:bg-[#FAFBFC]">
                      <button onClick={() => onSelect({ kind: 'finding', id: f.id })} className="flex w-full items-center gap-2 text-left">
                        <span className="font-mono text-2xs text-ink-400">{f.id}</span>
                        <span className="truncate text-[13px] font-medium text-ink-800 hover:text-accent-700">{f.title}</span>
                        <StatusDot status={verification(f.id).status} />
                      </button>
                    </td>
                    {cols.map((s) => {
                      const links = f.evidence.filter((e) => e.excerptId.startsWith(s.id + '-'))
                      const order: Stance[] = ['contradicts', 'supports', 'context']
                      const link = links.sort((a, b) => order.indexOf(a.stance) - order.indexOf(b.stance))[0]
                      const stances = Array.from(new Set(links.map((l) => l.stance)))
                      const ex = link && excerptById.get(link.excerptId)
                      return (
                        <td key={s.id} className="px-0 py-2 text-center">
                          {link && ex ? (
                            <Tip
                              content={
                                <span>
                                  <span className="font-semibold">{stances.map((st) => stanceMeta[st].label).join(' + ')}</span> · {sourceById.get(s.id)?.publisher} · {links.length} passage{links.length > 1 ? 's' : ''}
                                </span>
                              }
                            >
                              <button onClick={() => onSelect({ kind: 'evidence', findingId: f.id, excerptId: link.excerptId })} className="inline-flex h-7 min-w-7 items-center justify-center gap-0.5 rounded-md px-0.5 hover:bg-ink-900/[0.05]">
                                {stances.map((st) => (
                                  <StanceGlyph key={st} stance={st} />
                                ))}
                              </button>
                            </Tip>
                          ) : (
                            <span className="inline-block size-1 rounded-full bg-ink-900/[0.08]" />
                          )}
                        </td>
                      )
                    })}
                    <td className="px-4 py-2">
                      <Badge tone={c.tone}>{c.label}</Badge>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </Panel>

      {!bare && project.connections.length > 0 && (
        <div className="mt-6">
          <h3 className="mb-2 text-sm font-semibold text-ink-900">Source-to-source relationships</h3>
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {project.connections.map((k) => (
              <button key={k.id} onClick={() => onSelect({ kind: 'connection', id: k.id })} className="group rounded-lg border border-line bg-white p-3 text-left shadow-panel transition-colors hover:border-line-strong">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-600">{k.from.sourceId}</span>
                  <span className="flex flex-1 items-center gap-1 text-2xs font-semibold text-signal-indigo">
                    <span className={cn('h-px flex-1', k.strength === 'Low' ? 'border-t border-dashed border-signal-indigo/50' : 'bg-signal-indigo/50')} />
                    {k.relation}
                    <ArrowRight className="size-3" />
                  </span>
                  <span className="rounded bg-canvas px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ink-600">{k.to.sourceId}</span>
                </div>
                <div className="mt-2 text-[13px] font-medium leading-snug text-ink-900 group-hover:text-accent-700">{k.title}</div>
                <div className="mt-1 text-2xs text-ink-500">
                  {project.mode === 'live' ? `${k.strength} strength · AI-assessed from quoted passages` : k.strength === 'Low' ? 'Inferred link — weak' : `${k.strength} strength`}
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

/* ================================================================ Contradictions */

/** Analyst decision on a live contradiction: status plus justification, saved to the backend. */
export function ContradictionDecision({ c }: { c: Contradiction }) {
  const { setContradictionReview } = useWorkspace()
  const [editing, setEditing] = useState<Contradiction['resolution'] | null>(null)
  const [note, setNote] = useState(c.review?.note ?? '')
  const [saving, setSaving] = useState(false)
  useEffect(() => setNote(c.review?.note ?? ''), [c.review?.note])
  const save = async (status: Contradiction['resolution'], text: string) => {
    setSaving(true)
    const ok = await setContradictionReview(c.id, status, text)
    setSaving(false)
    if (ok) setEditing(null)
  }
  const choose = (status: Contradiction['resolution']) => {
    // "Explained" dismisses a potential conflict, so it needs a justification first.
    if (status === 'Explained' && !(c.review?.note ?? '').trim()) return setEditing(status)
    void save(status, c.review?.note ?? '')
  }
  const r = c.review
  return (
    <div className="border-t border-line-soft">
      <div className="flex items-center gap-2 px-4 py-2.5">
        <Segmented
          size="xs"
          value={editing ?? c.resolution}
          onChange={(v) => choose(v as Contradiction['resolution'])}
          options={[
            { value: 'Unresolved', label: 'Unresolved' },
            { value: 'Under review', label: 'Reviewing' },
            { value: 'Explained', label: 'Explained' },
          ]}
        />
        {saving && <span className="text-2xs text-ink-400">Saving…</span>}
        {!editing && (
          <button className="text-2xs font-medium text-accent-700 hover:underline" onClick={() => setEditing(c.resolution)}>
            {r?.note ? 'Edit justification' : 'Add justification'}
          </button>
        )}
      </div>
      {editing ? (
        <div className="space-y-2 px-4 pb-3">
          <label className="block">
            <span className="text-2xs font-semibold uppercase tracking-wide text-accent-700">Analyst justification{editing === 'Explained' ? ' (required to mark as explained)' : ''}</span>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value.slice(0, 1000))}
              rows={2}
              placeholder="e.g. Checked dated price lists: review compares list prices, CEO compares net prices."
              className="mt-1 w-full rounded-md border border-line-strong bg-white px-2 py-1.5 text-xs text-ink-900 focus:border-accent-400 focus:outline-none"
            />
          </label>
          <div className="flex gap-2">
            <Button size="xs" variant="accent" disabled={saving || (editing === 'Explained' && note.trim().length < 3)} onClick={() => save(editing, note)}>
              Save decision · {editing === 'Under review' ? 'Reviewing' : editing}
            </Button>
            <Button size="xs" variant="ghost" onClick={() => { setEditing(null); setNote(r?.note ?? '') }}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        r && (
          <div className="mx-4 mb-3 rounded-r border-l-2 border-accent-500 bg-accent-50/50 px-3 py-2 text-xs text-ink-700">
            <div className="text-2xs font-semibold uppercase tracking-wide text-accent-700">
              Analyst decision · {r.status === 'Under review' ? 'Reviewing' : r.status} · {r.by} · {new Date(r.updatedAt).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}
              {r.carriedFrom && ` · carried from ${r.carriedFrom}`}
            </div>
            {r.note ? <p className="mt-0.5">{r.note}</p> : <p className="mt-0.5 italic text-ink-400">No justification recorded.</p>}
          </div>
        )
      )}
    </div>
  )
}

export function ContradictionsView({ onSelect }: { onSelect: Sel }) {
  const { project } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)
  const live = project.mode === 'live'
  // Synthetic demo: status is kept in the page only. Live projects persist decisions (ContradictionDecision).
  const [res, setRes] = useState<Record<string, Contradiction['resolution']>>({})
  useEffect(() => setRes({}), [project.id])

  return (
    <div>
      <ViewIntro title="Potential contradictions">
        Detected automatically. Each is a potential conflict until an analyst verifies it.
        {project.mode === 'live' &&
          ' Pairs the documents show to differ in date, geography or definition are excluded; where comparability cannot be established, the pair is shown for analyst review.'}
      </ViewIntro>
      {project.contradictions.length === 0 && (
        <Panel className="px-5 py-8 text-center text-sm text-ink-500">No potential contradictions with verified quotations on both sides were found.</Panel>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {project.contradictions.map((c, i) => {
          const resolution = res[c.id] ?? c.resolution
          const claims = [
            { claim: c.claimA, tag: 'A' },
            { claim: c.claimB, tag: 'B' },
          ]
          return (
            <Panel key={c.id} className="animate-rise-in overflow-hidden" style={{ animationDelay: `${i * 60}ms` }}>
              <div className="flex items-center gap-2 border-b border-line-soft px-4 py-2.5">
                <TriangleAlert className="size-3.5 text-signal-rose" />
                <h3 className="flex-1 truncate text-sm font-semibold text-ink-900">{c.title}</h3>
                <LevelText level={c.severity} />
              </div>
              {c.comparability === 'unclear' && (
                <div className="border-b border-line-soft bg-[#FBF3E3] px-4 py-1.5 text-2xs font-semibold text-[#8A5D0A]">
                  Potential contradiction — analyst review required · comparability not established
                </div>
              )}
              <div className="relative grid grid-cols-2">
                {claims.map(({ claim, tag }) => {
                  const ex = excerptById.get(claim.excerptId)
                  const s = ex && sourceById.get(ex.sourceId)
                  return (
                    <div key={tag} className={cn('px-4 py-4', tag === 'B' && 'bg-[#FDF6F9]')}>
                      <div className={cn('mb-1.5 text-2xs font-semibold uppercase tracking-wide', tag === 'A' ? 'text-ink-500' : 'text-[#9C3A5E]')}>Claim {tag}</div>
                      <p className="text-[14px] font-medium leading-snug text-ink-900">{claim.text}</p>
                      {s && (
                        <button onClick={() => onSelect({ kind: 'source', id: s.id })} className="mt-3 flex max-w-full items-center gap-1.5 rounded border border-line bg-white px-1.5 py-1 text-2xs text-ink-600 hover:border-line-strong">
                          <span className="font-mono font-semibold">{s.id}</span>
                          <span className="truncate">{s.publisher}</span>
                          <ReliabilityDots level={s.reliability} />
                        </button>
                      )}
                    </div>
                  )
                })}
                <span className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border border-line bg-white px-1.5 py-0.5 text-[10px] font-bold text-ink-500 shadow-sm">VS</span>
              </div>
              {c.scopeCheck && (
                <p className="border-t border-line-soft px-4 py-2 text-xs text-ink-600">
                  <span className="font-semibold text-signal-indigo">Scope check (AI): </span>
                  {c.scopeCheck}
                </p>
              )}
              {live ? (
                <div className="relative">
                  <ContradictionDecision c={c} />
                  <Button size="xs" variant="ghost" className="absolute right-3 top-2" onClick={() => onSelect({ kind: 'contradiction', id: c.id })}>
                    <Maximize2 /> Evidence
                  </Button>
                </div>
              ) : (
                <div className="flex items-center gap-2 border-t border-line-soft px-4 py-2.5">
                  <Segmented
                    size="xs"
                    value={resolution}
                    onChange={(v) => setRes((r) => ({ ...r, [c.id]: v }))}
                    options={[
                      { value: 'Unresolved', label: 'Unresolved' },
                      { value: 'Under review', label: 'Reviewing' },
                      { value: 'Explained', label: 'Explained' },
                    ]}
                  />
                  <Button size="xs" variant="ghost" className="ml-auto" onClick={() => onSelect({ kind: 'contradiction', id: c.id })}>
                    <Maximize2 /> Evidence
                  </Button>
                </div>
              )}
            </Panel>
          )
        })}
      </div>
    </div>
  )
}

/* ================================================================ Implications */

export function ImplicationsView({ onSelect }: { onSelect: Sel }) {
  const { project, verification } = useWorkspace()
  const [open, setOpen] = useState<string | null>(null)

  return (
    <div>
      <ViewIntro title="Strategic implications">Documented findings are separated from the AI’s interpretation of what they mean.</ViewIntro>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {project.implications.map((im, i) => {
          const fs = project.findings.filter((f) => im.findingIds.includes(f.id))
          const verified = fs.filter((f) => verification(f.id).status === 'verified').length
          const expanded = open === im.id
          return (
            <Panel key={im.id} className="flex animate-rise-in flex-col overflow-hidden" style={{ animationDelay: `${i * 60}ms` }}>
              <div className="flex items-center gap-2 px-4 pt-4">
                <Badge tone="navy">{im.label}</Badge>
                <span className="text-2xs text-ink-500">{im.horizon}</span>
              </div>
              <button onClick={() => onSelect({ kind: 'implication', id: im.id })} className="px-4 pt-2 text-left">
                <h3 className="text-[15px] font-semibold leading-snug text-ink-900 hover:text-accent-700">{im.title}</h3>
              </button>
              <div className="px-4 pb-4 pt-4">
                <div className="mb-1.5 flex items-center justify-between text-2xs">
                  <span className="font-semibold uppercase tracking-wide text-ink-500">Documented basis</span>
                  <span className="text-ink-500">
                    {verified}/{fs.length} verified
                  </span>
                </div>
                <div className="flex flex-wrap gap-1">
                  {fs.map((f) => (
                    <Tip key={f.id} content={f.title}>
                      <button onClick={() => onSelect({ kind: 'finding', id: f.id })} className="inline-flex items-center gap-1 rounded border border-line bg-white px-1.5 py-0.5 font-mono text-[10px] text-ink-700 hover:border-line-strong">
                        <StatusDot status={verification(f.id).status} /> {f.id}
                      </button>
                    </Tip>
                  ))}
                </div>
              </div>
              <button onClick={() => setOpen(expanded ? null : im.id)} className="mt-auto flex items-center gap-1.5 border-t border-line-soft px-4 py-2 text-left text-xs font-medium text-signal-indigo hover:bg-[#F6F7FD]" aria-expanded={expanded}>
                AI interpretation
                <ChevronDown className={cn('ml-auto size-3.5 transition-transform', expanded && 'rotate-180')} />
              </button>
              {expanded && <p className="animate-fade-in border-t border-dashed border-signal-indigo/30 bg-[#F6F7FD] px-4 py-3 text-[13px] leading-relaxed text-ink-700">{im.description}</p>}
            </Panel>
          )
        })}
      </div>
    </div>
  )
}
