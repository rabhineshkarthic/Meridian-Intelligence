import { ArrowRight, FlaskConical, RotateCcw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button } from '@/components/ui/primitives'
import { AnalysisGate } from '@/components/shared/live'
import { Inspector, type Selection } from '@/components/inspector/Inspector'
import { Block, CoverageStatement, Nothing, PassageRef, StageHeader, coverageFacts } from '@/components/shared/research'
import { RESILIENCE_ORDER, ResilienceBadge, ResilienceTally, resilienceFill, useScenario } from '@/components/stress/StressTest'
import { byImpact, documentInfluence, resilienceLabel, type FindingStress, type Resilience } from '@/lib/stressTest'
import { Card, More, StackedBar } from '@/components/visual/blocks'
import { EvidenceNetwork } from '@/components/visual/EvidenceNetwork'

export type AnalysisView = 'overview' | 'map' | 'compare' | 'gaps' | 'stress'

const TABS: [AnalysisView, string, string][] = [
  ['overview', '/analysis', 'Overview'],
  ['map', '/analysis?view=map', 'Evidence Map'],
  ['compare', '/analysis?view=compare', 'Compare Sources'],
  ['gaps', '/analysis?view=gaps', 'Evidence Gaps'],
  ['stress', '/analysis/stress-test', 'Stress Test'],
]

/** Tabs under the Cross-Source Analysis header. Every view reads the same saved analysis. */
export function AnalysisTabs({ current }: { current: AnalysisView }) {
  return (
    <nav className="-mb-px flex gap-5 overflow-x-auto text-[13px]" aria-label="Cross-Source Analysis views" data-analysis-tabs>
      {TABS.map(([k, to, label]) => (
        <Link
          key={k}
          to={to}
          aria-current={current === k ? 'page' : undefined}
          data-tab={k}
          className={cn('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 pb-2.5 transition-colors', current === k ? 'border-navy-900 font-medium text-ink-900' : 'border-transparent text-ink-500 hover:border-ink-300 hover:text-ink-900')}
        >
          {k === 'stress' && <FlaskConical className="size-3.5" />}
          {label}
        </Link>
      ))}
    </nav>
  )
}

/** Stage 2, Evidence Stress Test: how much each finding's recorded support depends on particular documents. */
export default function EvidenceStressTest() {
  return (
    <AnalysisGate page="the Evidence Stress Test" banner={false}>
      <StressInner />
    </AnalysisGate>
  )
}

function StressInner() {
  const { project } = useWorkspace()
  const sc = useScenario()
  const [selection, setSelection] = useState<Selection | null>(null)
  const [onlyAffected, setOnlyAffected] = useState(false)
  useEffect(() => setSelection(null), [project.id])
  const facts = coverageFacts(project)
  const run = project.analysis?.run
  const runLabel = run?.label ?? 'this analysis'
  const active = sc.excluded.size > 0
  const influence = documentInfluence(project, sc.rows.map((r) => r.finding))
  const notInRun = project.sources.filter((s) => !sc.analysed.includes(s.id))
  const rows = active ? byImpact(sc.rows) : sc.rows
  const affected = sc.rows.filter((r) => r.weakened).length
  const excludedList = sc.analysed.filter((id) => sc.excluded.has(id))
  const maxSupports = Math.max(0, ...influence.map((d) => d.supports.length))
  const chartRows = onlyAffected && active ? rows.filter((r) => r.weakened || r.contradictsAfter.length !== r.contradictsBefore.length) : rows

  return (
    <div className="min-h-full bg-canvas">
      <StageHeader
        stage={2}
        title="Evidence Stress Test"
        description="Set documents aside to see which findings keep their recorded support. Deterministic recount of the saved citations: nothing is deleted, no AI is called and the saved analysis is not changed."
        actions={
          <>
            <Button onClick={sc.restore} disabled={!active} data-restore>
              <RotateCcw /> Restore all documents
            </Button>
            <Link to={`/brief?resilience=1${sc.query ? `&${sc.query}` : ''}`}>
              <Button variant="primary">
                Preview in Intelligence Brief <ArrowRight />
              </Button>
            </Link>
          </>
        }
      >
        <AnalysisTabs current="stress" />
      </StageHeader>

      <div className={cn('mx-auto max-w-[1440px] space-y-5 px-4 py-5 transition-[padding] sm:px-6', selection && '2xl:pr-[460px]')}>
        <div className="flex flex-wrap items-start gap-x-6 gap-y-2 rounded-lg border border-navy-800 bg-navy-900 px-4 py-3 text-white" data-scenario-banner>
          <div className="min-w-[240px] flex-1">
            <div className="text-[10.5px] font-semibold uppercase tracking-[0.14em] text-accent-400">{active ? 'Scenario' : 'Original analysis'}</div>
            <p className="mt-1 text-[13.5px] leading-relaxed text-navy-300">
              {active ? (
                <>
                  <span className="font-semibold text-white">{excludedList.join(', ')}</span> set aside. {affected} of {sc.rows.length} finding{sc.rows.length === 1 ? '' : 's'} lose supporting documents. This is a what-if view of {runLabel}, not a
                  new analysis; it shows how the recorded support changes, not whether a finding is true.
                </>
              ) : (
                <>All {sc.analysed.length} documents of {runLabel} are included. Select a document below to set it aside.</>
              )}
            </p>
          </div>
          <span className="shrink-0 rounded border border-white/15 px-2 py-1 text-[11px] text-navy-300">No AI call · saved analysis unchanged</span>
        </div>

        {/* A. Source exclusion controls */}
        <Card title={`Documents in ${runLabel}`} note="Select a document to set it aside; select again to include it." actions={<span className="tnum text-[11px] text-ink-500">{sc.analysed.length - excludedList.length} of {sc.analysed.length} included</span>}>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4" data-stress-documents>
            {influence.map((d) => {
              const off = sc.excluded.has(d.id)
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => sc.toggle(d.id)}
                  aria-pressed={!off}
                  aria-label={`${off ? 'Include' : 'Set aside'} ${d.id} ${d.title}`}
                  data-stress-toggle={d.id}
                  data-included={off ? 'false' : 'true'}
                  className={cn(
                    'flex min-w-0 items-start gap-2.5 rounded-md border px-3 py-2.5 text-left transition-colors focus-visible:ring-2 focus-visible:ring-accent-400',
                    off ? 'border-dashed border-ink-300 bg-[repeating-linear-gradient(135deg,#F4F5F7_0_6px,#fff_6px_12px)]' : 'border-accent-200 bg-white hover:border-accent-400',
                  )}
                >
                  <span className={cn('mt-0.5 inline-flex h-4 w-7 shrink-0 items-center rounded-full p-0.5 transition-colors', off ? 'bg-ink-300' : 'bg-accent-500')} aria-hidden>
                    <span className={cn('size-3 rounded-full bg-white shadow transition-transform', off ? 'translate-x-0' : 'translate-x-3')} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-baseline gap-1.5">
                      <span className={cn('font-mono text-xs font-semibold', off ? 'text-ink-400 line-through' : 'text-ink-900')}>{d.id}</span>
                      <span className={cn('truncate text-[12.5px]', off ? 'text-ink-400' : 'text-ink-800')} title={d.title}>
                        {d.title}
                      </span>
                    </span>
                    <span className="mt-1 flex flex-wrap items-center gap-1 text-[10.5px]">
                      <span className="rounded bg-ink-900/[0.05] px-1.5 py-px text-ink-600">
                        supports <span className="tnum font-semibold text-ink-900">{d.supports.length}</span> finding{d.supports.length === 1 ? '' : 's'}
                      </span>
                      {d.soleSupport.length > 0 && <span className="rounded bg-[#FBF3E3] px-1.5 py-px text-[#8A5D0A]">only support: {d.soleSupport.join(', ')}</span>}
                      {d.contradictions > 0 && <span className="rounded bg-[#EEF0FC] px-1.5 py-px text-[#3B46B0]">{d.contradictions} conflict{d.contradictions === 1 ? '' : 's'}</span>}
                      {d.supports.length > 0 && d.supports.length === maxSupports && <span className="rounded bg-navy-900 px-1.5 py-px font-medium text-white">most cited</span>}
                      {d.supports.length === 0 && d.contradictions === 0 && <span className="text-ink-400">cited by no finding</span>}
                    </span>
                  </span>
                </button>
              )
            })}
          </div>
          {notInRun.length > 0 && <p className="mt-2.5 text-[11.5px] text-ink-500">Not part of {runLabel}: {notInRun.map((s) => s.id).join(', ')}. The analysis did not use them, so setting them aside would change nothing.</p>}
        </Card>

        {/* C. Resilience distribution */}
        <Card title="Resilience distribution" note="Findings by the recorded support that remains. Counts are findings.">
          <div className="space-y-3" data-resilience-bars>
            <ResilienceRow label="Original analysis" tally={sc.before} />
            {active && <ResilienceRow label="This scenario" tally={sc.after} />}
          </div>
          <div className="mt-4">
            <ResilienceTally before={sc.before} after={sc.after} active={active} />
          </div>
          <p className="mt-2 text-[11px] text-ink-500">Each tile&rsquo;s top edge is its colour in the bars above.{active ? ' Struck-through numbers are the original analysis.' : ''}</p>
        </Card>

        {/* B + D. Before and after, most affected first */}
        <Card
          title="Supporting documents per finding"
          note={active ? 'Before and after, most affected first. One square per distinct supporting document; hatched squares are set aside.' : 'One square per distinct document with a verified supporting quotation.'}
          actions={
            active && affected > 0 ? (
              <label className="flex items-center gap-1.5 text-[11.5px] text-ink-600">
                <input type="checkbox" checked={onlyAffected} onChange={(e) => setOnlyAffected(e.target.checked)} className="accent-[#14917F]" data-only-affected />
                Affected only ({affected})
              </label>
            ) : undefined
          }
        >
          {sc.rows.length === 0 ? (
            <Nothing>{runLabel} has no findings to test.</Nothing>
          ) : (
            <BeforeAfter rows={chartRows} active={active} excluded={sc.excluded} open={setSelection} />
          )}
        </Card>

        {/* E. Network with set-aside documents dimmed */}
        <Card title="Evidence network in this scenario" note="Set-aside documents and their links are dimmed. Lines are recorded quotations only.">
          {sc.analysed.length >= 2 ? (
            <EvidenceNetwork findings={project.findings} onSelect={setSelection} excluded={sc.excluded} />
          ) : (
            <p className="text-sm text-ink-500">With {sc.analysed.length} analysed document there are no cross-source links to draw.</p>
          )}
        </Card>

        <Block id="conflicts" title="Recorded conflicts" count={sc.contradictions.length} note="Only the contradictions verified in the saved analysis. None are inferred.">
          {sc.contradictions.length === 0 ? (
            <Nothing>No verified contradictions were recorded in {runLabel}, so there are no conflicts to test. That is not evidence that the documents agree.</Nothing>
          ) : (
            <ul className="divide-y divide-line-soft">
              {sc.contradictions.map(({ contradiction: c, sides, excludedSides }) => (
                <li key={c.id} className="px-4 py-3" data-conflict={c.id}>
                  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                    <span className="font-mono text-xs text-ink-400">{c.id}</span>
                    <button onClick={() => setSelection({ kind: 'contradiction', id: c.id })} className="text-left text-sm font-semibold text-ink-900 hover:underline">
                      {c.title}
                    </button>
                    <span className="font-mono text-xs text-ink-500">
                      {sides[0]} vs {sides[1]}
                    </span>
                    {c.comparability === 'unclear' && <span className="text-xs text-[#8A5D0A]">Comparability unclear</span>}
                    {c.review && <span className="text-xs text-ink-500">Analyst: {c.review.status}</span>}
                  </div>
                  <p className={cn('mt-1.5 text-[13px] leading-relaxed', excludedSides.length ? 'text-[#3B46B0]' : 'text-ink-700')} data-conflict-state={excludedSides.length ? 'not-represented' : 'represented'}>
                    {excludedSides.length
                      ? `Not represented in this scenario: ${excludedSides.join(' and ')} ${excludedSides.length === 1 ? 'is' : 'are'} set aside. The conflict is not resolved; it is outside the selected evidence.`
                      : 'Still represented: both documents are included.'}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Block>

        <More summary={<>Finding-by-finding detail <span className="tnum font-normal text-ink-500">{sc.rows.length}</span></>} testId="stress-detail">
          <ul className="divide-y divide-line-soft">
            {rows.map((r) => (
              <FindingRow key={r.finding.id} r={r} excluded={sc.excluded} active={active} open={setSelection} />
            ))}
          </ul>
          {sc.rejected > 0 && <p className="border-t border-line-soft px-4 py-2.5 text-xs text-ink-500">{sc.rejected} finding{sc.rejected === 1 ? '' : 's'} rejected by an analyst {sc.rejected === 1 ? 'is' : 'are'} not counted.</p>}
        </More>

        <More summary="Limits of this test" testId="stress-limits">
          <ul className="list-disc space-y-1.5 px-4 py-3 pl-9 text-[13px] leading-relaxed text-ink-700">
            <li>It recounts the citations saved with {runLabel}. It does not re-read the documents or re-run the AI, so it cannot find support that the analysis did not record.</li>
            <li>&ldquo;No recorded support remaining&rdquo; means the documents left contain no recorded quotation for that finding. It does not mean the finding is false.</li>
            <li>Counts are distinct documents. Provenance is not recorded, so two reports repeating one study count as two documents: treat them as distinct, not necessarily independent.</li>
            {facts?.focused && <li>{runLabel} used focused reading: passages not sent to the AI were never read, so the documents may hold more evidence than is recorded here.</li>}
            {facts && facts.notIncluded.length > 0 && <li>Documents outside {runLabel} ({facts.notIncluded.join(', ')}) contribute nothing to these counts.</li>}
          </ul>
          {project.mode === 'live' && <CoverageStatement className="mx-4 mb-4 shadow-none" />}
        </More>
      </div>

      <Inspector selection={selection} onSelect={setSelection} onClose={() => setSelection(null)} />
    </div>
  )
}

function ResilienceRow({ label, tally }: { label: string; tally: Record<Resilience, number> }) {
  return (
    <div className="grid items-center gap-x-3 gap-y-1 sm:grid-cols-[120px_minmax(0,1fr)]" data-resilience-row={label}>
      <span className="text-xs font-medium text-ink-700">{label}</span>
      <StackedBar
        label={label}
        unit="findings"
        height={14}
        legend={false}
        segments={RESILIENCE_ORDER.filter((r) => r !== 'nodata' || tally.nodata > 0).map((r) => ({ key: r, label: resilienceLabel[r], n: tally[r], color: resilienceFill[r] }))}
      />
    </div>
  )
}

/** Each finding's supporting documents as squares: kept (filled) and set aside (hatched), with the change in count. */
function BeforeAfter({ rows, active, excluded, open }: { rows: FindingStress[]; active: boolean; excluded: Set<string>; open: (s: Selection) => void }) {
  const max = Math.max(1, ...rows.map((r) => r.supportsBefore.length + r.contradictsBefore.length))
  return (
    <div data-chart="before-after">
      <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-ink-600">
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-3 rounded-[2px] bg-accent-500" /> Supporting document kept
        </span>
        {active && (
          <span className="flex items-center gap-1.5">
            <span className="h-3 w-3 rounded-[2px] border border-dashed border-[#C2547A]" style={{ background: 'repeating-linear-gradient(135deg,#FBEEF3 0 2px,#fff 2px 4px)' }} /> Supporting document set aside
          </span>
        )}
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rotate-45 rounded-[1px] bg-[#4F5BD5]" /> Conflicting document
        </span>
      </div>
      <ul className="divide-y divide-line-soft">
        {rows.map((r) => {
          const lost = r.supportsBefore.length - r.supportsAfter.length
          return (
            <li key={r.finding.id} className={cn('grid items-center gap-x-3 gap-y-1.5 py-2 sm:grid-cols-[minmax(0,1fr)_minmax(200px,28%)_auto]', r.weakened && 'bg-[#FFFCF5]')} data-stress-finding={r.finding.id} data-before={r.supportsBefore.length} data-after={r.supportsAfter.length} data-category={r.after}>
              <button type="button" onClick={() => open({ kind: 'finding', id: r.finding.id })} className="flex min-w-0 items-baseline gap-2 text-left">
                <span className="font-mono text-[10.5px] text-ink-400">{r.finding.id}</span>
                <span className="truncate text-[12.5px] font-medium text-ink-900 hover:underline">{r.finding.title}</span>
              </button>
              <span className="flex items-center gap-[3px]" style={{ minWidth: max * 17 }}>
                {r.supportsBefore.map((id) => {
                  const off = excluded.has(id)
                  const ex = r.finding.evidence.find((e) => e.stance === 'supports' && e.excerptId.split('-')[0] === id)
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => ex && open({ kind: 'evidence', findingId: r.finding.id, excerptId: ex.excerptId })}
                      title={`${id}: ${off ? 'set aside' : 'kept'} · select to read the quotation`}
                      aria-label={`${id} ${off ? 'set aside' : 'kept'}`}
                      data-square={`${r.finding.id}:${id}`}
                      data-off={off ? '1' : undefined}
                      className={cn('inline-flex h-[18px] min-w-[30px] items-center justify-center rounded-[3px] px-1 font-mono text-[9.5px] font-semibold', off ? 'border border-dashed border-[#C2547A] text-[#9C3A5E] line-through' : 'bg-accent-500 text-white hover:bg-accent-600')}
                      style={off ? { background: 'repeating-linear-gradient(135deg,#FBEEF3 0 2px,#fff 2px 4px)' } : undefined}
                    >
                      {id}
                    </button>
                  )
                })}
                {r.contradictsBefore.map((id) => (
                  <span key={`x${id}`} title={`${id}: conflicting quotation${excluded.has(id) ? ', set aside' : ''}`} className={cn('ml-1 inline-flex items-center gap-1 font-mono text-[9.5px] font-semibold text-[#3B46B0]', excluded.has(id) && 'opacity-40 line-through')}>
                    <span className="size-2.5 rotate-45 rounded-[1px] bg-[#4F5BD5]" aria-hidden />
                    {id}
                  </span>
                ))}
                {r.supportsBefore.length === 0 && r.contradictsBefore.length === 0 && <span className="text-[11px] text-ink-400">no verified quotation</span>}
              </span>
              <span className="flex items-center justify-end gap-2">
                <span className="tnum whitespace-nowrap text-[11.5px] text-ink-600">
                  {active && lost > 0 ? (
                    <>
                      {r.supportsBefore.length} → <span className="font-semibold text-ink-900">{r.supportsAfter.length}</span> <span className="font-semibold text-[#9C3A5E]">(−{lost})</span>
                    </>
                  ) : (
                    <>
                      <span className="font-semibold text-ink-900">{r.supportsAfter.length}</span> doc{r.supportsAfter.length === 1 ? '' : 's'}
                    </>
                  )}
                </span>
                <ResilienceBadge r={r.after} />
              </span>
            </li>
          )
        })}
      </ul>
      <p className="mt-2 text-[11px] text-ink-500">Losing every recorded supporting document does not make a finding false: it means the documents left contain no recorded quotation for it.</p>
    </div>
  )
}

function DocChips({ before, after, label }: { before: string[]; after: string[]; label: string }) {
  if (!before.length) return null
  return (
    <span className="inline-flex flex-wrap items-center gap-1" aria-label={label}>
      {before.map((id) => {
        const kept = after.includes(id)
        return (
          <span key={id} className={cn('rounded border px-1.5 py-px font-mono text-[11px] font-semibold', kept ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-dashed border-ink-300 text-ink-400 line-through')} title={kept ? `${id} included` : `${id} set aside`}>
            {id}
          </span>
        )
      })}
    </span>
  )
}

function FindingRow({ r, excluded, active, open }: { r: FindingStress; excluded: Set<string>; active: boolean; open: (s: Selection) => void }) {
  const f = r.finding
  const n = (k: number) => `${k} document${k === 1 ? '' : 's'}`
  return (
    <li className={cn('px-4 py-3', r.weakened && 'bg-[#FFFCF5]')} data-stress-detail={f.id}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <span className="font-mono text-xs text-ink-400">{f.id}</span>
        <button onClick={() => open({ kind: 'finding', id: f.id })} className="min-w-0 text-left text-sm font-semibold text-ink-900 hover:underline">
          {f.title}
        </button>
        <span className="ml-auto flex flex-wrap items-center gap-1.5">
          {active && r.before !== r.after && (
            <>
              <ResilienceBadge r={r.before} className="opacity-60" />
              <span className="text-ink-300" aria-hidden>→</span>
            </>
          )}
          <ResilienceBadge r={r.after} />
        </span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
        <span className="text-ink-600">
          Supporting documents:{' '}
          <span className="tnum font-semibold text-ink-900">{active && r.lost.length ? `${r.supportsBefore.length} → ${n(r.supportsAfter.length)}` : n(r.supportsBefore.length)}</span>
        </span>
        <DocChips before={r.supportsBefore} after={r.supportsAfter} label="Supporting documents" />
        {r.contradictsBefore.length > 0 && (
          <span className="flex items-center gap-1.5 text-ink-600">
            Contradicted by <DocChips before={r.contradictsBefore} after={r.contradictsAfter} label="Contradicting documents" />
          </span>
        )}
      </div>
      {r.after === 'none' && (
        <p className="mt-1.5 text-xs text-[#9C3A5E]">The included documents contain no recorded quotation for this finding. This does not show that it is false.</p>
      )}
      {r.after === 'nodata' && <p className="mt-1.5 text-xs text-ink-500">No verified citation was saved for this finding, so its dependence on documents cannot be assessed.</p>}
      {active && r.contradictsBefore.length > 0 && r.contradictsAfter.length === 0 && (
        <p className="mt-1.5 text-xs text-[#3B46B0]">The contradicting document is set aside, so the recorded conflict is not represented here. It has not been resolved.</p>
      )}
      <div className="mt-2 flex flex-wrap gap-1.5">
        {f.evidence.map((e) => {
          const off = excluded.has(e.excerptId.split('-')[0])
          return (
            <span key={e.excerptId} className={cn(off && 'opacity-40')} title={off ? 'Set aside in this scenario' : undefined}>
              <PassageRef excerptId={e.excerptId} stance={e.stance} onOpen={() => open({ kind: 'evidence', findingId: f.id, excerptId: e.excerptId })} />
            </span>
          )
        })}
      </div>
    </li>
  )
}
