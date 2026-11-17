// Compare Sources views: what each document contributes, the recorded contradictions side by side, and the company
// comparison matrix. Every value comes from the saved analysis; empty states say what was not recorded.
import { ChevronDown, Search } from 'lucide-react'
import { useMemo, useState, type ReactNode } from 'react'
import type { Contradiction, Finding } from '@/data/types'
import { positionOf } from '@/lib/intel'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import type { Selection } from '@/components/inspector/Inspector'
import { ContradictionDecision } from '@/components/canvas/views'
import { FloatTip } from '@/components/charts/evidence'
import { PassageRef, sourcesByStance } from '@/components/shared/research'
import { analysedIds, docOf, sourceContribution } from '@/lib/visual'
import { HATCH } from './blocks'

/* ------------------------------------------------------------------ source contribution */

/**
 * Per document, side by side but never combined: distinct passages the findings cite (the bar), findings it supports,
 * words extracted from it, and the share of its words the AI read in this analysis.
 */
export function SourceContributionChart({ findings, onOpen }: { findings: Finding[]; onOpen: (sourceId: string) => void }) {
  const { project } = useWorkspace()
  const run = project.analysis?.run
  const rows = useMemo(
    () => sourceContribution(project, findings).sort((a, b) => Number(b.inRun) - Number(a.inRun) || b.passages - a.passages || a.source.id.localeCompare(b.source.id, undefined, { numeric: true })),
    [project, findings],
  )
  const max = Math.max(1, ...rows.map((r) => r.passages))
  const [tip, setTip] = useState<{ r: (typeof rows)[number]; at: { x: number; y: number } } | null>(null)
  if (rows.length === 0) return <p className="text-sm text-ink-500">No documents in this project.</p>
  const hasWords = rows.some((r) => r.words != null)
  return (
    <div data-chart="source-contribution" onMouseLeave={() => setTip(null)}>
      <div className="scroll-thin overflow-x-auto">
        <table className="w-full min-w-[640px] text-xs">
          <thead>
            <tr className="border-b border-line text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
              <th className="py-2 pr-3 font-semibold">Document</th>
              <th className="w-[38%] py-2 pr-3 font-semibold">Distinct passages cited by findings</th>
              <th className="py-2 pr-3 text-right font-semibold">Findings supported</th>
              {hasWords && <th className="py-2 pr-3 text-right font-semibold">Words extracted</th>}
              {run && <th className="py-2 text-right font-semibold">Words read by AI</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr
                key={r.source.id}
                data-contribution={r.source.id}
                className={cn('cursor-pointer border-b border-line-soft last:border-0 hover:bg-canvas/70', !r.inRun && 'text-ink-400')}
                onClick={() => onOpen(r.source.id)}
                onMouseMove={(e) => setTip({ r, at: { x: e.clientX, y: e.clientY } })}
              >
                <td className="max-w-[240px] py-1.5 pr-3">
                  <button type="button" onClick={(e) => { e.stopPropagation(); onOpen(r.source.id) }} className="flex w-full min-w-0 items-baseline gap-1.5 text-left">
                    <span className="font-mono text-[11px] font-semibold text-ink-600">{r.source.id}</span>
                    <span className={cn('truncate', r.inRun ? 'text-ink-800' : 'text-ink-400')}>{r.source.title}</span>
                  </button>
                </td>
                <td className="py-1.5 pr-3">
                  {r.inRun ? (
                    <span className="flex items-center gap-2">
                      <span className="relative block h-3 flex-1">
                        <span className="absolute inset-0 rounded-r-[4px] bg-ink-900/[0.04]" />
                        {r.passages > 0 && <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `${(r.passages / max) * 100}%`, background: '#0C6156' }} />}
                      </span>
                      <span className="tnum w-6 text-right font-semibold text-ink-900">{r.passages}</span>
                    </span>
                  ) : (
                    <span className="block h-3 rounded-[3px]" style={{ background: HATCH }} title={`Not part of ${run?.label ?? 'this analysis'}`} />
                  )}
                </td>
                <td className="tnum py-1.5 pr-3 text-right">
                  {r.inRun ? (
                    <>
                      <span className="font-semibold text-ink-900">{r.supports.length}</span>
                      {r.soleSupport.length > 0 && <span className="ml-1 text-[10.5px] text-[#8A5D0A]" title={`Only supporting document for ${r.soleSupport.join(', ')}`}>({r.soleSupport.length} sole)</span>}
                    </>
                  ) : (
                    '—'
                  )}
                </td>
                {hasWords && <td className="tnum py-1.5 pr-3 text-right text-ink-600">{r.words != null ? r.words.toLocaleString() : '—'}</td>}
                {run && <td className="tnum py-1.5 text-right text-ink-600">{!r.inRun ? 'not analysed' : r.pctWords == null ? '—' : `${r.pctWords}%`}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
        Each column is a different measure. Passages are distinct extracted passages quoted by findings (several quotations from one passage count once). &ldquo;Sole&rdquo; marks findings with no other supporting document.
        {run && rows.some((r) => !r.inRun) && ` Hatched: not part of ${run.label}.`}
      </p>
      <FloatTip at={tip?.at ?? null}>
        {tip && (
          <>
            <div className="font-medium text-ink-900">
              {tip.r.source.id} · {tip.r.source.title}
            </div>
            {tip.r.inRun ? (
              <div className="tnum mt-1">
                {tip.r.quotations} verified quotation{tip.r.quotations === 1 ? '' : 's'} from {tip.r.passages} distinct passage{tip.r.passages === 1 ? '' : 's'}
                <br />
                Supports: {tip.r.supports.join(', ') || 'no finding'}
                {tip.r.contradicts.length > 0 && (
                  <>
                    <br />
                    Conflicting quotation for: {tip.r.contradicts.join(', ')}
                  </>
                )}
              </div>
            ) : (
              <div className="mt-1">Not part of {run?.label}: none of its text was read.</div>
            )}
            <div className="mt-1 text-ink-400">Select to inspect the document.</div>
          </>
        )}
      </FloatTip>
    </div>
  )
}

/* ------------------------------------------------------------------ contradiction overview */

const resolutionChip: Record<Contradiction['resolution'], string> = {
  Unresolved: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]',
  'Under review': 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]',
  Explained: 'border-accent-200 bg-accent-50 text-accent-700',
}

/** Recorded contradictions only, grouped by the pair of documents in conflict, with the original quotations. */
export function ContradictionOverview({ findings, onSelect }: { findings: Finding[]; onSelect: (s: Selection) => void }) {
  const { project } = useWorkspace()
  const live = project.mode === 'live'
  const analysed = analysedIds(project)
  const contested = findings.filter((f) => sourcesByStance(f).contradicts.length > 0)
  const groups = useMemo(() => {
    const m = new Map<string, Contradiction[]>()
    for (const c of project.contradictions) {
      const k = [docOf(c.claimA.excerptId), docOf(c.claimB.excerptId)].sort((a, b) => a.localeCompare(b, undefined, { numeric: true })).join(' ⟷ ')
      m.set(k, [...(m.get(k) ?? []), c])
    }
    return [...m.entries()]
  }, [project.contradictions])
  const notIncluded = project.analysis?.run ? project.sources.filter((s) => !analysed.includes(s.id)).map((s) => s.id) : []

  return (
    <div data-chart="contradictions" data-count={project.contradictions.length}>
      <div className="flex flex-wrap items-stretch gap-3">
        <div className="flex min-w-[160px] items-center gap-3 rounded-md border border-line bg-canvas/50 px-3.5 py-2.5">
          <span className="tnum text-[26px] font-semibold leading-none text-ink-900" data-contradiction-count>
            {project.contradictions.length}
          </span>
          <span className="text-[11.5px] leading-snug text-ink-600">
            recorded contradiction{project.contradictions.length === 1 ? '' : 's'}
            <br />
            between comparable claims
          </span>
        </div>
        <div className="flex min-w-[160px] items-center gap-3 rounded-md border border-line bg-canvas/50 px-3.5 py-2.5">
          <span className="tnum text-[26px] font-semibold leading-none text-ink-900">{contested.length}</span>
          <span className="text-[11.5px] leading-snug text-ink-600">
            finding{contested.length === 1 ? '' : 's'} with a verified
            <br />
            conflicting quotation
          </span>
        </div>
        <p className="min-w-[220px] flex-1 self-center text-[11.5px] leading-relaxed text-ink-500">
          Only claims about the same thing, period, geography and definition are recorded as contradictions. A document that is not cited for a finding is not treated as disagreeing with it.
        </p>
      </div>

      {project.contradictions.length === 0 && (
        <p className="mt-3 rounded-md border border-dashed border-line-strong px-4 py-3 text-[12.5px] text-ink-600" data-zero-contradictions>
          Zero contradictions were recorded among the {analysed.length} document{analysed.length === 1 ? '' : 's'} analysed. That is not evidence that they agree on everything.
          {notIncluded.length > 0 && ` Documents outside this analysis (${notIncluded.join(', ')}) were not compared.`}
        </p>
      )}

      <div className="mt-4 space-y-5 empty:hidden">
        {groups.map(([pair, list]) => (
          <div key={pair}>
            <div className="mb-2 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wide text-ink-500">
              <span className="font-mono normal-case tracking-normal text-ink-800">{pair}</span>
              <span>
                {list.length} conflict{list.length === 1 ? '' : 's'}
              </span>
            </div>
            <div className="space-y-3">
              {list.map((c) => (
                <ConflictCard key={c.id} c={c} live={live} onSelect={onSelect} />
              ))}
            </div>
          </div>
        ))}
      </div>

      {contested.length > 0 && (
        <div className="mt-5">
          <h3 className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-500">Findings with a verified conflicting quotation</h3>
          <ul className="divide-y divide-line-soft rounded-md border border-line">
            {contested.map((f) => {
              const by = sourcesByStance(f)
              return (
                <li key={f.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-xs" data-contested={f.id}>
                  <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
                  <span className="min-w-0 flex-1 font-medium text-ink-900">{f.title}</span>
                  <span className="text-ink-600">
                    Supported by <span className="font-mono">{by.supports.join(', ') || 'none'}</span> · conflicting: <span className="font-mono text-[#9C3A5E]">{by.contradicts.join(', ')}</span>
                  </span>
                  <button type="button" onClick={() => onSelect({ kind: 'finding', id: f.id })} className="inline-flex items-center gap-1 font-medium text-accent-700 hover:underline">
                    <Search className="size-3" /> Inspect
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}

function ConflictCard({ c, live, onSelect }: { c: Contradiction; live: boolean; onSelect: (s: Selection) => void }) {
  const { project } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)
  const [open, setOpen] = useState(false)
  const side = (claim: Contradiction['claimA'], label: string) => {
    const ex = excerptById.get(claim.excerptId)
    const src = ex ? sourceById.get(ex.sourceId) : undefined
    return (
      <div className="min-w-0 px-4 py-3">
        <div className="flex items-baseline gap-1.5 text-[11px]">
          <span className="font-semibold text-ink-500">{label}</span>
          <span className="font-mono font-semibold text-ink-900">{docOf(claim.excerptId)}</span>
          <span className="truncate text-ink-500">{src?.title}</span>
        </div>
        <p className="mt-1 text-[13px] font-medium leading-snug text-ink-900">{claim.text}</p>
        {ex && <p className="mt-1.5 line-clamp-3 border-l-2 border-line-strong pl-2.5 font-serif text-[12.5px] italic leading-relaxed text-ink-600">“{ex.highlight || ex.text}”</p>}
        <div className="mt-2">
          <PassageRef excerptId={claim.excerptId} stance="contradicts" onOpen={() => onSelect({ kind: 'contradiction', id: c.id })} />
        </div>
      </div>
    )
  }
  const status = c.review?.status ?? c.resolution
  return (
    <article className="overflow-hidden rounded-md border border-line bg-white" data-contradiction={c.id}>
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-1 border-b border-line-soft px-4 py-2">
        <span className="font-mono text-[10.5px] text-ink-400">{c.id}</span>
        <h3 className="text-[13px] font-semibold text-ink-900">{c.title}</h3>
        <span className="ml-auto flex flex-wrap items-center gap-1.5 text-[10.5px]">
          <span className="rounded border border-line px-1.5 py-px text-ink-600">{c.severity} severity</span>
          {c.comparability === 'unclear' && <span className="rounded border border-[#F0DDB4] bg-[#FBF3E3] px-1.5 py-px text-[#8A5D0A]">Comparability not established</span>}
          {live && <span className={cn('rounded border px-1.5 py-px font-medium', resolutionChip[status])}>Analyst: {c.review ? status : 'not reviewed'}</span>}
        </span>
      </header>
      <div className="relative grid divide-y divide-line-soft md:grid-cols-2 md:divide-x md:divide-y-0">
        {side(c.claimA, 'Claim A')}
        {side(c.claimB, 'Claim B')}
        <span className="pointer-events-none absolute left-1/2 top-1/2 hidden size-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border border-line bg-white text-[10px] font-semibold text-[#9C3A5E] md:inline-flex" aria-hidden>
          vs
        </span>
      </div>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-1.5 border-t border-line-soft px-4 py-2 text-left text-[11.5px] text-ink-600 hover:bg-canvas">
        <ChevronDown className={cn('size-3.5 transition-transform', open && 'rotate-180')} />
        {live ? 'AI scope check, assessment and analyst decision' : 'AI assessment'}
      </button>
      {open && (
        <div className="border-t border-line-soft">
          {(c.scopeCheck || c.assessment) && (
            <div className="space-y-1 px-4 py-2.5 text-xs leading-relaxed text-ink-600">
              {c.scopeCheck && (
                <p>
                  <span className="font-medium text-ink-800">Period, place and definition (AI check): </span>
                  {c.scopeCheck}
                </p>
              )}
              {c.assessment && (
                <p>
                  <span className="font-medium text-ink-800">AI assessment: </span>
                  {c.assessment}
                </p>
              )}
            </div>
          )}
          {live ? <ContradictionDecision c={c} /> : <div className="border-t border-line-soft px-4 py-2 text-xs text-ink-500">Status: {c.resolution}</div>}
        </div>
      )}
    </article>
  )
}

/* ------------------------------------------------------------------ company comparison matrix */

const positionWord = { Advantage: 'relative strength', Parity: 'in line with peers', Gap: 'relative weakness' } as const

/**
 * Companies in rows, the analysis's comparison dimensions in columns. A populated cell is the saved, quotation-backed
 * assessment; anything else is shown as insufficient evidence. Cells are not normalised across companies.
 */
export function CompanyMatrix({ onSelect, compact }: { onSelect: (s: Selection) => void; compact?: boolean }) {
  const { project } = useWorkspace()
  const live = project.mode === 'live'
  const [tip, setTip] = useState<{ text: ReactNode; at: { x: number; y: number } } | null>(null)
  if (project.competitors.length === 0 || project.themes.length === 0)
    return (
      <p className="rounded-md border border-dashed border-line-strong bg-canvas/60 px-4 py-5 text-center text-sm text-ink-500" data-matrix-empty>
        The analysed documents did not contain enough quotation-backed evidence to compare companies, so no comparison is shown.
      </p>
    )
  return (
    <div data-chart="company-matrix" onMouseLeave={() => setTip(null)}>
      <div className="scroll-thin overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-xs" style={{ minWidth: 200 + project.themes.length * (compact ? 120 : 170) }}>
          <thead>
            <tr className="border-b border-line bg-canvas/60">
              <th className="sticky left-0 z-10 w-[170px] bg-[#F9FAFB] px-3 py-2 text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">Company</th>
              {project.themes.map((t) => (
                <th key={t} className="px-2 py-2 text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
                  {t}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {project.competitors.map((c) => (
              <tr key={c.id} className="border-b border-line-soft align-top last:border-0">
                <th scope="row" className="sticky left-0 z-10 bg-white px-3 py-2 text-left font-normal">
                  <button type="button" onClick={() => onSelect({ kind: 'competitor', id: c.id })} className="block max-w-[160px] text-left">
                    <span className="block truncate text-[12.5px] font-semibold text-ink-900 hover:text-accent-700">{c.name}</span>
                    {!compact && <span className="block truncate text-[10.5px] text-ink-500">{c.segment}</span>}
                  </button>
                </th>
                {project.themes.map((t) => {
                  const cell = project.matrix[c.id]?.[t]
                  const backed = !!cell && cell.sourceIds.length > 0
                  if (!backed)
                    return (
                      <td key={t} className="px-1.5 py-1.5" data-matrix-cell={`${c.id}:${t}`} data-state="insufficient">
                        <span className="flex h-full min-h-[40px] items-center rounded-md px-2.5 text-[11px] italic text-ink-400" style={{ background: 'repeating-linear-gradient(135deg,#F5F6F8 0 4px,#fff 4px 8px)' }}>
                          {cell && !live ? `${cell.label} (inferred, no cited source)` : 'Insufficient evidence'}
                        </span>
                      </td>
                    )
                  const p = positionOf(cell)
                  return (
                    <td key={t} className="px-1.5 py-1.5" data-matrix-cell={`${c.id}:${t}`} data-state="evidence">
                      <button
                        type="button"
                        onClick={() => onSelect({ kind: 'cell', competitorId: c.id, theme: t })}
                        onMouseMove={(e) =>
                          setTip({
                            text: (
                              <>
                                <div className="font-medium text-ink-900">
                                  {c.name} · {t}
                                </div>
                                <div className="mt-0.5">{cell.signal}</div>
                                <div className="mt-1 text-ink-500">
                                  Sources: {cell.sourceIds.join(', ')} · {project.benchmark ? 'computed' : live ? 'AI-assessed' : 'analyst-coded'} {positionWord[p]} within this peer set, not a measured score. Select for the quotations.
                                </div>
                              </>
                            ),
                            at: { x: e.clientX, y: e.clientY },
                          })
                        }
                        className="flex w-full flex-col gap-1 rounded-md border border-line bg-white px-2.5 py-1.5 text-left transition-colors hover:border-ink-400 focus-visible:ring-2 focus-visible:ring-accent-400"
                      >
                        <span className="text-[12px] font-semibold leading-snug text-ink-900">{cell.label}</span>
                        {!compact && <span className="line-clamp-2 text-[11px] leading-snug text-ink-600">{cell.signal}</span>}
                        <span className="flex flex-wrap items-center gap-1">
                          {cell.sourceIds.map((id) => (
                            <span key={id} className="rounded bg-ink-900/[0.05] px-1 font-mono text-[10px] font-semibold text-ink-700">
                              {id}
                            </span>
                          ))}
                          <span className="ml-auto text-[10px] text-ink-400">{positionWord[p]}</span>
                        </span>
                      </button>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
        Each populated cell is the {live ? 'AI' : 'analyst'}&rsquo;s qualitative reading of the cited passages, positioned within this peer set only; it is not a ranking, market share or measured score. Companies may report
        different metrics, periods or geographies: read the quotations before comparing along a column.
      </p>
      <FloatTip at={tip?.at ?? null}>{tip?.text}</FloatTip>
    </div>
  )
}
