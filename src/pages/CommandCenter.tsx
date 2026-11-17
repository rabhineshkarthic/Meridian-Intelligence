import { ArrowRight, BookOpenCheck, GitCompareArrows, ScrollText, Target, Waypoints } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { FindingCategory, VerificationStatus } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Panel } from '@/components/ui/primitives'
import { CategoryTag } from '@/components/shared/intel'
import { Inspector, type Selection } from '@/components/inspector/Inspector'
import { AnalysisGate } from '@/components/shared/live'
import { coverageFacts } from '@/components/shared/research'
import { SourceCoverageChart } from '@/components/charts/evidence'
import { AgreementBar, More, ReviewChip, SupportPips, ThemeDistribution } from '@/components/visual/blocks'
import { CompanyMatrix } from '@/components/visual/compare'
import { DocSquares } from '@/components/visual/VisualBrief'
import { LandscapeInsights, Recommendations } from '@/components/visual/quality'
import { analysedIds, docOf, findingsByTheme, priorityFindings } from '@/lib/visual'
import { BenchmarkView, WorkflowPanel } from '@/components/visual/workflow'
import { CoveragePanel } from '@/components/shared/trust'

const STATUS: { key: VerificationStatus; label: string; color: string; cls: string }[] = [
  { key: 'verified', label: 'Verified', color: '#14917F', cls: 'bg-accent-500' },
  { key: 'pending', label: 'Needs review', color: '#C9CFD8', cls: 'bg-ink-300' },
  { key: 'flagged', label: 'Flagged', color: '#B97E12', cls: 'bg-signal-amber' },
  { key: 'rejected', label: 'Rejected', color: '#C2547A', cls: 'bg-signal-rose' },
]

export default function CommandCenter() {
  const { project, verification } = useWorkspace()
  const navigate = useNavigate()
  const [selection, setSelection] = useState<Selection | null>(null)

  const status = (id: string) => verification(id).status
  const counts = STATUS.map((s) => ({ ...s, n: project.findings.filter((f) => status(f.id) === s.key).length }))
  const verified = counts[0].n
  const openConflicts = project.contradictions.filter((c) => (c.review?.status ?? c.resolution) !== 'Explained').length
  const run = project.analysis?.run
  const originLabel = project.mode !== 'live' ? 'AI-generated · synthetic' : run?.isMock ? 'Mock analysis · no AI model' : `AI-generated · ${run?.modelLabel ?? ''} · ${run?.label ?? ''}`
  const findings = project.findings.filter((f) => status(f.id) !== 'rejected')
  const analysed = analysedIds(project)
  const insights = useMemo(() => priorityFindings(findings), [project, verification]) // eslint-disable-line react-hooks/exhaustive-deps
  const themes = findingsByTheme(findings)
  const cited = new Set(findings.flatMap((f) => f.evidence.map((e) => docOf(e.excerptId))))
  const facts = coverageFacts(project)

  return (
    <AnalysisGate page="the Command Center">
      <div className={cn('transition-[padding]', selection && '2xl:pr-[440px]')}>
        <div className="mx-auto max-w-[1360px] space-y-5 px-4 py-6 sm:px-6 lg:px-8">
          {/* Executive takeaway */}
          <section className="relative overflow-hidden rounded-xl bg-navy-900 text-white shadow-[0_8px_30px_-12px_rgba(11,21,40,0.5)]">
            <div className="pointer-events-none absolute inset-0 opacity-[0.07] [background-image:radial-gradient(#fff_1px,transparent_1px)] [background-size:18px_18px]" />
            <div className="relative grid gap-6 p-6 lg:grid-cols-[1fr_auto] lg:p-7">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-navy-300">
                  <Target className="size-3 text-accent-400" /> Executive takeaway
                  <span className="rounded border border-white/15 px-1.5 py-px font-medium normal-case tracking-normal text-navy-300">{originLabel}</span>
                </div>
                <p className="mt-3 max-w-[860px] text-[22px] font-semibold leading-[1.25] tracking-[-0.015em] lg:text-[25px]" data-cc-takeaway>
                  {project.takeaway}
                </p>
                <div className="mt-5 flex flex-wrap items-center gap-x-4 gap-y-3">
                  <button onClick={() => navigate('/analysis')} className="inline-flex h-9 items-center gap-2 rounded-md bg-accent-500 px-4 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-accent-400">
                    <Waypoints className="size-4" /> Cross-Source Analysis
                  </button>
                  <button onClick={() => navigate('/brief')} className="inline-flex h-9 items-center gap-2 rounded-md border border-white/15 px-3.5 text-sm font-medium text-white/90 transition-colors hover:bg-white/[0.06]">
                    <ScrollText className="size-4" /> Intelligence Brief
                  </button>
                  <span className="text-xs text-navy-300">
                    <strong className="tnum font-semibold text-white">{analysed.length}</strong> documents analysed · <strong className="tnum font-semibold text-white">{project.findings.length}</strong> findings
                  </span>
                </div>
              </div>

              <div className="flex items-center gap-5 rounded-lg border border-white/10 bg-white/[0.04] p-4 lg:w-[300px]">
                <Donut counts={counts} total={project.findings.length} />
                <div className="min-w-0 flex-1 space-y-2.5">
                  <div>
                    <div className="text-[10.5px] font-semibold uppercase tracking-wide text-navy-300">Analyst review</div>
                    <div className="text-sm text-white">
                      <span className="tnum text-lg font-semibold">{verified}</span>
                      <span className="text-navy-300"> / {project.findings.length} verified</span>
                    </div>
                  </div>
                  <Link to="/analysis?view=compare" className="flex items-center gap-2 text-xs text-white/90 hover:text-white">
                    <GitCompareArrows className="size-3.5 text-[#E58FB0]" />
                    <span>
                      <strong className="tnum font-semibold">{openConflicts}</strong> recorded conflict{openConflicts === 1 ? '' : 's'} open
                    </span>
                    <ArrowRight className="ml-auto size-3 opacity-60" />
                  </Link>
                  <Link to="/evidence" className="flex items-center gap-2 text-xs text-white/90 hover:text-white">
                    <BookOpenCheck className="size-3.5 text-accent-400" />
                    <span>
                      <strong className="tnum font-semibold">{counts[1].n}</strong> awaiting review
                    </span>
                    <ArrowRight className="ml-auto size-3 opacity-60" />
                  </Link>
                </div>
              </div>
            </div>
          </section>

          <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
            {/* Key insights */}
            <Panel className="overflow-hidden lg:col-span-7">
              <div className="flex items-baseline justify-between border-b border-line-soft px-4 py-2.5">
                <h2 className="text-[13px] font-semibold text-ink-900">Key insights</h2>
                <Link to="/analysis" className="inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:text-accent-600">
                  All {findings.length} findings <ArrowRight className="size-3" />
                </Link>
              </div>
              <ol className="divide-y divide-line-soft" data-cc-insights>
                {insights.map((f, i) => (
                  <li key={f.id}>
                    <button
                      type="button"
                      onClick={() => setSelection({ kind: 'finding', id: f.id })}
                      className={cn('grid w-full grid-cols-[22px_minmax(0,1fr)] gap-x-3 gap-y-1.5 px-4 py-2.5 text-left transition-colors hover:bg-canvas/70', selection?.kind === 'finding' && selection.id === f.id && 'bg-accent-50/60')}
                      data-cc-insight={f.id}
                    >
                      <span className="tnum mt-0.5 inline-flex size-5 items-center justify-center rounded bg-navy-900 text-[10.5px] font-semibold text-white">{i + 1}</span>
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-2">
                          <CategoryTag category={f.category} />
                          <span className="text-[10.5px] font-medium uppercase tracking-wide text-ink-400">{f.impact} impact</span>
                        </span>
                        <span className="mt-1 block text-[14px] font-semibold leading-snug text-ink-900">{f.title}</span>
                        <span className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                          <SupportPips finding={f} analysed={analysed.length} />
                          <span className="ml-auto">
                            <ReviewChip status={status(f.id)} />
                          </span>
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </Panel>

            {/* Evidence coverage and review */}
            <div className="space-y-5 lg:col-span-5">
              <Panel className="p-4">
                <div className="mb-2.5 flex items-baseline justify-between">
                  <h2 className="text-[13px] font-semibold text-ink-900">Evidence coverage</h2>
                  <Link to="/sources" className="text-xs font-medium text-accent-700 hover:text-accent-600">
                    Sources
                  </Link>
                </div>
                <DocSquares analysed={analysed} cited={cited} />
                <p className="mt-2 text-[11px] text-ink-500">{facts ? (facts.focused ? `Focused reading: ${run?.coverage?.percentWords}% of the analysed words were read by the AI.` : run?.isMock ? 'Mock run: no AI model read the documents.' : 'Complete reading of the analysed documents.') : 'Demonstration project.'}</p>
                <div className="mt-4 border-t border-line-soft pt-3">
                  <div className="mb-2 text-[11.5px] font-medium text-ink-700">Evidence basis · findings by distinct supporting documents</div>
                  <AgreementBar findings={findings} onPick={(a) => a && navigate(`/analysis?view=gaps&gap=${a}`)} />
                </div>
              </Panel>
              <Panel className="p-4">
                <div className="mb-2.5 flex items-baseline justify-between">
                  <h2 className="text-[13px] font-semibold text-ink-900">Findings per theme</h2>
                  <span className="text-[11px] text-ink-500">Count of saved findings</span>
                </div>
                <ThemeDistribution rows={themes} compact hint="Select a theme to see its findings and sources." onPick={(t) => t && setSelection({ kind: 'theme', id: t })} active={selection?.kind === 'theme' ? (selection.id as FindingCategory) : null} />
              </Panel>
            </div>
          </div>

          {project.documentCoverage && (
            <Panel className="p-4" data-cc-coverage>
              <div className="mb-2.5 flex items-baseline justify-between">
                <h2 className="text-[13px] font-semibold text-ink-900">Document coverage</h2>
                <span className="text-[11px] text-ink-500">Which documents actually reached the AI and the verified results</span>
              </div>
              <CoveragePanel />
            </Panel>
          )}

          {project.workflow && (
            <Panel className="p-4" data-cc-workflow>
              <div className="mb-2.5 flex items-baseline justify-between">
                <h2 className="text-[13px] font-semibold text-ink-900">Analysis modules</h2>
                <span className="text-[11px] text-ink-500">What was analysed, what was not, and why</span>
              </div>
              <WorkflowPanel />
            </Panel>
          )}

          {project.mode === 'live' && (project.recommendations.length > 0 || (project.recommendationDetails?.length ?? 0) > 0) && (
            <Panel className="p-4">
              <div className="mb-2 flex items-baseline justify-between">
                <h2 className="text-[13px] font-semibold text-ink-900">Recommendations</h2>
                <Link to="/brief" className="text-xs font-medium text-accent-700 hover:text-accent-600">
                  Intelligence Brief
                </Link>
              </div>
              <Recommendations onSelect={setSelection} compact testId="cc" />
            </Panel>
          )}

          {/* Competitor comparison, where the saved analysis supports one */}
          <Panel className="p-4">
            <div className="mb-3 flex items-baseline justify-between">
              <div>
                <h2 className="text-[13px] font-semibold text-ink-900">Company comparison</h2>
                <p className="text-2xs text-ink-500">{project.mode === 'live' ? 'Quotation-backed assessments from the saved analysis' : 'Analyst-coded positions from the fictional sources'}</p>
              </div>
              <Link to="/analysis?view=compare" className="text-xs font-medium text-accent-700 hover:text-accent-600">
                Compare sources
              </Link>
            </div>
            {project.mode === 'live' && project.landscapeInsights.length > 0 && (
              <div className="mb-3">
                <LandscapeInsights testId="cc" />
              </div>
            )}
            {project.benchmark ? <BenchmarkView onSelect={setSelection} /> : <CompanyMatrix onSelect={setSelection} compact />}
          </Panel>

          <More summary="Reading coverage per document" testId="cc-coverage">
            <div className="p-4">
              <SourceCoverageChart onOpen={(id) => setSelection({ kind: 'source', id })} />
            </div>
          </More>
          <More summary={<>Emerging patterns <span className="tnum font-normal text-ink-500">{project.trends.length}</span></>} testId="cc-trends">
            {project.trends.length === 0 ? (
              <p className="px-4 py-3 text-sm text-ink-500">No pattern was supported by verified quotations.</p>
            ) : (
              <ul className="divide-y divide-line-soft">
                {project.trends.map((t) => (
                  <li key={t.id}>
                    <button type="button" onClick={() => setSelection({ kind: 'trend', id: t.id })} className="flex w-full items-center gap-3 px-4 py-2.5 text-left hover:bg-canvas/70">
                      <span className="rounded bg-navy-900 px-1.5 py-px text-[10px] font-medium text-white">{t.direction}</span>
                      <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-ink-900">{t.title}</span>
                      <span className="shrink-0 font-mono text-[10.5px] text-ink-500">{t.sourceIds.join(' ')}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </More>
        </div>
        <Inspector selection={selection} onSelect={setSelection} onClose={() => setSelection(null)} />
      </div>
    </AnalysisGate>
  )
}

function Donut({ counts, total }: { counts: { key: string; color: string; n: number; label: string }[]; total: number }) {
  const R = 30
  const C = 2 * Math.PI * R
  let offset = 0
  return (
    <svg width="76" height="76" viewBox="0 0 76 76" className="shrink-0" role="img" aria-label="Review status">
      <circle cx="38" cy="38" r={R} fill="none" stroke="rgba(255,255,255,0.08)" strokeWidth="8" />
      {counts.map((c) => {
        if (!c.n) return null
        const len = (c.n / total) * C
        const el = (
          <circle
            key={c.key}
            cx="38"
            cy="38"
            r={R}
            fill="none"
            stroke={c.key === 'pending' ? 'rgba(255,255,255,0.22)' : c.color}
            strokeWidth="8"
            strokeDasharray={`${Math.max(len - 2, 0)} ${C}`}
            strokeDashoffset={-offset}
            transform="rotate(-90 38 38)"
          >
            <title>{`${c.label}: ${c.n}`}</title>
          </circle>
        )
        offset += len
        return el
      })}
      <text x="38" y="42" textAnchor="middle" fontSize="13" fontWeight="600" fill="#fff">
        {total ? Math.round((counts[0].n / total) * 100) : 0}%
      </text>
    </svg>
  )
}
