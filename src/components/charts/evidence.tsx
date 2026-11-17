// Three evidence charts drawn only from the saved analysis: source coverage, the cross-source evidence heatmap and
// source-evidence frequency by theme. Every value is counted from saved passages, citations and run coverage;
// nothing is estimated. Plain React + CSS so they print, scale to phones and need no extra library.
import { useMemo, useState, type ReactNode } from 'react'
import type { Finding, FindingCategory, Project, Source, Stance } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import type { Selection } from '@/components/inspector/Inspector'

// Colours: one teal ramp for coverage stages (indexed → selected → cited); stance uses shape as well as colour,
// because teal and rose are hard to tell apart with red-green colour blindness.
const C = { track: '#E4E7EC', selected: '#2BB3A3', cited: '#0C6156', supports: '#14917F', contradicts: '#C2547A' }
const hatch = 'repeating-linear-gradient(135deg, #EEF0F3 0 4px, #FFFFFF 4px 8px)'

/* ------------------------------------------------------------ shared pieces */

function Swatch({ kind }: { kind: 'track' | 'selected' | 'cited' | 'excluded' }) {
  const style = kind === 'excluded' ? { background: hatch, border: '1px solid #D3D8E0' } : { background: C[kind] }
  return <span className="inline-block h-2.5 w-4 shrink-0 rounded-[2px]" style={style} aria-hidden />
}

export function FloatTip({ at, children }: { at: { x: number; y: number } | null; children: ReactNode }) {
  if (!at) return null
  return (
    <div
      role="tooltip"
      className="pointer-events-none fixed z-[70] max-w-[300px] rounded-md border border-line bg-white px-3 py-2 text-xs leading-relaxed text-ink-700 shadow-pop"
      style={{ left: Math.min(at.x + 14, window.innerWidth - 316), top: at.y + 14 }}
    >
      {children}
    </div>
  )
}

/** Plain explanation shown instead of a chart when the evidence cannot support one. */
export function ChartUnavailable({ children }: { children: ReactNode }) {
  return <p className="rounded-md border border-dashed border-line-strong bg-canvas/60 px-4 py-5 text-center text-sm text-ink-500">{children}</p>
}

/* ------------------------------------------------------------ Graph 1: source coverage & contribution */

export interface CoverageRow {
  source: Source
  indexed: number
  selected: number | null
  cited: number
  pctWords: number | null
  inRun: boolean
}

/** Per document: passages indexed, passages sent to the AI in the viewed analysis, and distinct passages cited. */
export function coverageRows(project: Project): CoverageRow[] {
  const run = project.analysis?.run
  const per = new Map((run?.coverage?.perDocument ?? []).map((d) => [d.id, d]))
  return project.sources.map((s) => {
    const indexed = s.passageCount ?? 0
    const inRun = !!run?.sourceIds.includes(s.id)
    const d = per.get(s.id)
    let selected: number | null = null
    let pctWords: number | null = null
    if (run) {
      if (!inRun) {
        selected = 0
        pctWords = 0
      } else if (d) {
        selected = d.passagesSelected
        pctWords = d.wordsTotal ? Math.round((1000 * d.wordsSelected) / d.wordsTotal) / 10 : 0
      } else {
        // Runs before Focused Intelligence sent every extracted passage of each selected document.
        selected = indexed
        pctWords = 100
      }
    }
    const cited = new Set(s.excerpts.map((e) => e.passageId ?? e.id)).size
    return { source: s, indexed, selected, cited, pctWords, inRun }
  })
}

export function SourceCoverageChart({ onOpen }: { onOpen?: (sourceId: string) => void }) {
  const { project } = useWorkspace()
  const run = project.analysis?.run
  const rows = useMemo(() => coverageRows(project), [project])
  const [tip, setTip] = useState<{ row: CoverageRow; at: { x: number; y: number } } | null>(null)

  if (project.sources.length === 0) return <ChartUnavailable>No documents yet. Coverage appears once documents are uploaded.</ChartUnavailable>
  if (!rows.some((r) => r.indexed > 0))
    return <ChartUnavailable>Passage-level coverage is only recorded for uploaded documents; this demonstration project has none.</ChartUnavailable>

  const max = Math.max(...rows.map((r) => r.indexed), 1)
  const inRun = rows.filter((r) => r.inRun)
  const sel = inRun.reduce((a, r) => a + (r.selected ?? 0), 0)
  const idx = rows.reduce((a, r) => a + r.indexed, 0)
  const cited = rows.reduce((a, r) => a + r.cited, 0)
  const runLabel = run ? (run.isMock ? `${run.label} (mock run, no AI)` : run.label) : null

  return (
    <div data-chart="source-coverage">
      <p className="text-[13px] leading-relaxed text-ink-700">
        {run ? (
          <>
            <strong className="font-semibold text-ink-900">{runLabel}</strong> analysed{' '}
            <strong className="font-semibold text-ink-900">
              {inRun.length} of {rows.length}
            </strong>{' '}
            uploaded documents: {sel.toLocaleString()} of {idx.toLocaleString()} indexed passages were sent to the AI, and {cited} distinct passage{cited === 1 ? '' : 's'} {cited === 1 ? 'is' : 'are'} cited in
            its findings.
          </>
        ) : (
          <>No analysis has been run yet: {idx.toLocaleString()} passages are indexed and none has been sent to the AI.</>
        )}
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-ink-600" aria-label="Legend">
        <span className="flex items-center gap-1.5">
          <Swatch kind="track" /> Uploaded and indexed
        </span>
        <span className="flex items-center gap-1.5">
          <Swatch kind="selected" /> Sent to the AI{run?.isMock ? ' (mock provider)' : ''}
        </span>
        <span className="flex items-center gap-1.5">
          <Swatch kind="cited" /> Cited in findings
        </span>
        {run && rows.some((r) => !r.inRun) && (
          <span className="flex items-center gap-1.5">
            <Swatch kind="excluded" /> Not part of {run.label}
          </span>
        )}
        <span className="ml-auto text-ink-400">Bar length: extracted passages</span>
      </div>
      <ul className="mt-3 space-y-1.5" onMouseLeave={() => setTip(null)}>
        {rows.map((r) => {
          const w = (n: number) => `${(n / max) * 100}%`
          return (
            <li key={r.source.id}>
              <button
                type="button"
                data-coverage-row={r.source.id}
                onClick={() => onOpen?.(r.source.id)}
                onMouseMove={(e) => setTip({ row: r, at: { x: e.clientX, y: e.clientY } })}
                className="grid w-full grid-cols-[minmax(0,1fr)] items-center gap-x-3 gap-y-1 rounded-md px-1.5 py-1 text-left transition-colors hover:bg-canvas sm:grid-cols-[minmax(150px,220px)_minmax(0,1fr)_minmax(150px,auto)]"
              >
                <span className="flex min-w-0 items-baseline gap-1.5 text-xs">
                  <span className="font-mono text-[11px] text-ink-500">{r.source.id}</span>
                  <span className="truncate text-ink-800">{r.source.title}</span>
                </span>
                <span className="relative block h-3.5" aria-hidden>
                  <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: w(r.indexed), background: run && !r.inRun ? hatch : C.track, boxShadow: run && !r.inRun ? 'inset 0 0 0 1px #D3D8E0' : undefined }} />
                  {!!r.selected && <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: w(r.selected), background: C.selected }} />}
                  {r.cited > 0 && <span className="absolute inset-y-[3px] left-0 rounded-r-[3px]" style={{ width: `max(4px, ${w(r.cited)})`, background: C.cited }} />}
                </span>
                <span className="tnum text-[11px] text-ink-600 sm:text-right">
                  {r.indexed.toLocaleString()} indexed ·{' '}
                  {r.selected === null ? 'not analysed yet' : r.inRun ? `${r.selected.toLocaleString()} sent (${r.pctWords}% of words)` : <span className="text-ink-400">not in {run!.label}</span>}
                  {r.inRun && <> · {r.cited} cited</>}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
      <FloatTip at={tip?.at ?? null}>
        {tip && (
          <>
            <div className="font-medium text-ink-900">
              {tip.row.source.id} · {tip.row.source.title}
            </div>
            <div className="tnum mt-1">
              Indexed passages: {tip.row.indexed.toLocaleString()}
              {tip.row.source.wordCount != null && ` (${tip.row.source.wordCount.toLocaleString()} words)`}
              <br />
              {tip.row.selected === null
                ? 'No analysis yet.'
                : tip.row.inRun
                  ? `Sent to the AI: ${tip.row.selected.toLocaleString()} passages, ${tip.row.pctWords}% of the words`
                  : `Not part of ${run!.label}: none of its text was read.`}
              {tip.row.inRun && (
                <>
                  <br />
                  Distinct passages cited in findings: {tip.row.cited}
                </>
              )}
            </div>
            <div className="mt-1 text-ink-400">Select to inspect its passages.</div>
          </>
        )}
      </FloatTip>
    </div>
  )
}

/* ------------------------------------------------------------ Graph 2: cross-source evidence heatmap */

type Cell = { stance: Stance; n: number; excerptId: string }[]

function Glyph({ stance, n }: { stance: Stance; n: number }) {
  if (stance === 'supports')
    return (
      <span className="tnum inline-flex size-[22px] items-center justify-center rounded-[4px] text-[11px] font-semibold text-white" style={{ background: C.supports }}>
        {n}
      </span>
    )
  if (stance === 'contradicts')
    return (
      <span className="relative inline-flex size-[22px] items-center justify-center" aria-hidden>
        <span className="absolute size-[16px] rotate-45 rounded-[2px]" style={{ background: C.contradicts }} />
        <span className="tnum relative text-[11px] font-semibold text-white">{n}</span>
      </span>
    )
  return <span className="tnum inline-flex size-[22px] items-center justify-center rounded-full border-2 border-ink-400 bg-white text-[10.5px] font-semibold text-ink-700">{n}</span>
}

const stanceText: Record<Stance, string> = { supports: 'supporting', contradicts: 'verified contradicting', context: 'context' }

export function EvidenceHeatmap({ onSelect, findings }: { onSelect: (s: Selection) => void; findings?: Finding[] }) {
  const { project, verification } = useWorkspace()
  const run = project.analysis?.run
  const rows = findings ?? project.findings
  const cols = useMemo(
    () => [...project.sources].sort((a, b) => Number(!!run && !run.sourceIds.includes(a.id)) - Number(!!run && !run.sourceIds.includes(b.id)) || a.id.localeCompare(b.id, undefined, { numeric: true })),
    [project.sources, run],
  )
  const [tip, setTip] = useState<{ text: ReactNode; at: { x: number; y: number } } | null>(null)
  if (rows.length === 0) return <ChartUnavailable>The analysis produced no findings, so there is no evidence to map.</ChartUnavailable>

  const cell = (f: Finding, sid: string): Cell => {
    const links = f.evidence.filter((e) => e.excerptId.split('-')[0] === sid)
    return (['supports', 'contradicts', 'context'] as Stance[])
      .map((stance) => {
        const l = links.filter((e) => e.stance === stance)
        return { stance, n: l.length, excerptId: l[0]?.excerptId ?? '' }
      })
      .filter((x) => x.n > 0)
  }
  const excluded = (sid: string) => !!run && !run.sourceIds.includes(sid)

  return (
    <div data-chart="evidence-heatmap" onMouseLeave={() => setTip(null)}>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-ink-600" aria-label="Legend">
        <span className="flex items-center gap-1.5">
          <Glyph stance="supports" n={1} /> Supporting quotations (count)
        </span>
        <span className="flex items-center gap-1.5">
          <Glyph stance="contradicts" n={1} /> Verified contradicting quotation
        </span>
        <span className="flex items-center gap-1.5">
          <Glyph stance="context" n={1} /> Context only
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-flex size-[22px] items-center justify-center">
            <span className="size-1.5 rounded-full bg-ink-300" />
          </span>
          No recorded evidence
        </span>
        {run && cols.some((s) => excluded(s.id)) && (
          <span className="flex items-center gap-1.5">
            <span className="inline-block size-[22px] rounded-[4px] border border-line-strong" style={{ background: hatch }} /> Not part of {run.label}
          </span>
        )}
      </div>
      <p className="mt-2 text-[11px] text-ink-500">A blank cell means the analysis cited nothing from that document for the finding. It is not evidence that the document disagrees.</p>
      <div className="scroll-thin mt-3 overflow-x-auto rounded-md border border-line">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-line bg-canvas/60">
              <th className="sticky left-0 z-10 min-w-[220px] bg-[#F9FAFB] px-3 py-2 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">Finding</th>
              {cols.map((s) => (
                <th key={s.id} scope="col" className={cn('w-11 px-0 py-2 text-center', excluded(s.id) && 'opacity-60')}>
                  <button
                    onClick={() => onSelect({ kind: 'source', id: s.id })}
                    onMouseMove={(e) => setTip({ text: `${s.id} · ${s.title}${excluded(s.id) ? ` · not part of ${run!.label}` : ''}`, at: { x: e.clientX, y: e.clientY } })}
                    className="font-mono text-[10.5px] font-semibold text-ink-600 hover:text-accent-700"
                  >
                    {s.id}
                  </button>
                </th>
              ))}
              <th className="min-w-[96px] px-3 py-2 text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">Documents</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => {
              const st = verification(f.id).status
              const supporting = new Set(f.evidence.filter((e) => e.stance === 'supports').map((e) => e.excerptId.split('-')[0])).size
              return (
                <tr key={f.id} data-heat-row={f.id} className={cn('group border-b border-line-soft last:border-0', st === 'rejected' && 'opacity-50')}>
                  <th scope="row" className="sticky left-0 z-10 bg-white px-3 py-1.5 text-left font-normal group-hover:bg-[#FAFBFC]">
                    <button onClick={() => onSelect({ kind: 'finding', id: f.id })} className="flex w-full items-center gap-2 text-left">
                      <span className="font-mono text-2xs text-ink-400">{f.id}</span>
                      <span className="line-clamp-1 text-[12.5px] font-medium text-ink-800 hover:text-accent-700">{f.title}</span>
                    </button>
                  </th>
                  {cols.map((s) => {
                    if (excluded(s.id))
                      return (
                        <td key={s.id} className="px-0 py-1.5 text-center" style={{ background: hatch }} onMouseMove={(e) => setTip({ text: `${s.id} was not part of ${run!.label}.`, at: { x: e.clientX, y: e.clientY } })}>
                          <span className="sr-only">not analysed</span>
                        </td>
                      )
                    const c = cell(f, s.id)
                    if (!c.length)
                      return (
                        <td key={s.id} className="px-0 py-1.5 text-center" onMouseMove={(e) => setTip({ text: `${f.id} · ${s.id}: no quotation recorded. This is not evidence of disagreement.`, at: { x: e.clientX, y: e.clientY } })}>
                          <span className="inline-block size-1.5 rounded-full bg-ink-300" aria-label="no recorded evidence" />
                        </td>
                      )
                    return (
                      <td key={s.id} className="px-0 py-1.5 text-center">
                        <button
                          data-heat-cell={`${f.id}:${s.id}`}
                          onClick={() => onSelect({ kind: 'evidence', findingId: f.id, excerptId: c[0].excerptId })}
                          onMouseMove={(e) =>
                            setTip({
                              text: (
                                <>
                                  <div className="font-medium text-ink-900">
                                    {f.id} · {s.id}
                                  </div>
                                  {c.map((x) => `${x.n} ${stanceText[x.stance]} quotation${x.n === 1 ? '' : 's'}`).join(', ')}. Select to read the passage.
                                </>
                              ),
                              at: { x: e.clientX, y: e.clientY },
                            })
                          }
                          aria-label={`${f.id} ${s.id}: ${c.map((x) => `${x.n} ${stanceText[x.stance]}`).join(', ')}`}
                          className="inline-flex items-center gap-0.5 rounded-md p-0.5 hover:bg-ink-900/[0.05] focus-visible:ring-2"
                        >
                          {c.map((x) => (
                            <Glyph key={x.stance} stance={x.stance} n={x.n} />
                          ))}
                        </button>
                      </td>
                    )
                  })}
                  <td className="tnum whitespace-nowrap px-3 py-1.5 text-xs text-ink-600">{supporting} supporting</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <FloatTip at={tip?.at ?? null}>{tip?.text}</FloatTip>
    </div>
  )
}

/* ------------------------------------------------------------ Graph 3: source-evidence frequency by theme */

export interface ThemeRow {
  theme: FindingCategory
  documents: string[]
  findings: Finding[]
}

/** Distinct documents with verified supporting quotations per theme (finding category). One document counts once. */
export function themeRows(findings: Finding[]): ThemeRow[] {
  const m = new Map<FindingCategory, ThemeRow>()
  for (const f of findings) {
    const row = m.get(f.category) ?? { theme: f.category, documents: [], findings: [] }
    row.findings.push(f)
    for (const e of f.evidence) {
      const sid = e.excerptId.split('-')[0]
      if (e.stance === 'supports' && !row.documents.includes(sid)) row.documents.push(sid)
    }
    m.set(f.category, row)
  }
  return [...m.values()]
    .map((r) => ({ ...r, documents: r.documents.sort((a, b) => a.localeCompare(b, undefined, { numeric: true })) }))
    .sort((a, b) => b.documents.length - a.documents.length || b.findings.length - a.findings.length)
}

export function ThemeEvidenceChart({ onSelect }: { onSelect: (s: Selection) => void }) {
  const { project, verification } = useWorkspace()
  const run = project.analysis?.run
  const findings = project.findings.filter((f) => verification(f.id).status !== 'rejected')
  const rows = themeRows(findings)
  const analysed = run?.sourceIds.length ?? project.sources.length
  const [tip, setTip] = useState<{ row: ThemeRow; at: { x: number; y: number } } | null>(null)

  return (
    <div data-chart="theme-evidence">
      <p className="text-[13px] leading-relaxed text-ink-700">
        <strong className="font-semibold text-ink-900">Source-evidence frequency, not market data.</strong> Each bar counts the distinct analysed documents with a verified supporting quotation for
        findings in that theme. Several passages from one document count once. It shows how widely a theme is evidenced, not its size or growth.
      </p>
      <p className="mt-1.5 text-[11px] text-ink-500">
        A market timeline is not shown: the saved analysis contains no structured, dated and comparable values, and Meridian Intelligence does not extract numbers from free text to plot them.
      </p>
      {rows.length === 0 ? (
        <div className="mt-3">
          <ChartUnavailable>No findings with verified supporting quotations, so there is nothing to count.</ChartUnavailable>
        </div>
      ) : (
        <ul className="mt-4 space-y-2" onMouseLeave={() => setTip(null)}>
          {rows.map((r) => (
            <li
              key={r.theme}
              data-theme-row={r.theme}
              className="grid grid-cols-[minmax(0,1fr)] items-center gap-x-3 gap-y-1 sm:grid-cols-[130px_minmax(0,1fr)_minmax(150px,auto)]"
              onMouseMove={(e) => setTip({ row: r, at: { x: e.clientX, y: e.clientY } })}
            >
              <span className="text-xs font-medium text-ink-800">{r.theme}</span>
              <span className="relative block h-3.5" aria-hidden>
                <span className="absolute inset-0 rounded-r-[4px] bg-ink-900/[0.04]" />
                {r.documents.length > 0 && <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `${(r.documents.length / Math.max(analysed, 1)) * 100}%`, background: C.selected }} />}
              </span>
              <span className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[11px] text-ink-600 sm:justify-end">
                <span className="tnum">
                  {r.documents.length} of {analysed} documents{r.documents.length ? ` (${r.documents.join(', ')})` : ''}
                </span>
                <span className="text-ink-300">·</span>
                {r.findings.map((f) => (
                  <button key={f.id} onClick={() => onSelect({ kind: 'finding', id: f.id })} className="rounded border border-line bg-white px-1 font-mono text-[10px] text-ink-700 hover:border-ink-400">
                    {f.id}
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ul>
      )}
      <FloatTip at={tip?.at ?? null}>
        {tip && (
          <>
            <div className="font-medium text-ink-900">{tip.row.theme}</div>
            {tip.row.documents.length} of {analysed} analysed documents with verified supporting quotations
            {tip.row.documents.length ? `: ${tip.row.documents.join(', ')}` : ''}. Findings: {tip.row.findings.map((f) => f.id).join(', ')}.
          </>
        )}
      </FloatTip>
    </div>
  )
}
