// Intelligence Brief, Executive visual brief mode: the same saved analysis as the Complete research report, condensed into
// one presentation sheet. Nothing here is generated: takeaway, findings and implications are the saved AI output,
// and every count comes from saved citations and analyst decisions. The PDF export prints the complete report instead.
import { AlertTriangle, ArrowRight, FileWarning, GitCompareArrows, HelpCircle, Layers } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Finding, VerificationStatus } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { CategoryTag } from '@/components/shared/intel'
import { agreementOf, coverageFacts } from '@/components/shared/research'
import { analysedIds, docOf, priorityFindings } from '@/lib/visual'
import { AgreementBar, HATCH, ReviewBar, ReviewChip, SupportPips } from './blocks'
import { CompletenessPanel, FigureFlag, LandscapeInsights, Recommendations, ScopeBadge } from './quality'

const levelRank = { High: 0, Medium: 1, Low: 2 } as const

export function VisualBrief({ included, statusNote, briefDate, onOpenFinding, onOpenReport }: { included: Finding[]; statusNote: ReactNode; briefDate: string; onOpenFinding: (id: string) => void; onOpenReport: () => void }) {
  const { project, verification, isLive } = useWorkspace()
  const run = project.analysis?.run
  const facts = coverageFacts(project)
  const status = (id: string): VerificationStatus => verification(id).status
  const analysed = analysedIds(project)
  const priority = priorityFindings(included)
  const verifiedN = project.findings.filter((f) => status(f.id) === 'verified').length
  const single = included.filter((f) => agreementOf(f) === 'single')
  const unsupported = included.filter((f) => agreementOf(f) === 'unsupported')
  const questions = [...project.openQuestions].sort((a, b) => levelRank[a.priority] - levelRank[b.priority]).slice(0, 3)
  const cited = new Set(included.flatMap((f) => f.evidence.map((e) => docOf(e.excerptId))))

  return (
    <article data-visual-brief className="min-w-0 flex-1 overflow-hidden rounded-sm bg-white shadow-[0_1px_3px_rgba(16,24,40,0.08),0_12px_32px_-12px_rgba(16,24,40,0.14)] print:hidden">
      <header className="relative bg-navy-900 px-6 pb-8 pt-7 text-white sm:px-10">
        <div className="flex flex-wrap items-center justify-between gap-3 text-[10.5px] font-medium uppercase tracking-[0.16em] text-navy-300">
          <span>Meridian Intelligence · Executive visual brief</span>
          <span>{project.code}</span>
        </div>
        <h1 className="mt-5 max-w-[760px] text-[15px] font-semibold leading-snug text-navy-300">{project.name}</h1>
        <div className="mt-3 text-[10.5px] font-semibold uppercase tracking-[0.14em] text-accent-400">Executive takeaway</div>
        <p className="mt-1.5 max-w-[860px] font-serif text-[25px] font-semibold leading-[1.22] tracking-[-0.01em] sm:text-[28px]" data-takeaway>
          {project.takeaway || 'The analysis saved no executive takeaway. See the priority findings below.'}
        </p>
        <dl className="mt-6 grid grid-cols-2 gap-4 border-t border-white/10 pt-4 text-[11px] md:grid-cols-4">
          {[
            ['Date of analysis', briefDate],
            ['Documents analysed', `${analysed.length}${isLive ? ` of ${project.sources.length}` : ''}`],
            ['Findings in this brief', String(included.length)],
            ['Analyst review', `${verifiedN} of ${project.findings.length} approved${project.reviewPace?.rapid ? ' (rapid, no notes)' : ''}`],
          ].map(([k, v]) => (
            <div key={k}>
              <dt className="text-navy-400">{k}</dt>
              <dd className="tnum mt-0.5 font-medium text-white">{v}</dd>
            </div>
          ))}
        </dl>
        {(project.workflow?.scope || project.workflow?.synthesis) && (
          <p className="mt-3 text-[11.5px] text-navy-300" data-visual-scope>
            {project.workflow?.synthesis && (
              <span className="font-semibold text-white">
                Grand Synthesis of {project.workflow.synthesis.sources.map((x) => `${x.alias} (${x.runLabel})`).join(', ')} ·{' '}
              </span>
            )}
            {project.workflow?.scope && (
              <>
                Assessed: <span className="text-white">{project.workflow.scope.selected.map((f) => f.label).join(' · ')}</span>
                {project.workflow.scope.notSelected.length > 0 && <> · Not assessed (not selected): {project.workflow.scope.notSelected.map((f) => f.label).join(', ')}</>}
              </>
            )}
          </p>
        )}
        <div className="absolute bottom-0 left-6 h-[3px] w-16 translate-y-1/2 bg-accent-400 sm:left-10" />
      </header>
      <div className="border-b border-line bg-canvas px-6 py-2.5 text-[11.5px] leading-relaxed text-ink-600 sm:px-10">{statusNote}</div>

      <div className="space-y-8 px-6 py-7 sm:px-10">
        <section aria-label="Priority insights">
          <SheetHeading n="01" title="Priority insights" meta={`${priority.length} of ${included.length} findings · highest impact, then best corroborated`} />
          {priority.length === 0 ? (
            <p className="text-sm text-ink-500">No findings are included in this brief.</p>
          ) : (
            <ol className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
              {priority.map((f, i) => (
                <li key={f.id} data-brief-insight={f.id} className={cn('flex flex-col rounded-md border bg-white p-3.5', status(f.id) === 'verified' ? 'border-accent-200' : 'border-line')}>
                  <div className="flex items-center gap-2">
                    <span className="tnum inline-flex size-5 items-center justify-center rounded bg-navy-900 text-[10.5px] font-semibold text-white">{i + 1}</span>
                    <CategoryTag category={f.category} />
                    <span className="ml-auto text-[10px] font-medium uppercase tracking-wide text-ink-400">{f.impact} impact</span>
                  </div>
                  <h3 className="mt-2 font-serif text-[16px] font-semibold leading-snug text-ink-900">{f.title}</h3>
                  <p className="mt-1 line-clamp-2 text-[12px] leading-relaxed text-ink-600">{f.statement}</p>
                  <FigureFlag finding={f} />
                  <div className="mt-auto flex flex-wrap items-center gap-2 pt-3">
                    <SupportPips finding={f} analysed={analysed.length} />
                    <ScopeBadge scope={f.evidenceScope} nonUsContext={f.nonUsContext} />
                    <span className="ml-auto">
                      <ReviewChip status={status(f.id)} />
                    </span>
                  </div>
                  <button type="button" onClick={() => onOpenFinding(f.id)} className="mt-2.5 inline-flex items-center gap-1 self-start text-[11.5px] font-medium text-accent-700 hover:underline">
                    Full finding and quotations <ArrowRight className="size-3" />
                  </button>
                </li>
              ))}
            </ol>
          )}
        </section>

        {isLive && (project.recommendations.length > 0 || (project.recommendationDetails?.length ?? 0) > 0 || project.landscapeInsights.length > 0) && (
          <section aria-label="Recommendations" data-brief-recommendations>
            <SheetHeading n="02" title="Strategic recommendations" meta="AI-generated · not analyst-verified" />
            <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
              <Recommendations />
              <div className="rounded-md border border-line p-3.5">
                <div className="mb-2 text-[12.5px] font-semibold text-ink-900">Competitive landscape</div>
                {project.landscapeInsights.length ? <LandscapeInsights testId="brief" /> : <p className="text-[12px] text-ink-500">The analysis returned no competitive landscape insights.</p>}
              </div>
            </div>
          </section>
        )}

        <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
          <section aria-label="Strategic implications">
            <SheetHeading n="03" title="Strategic implications" meta="AI interpretations of the findings" />
            {project.implications.length === 0 ? (
              <p className="text-sm text-ink-500">The analysis recorded no strategic implications.</p>
            ) : (
              <ul className="space-y-2.5">
                {project.implications.map((im) => {
                  const basis = project.findings.filter((f) => im.findingIds.includes(f.id))
                  const allVerified = basis.length > 0 && basis.every((f) => status(f.id) === 'verified')
                  return (
                    <li key={im.id} className="rounded-md border border-line px-3.5 py-3" data-brief-implication={im.id}>
                      <div className="flex flex-wrap items-center gap-1.5 text-[10.5px]">
                        <span className="rounded bg-navy-900 px-1.5 py-px font-medium text-white">{im.label}</span>
                        <span className="rounded border border-line px-1.5 py-px text-ink-600">{im.horizon}</span>
                        <span className="ml-auto flex flex-wrap items-center gap-1 text-ink-500">
                          Based on
                          {basis.map((f) => (
                            <span key={f.id} className={cn('rounded px-1 font-mono font-semibold', status(f.id) === 'verified' ? 'bg-accent-50 text-accent-700' : 'bg-[#FBF3E3] text-[#8A5D0A]')} title={`${f.id}: ${status(f.id) === 'verified' ? 'analyst-verified' : 'not verified'}`}>
                              {f.id}
                            </span>
                          ))}
                        </span>
                      </div>
                      <h3 className="mt-1.5 text-[13.5px] font-semibold leading-snug text-ink-900">{im.title}</h3>
                      <p className="mt-0.5 line-clamp-2 text-[12px] leading-relaxed text-ink-600">{im.description}</p>
                      {!allVerified && <p className="mt-1 text-[10.5px] text-[#8A5D0A]">Rests partly on unverified findings</p>}
                    </li>
                  )
                })}
              </ul>
            )}
          </section>

          <section aria-label="Key risks and evidence gaps">
            <SheetHeading n="04" title="Key risks and evidence gaps" />
            <ul className="space-y-2" data-brief-risks>
              <Risk icon={GitCompareArrows} tone={project.contradictions.length ? 'alert' : undefined} n={project.contradictions.length} label={`recorded contradiction${project.contradictions.length === 1 ? '' : 's'}`}>
                {project.contradictions.length ? project.contradictions.map((c) => c.title).join(' · ') : `None recorded among the ${analysed.length} documents analysed.`}
              </Risk>
              <Risk icon={Layers} tone={single.length ? 'warn' : undefined} n={single.length} label={`finding${single.length === 1 ? '' : 's'} resting on one document`}>
                {single.length ? single.map((f) => f.id).join(', ') : 'Every included finding has two or more supporting documents, or none.'}
              </Risk>
              {unsupported.length > 0 && (
                <Risk icon={AlertTriangle} tone="alert" n={unsupported.length} label="without a verified supporting quotation">
                  {unsupported.map((f) => f.id).join(', ')}
                </Risk>
              )}
              {(facts?.focused || (facts && facts.notIncluded.length > 0)) && (
                <Risk icon={FileWarning} tone="warn" label="Coverage limits">
                  {[facts?.focused && `Focused reading: ${run?.coverage?.percentWords}% of words read`, facts && facts.notIncluded.length > 0 && `not analysed: ${facts.notIncluded.join(', ')}`].filter(Boolean).join(' · ')}
                </Risk>
              )}
              {questions.map((q) => (
                <Risk key={q.id} icon={HelpCircle} label={`Open question · ${q.priority.toLowerCase()} priority`}>
                  {q.question}
                </Risk>
              ))}
            </ul>
          </section>
        </div>

        <section aria-label="Evidence at a glance">
          <SheetHeading n="05" title="Evidence at a glance" />
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Panel title="Source coverage" note="One square per project document">
              <DocSquares analysed={analysed} cited={cited} />
              <p className="mt-2 text-[11px] leading-snug text-ink-500">
                {analysed.length} analysed, {[...cited].filter((x) => analysed.includes(x)).length} cited by findings.{' '}
                {run ? (facts?.focused ? `Focused reading: ${run.coverage?.percentWords}% of their words were read.` : run.isMock ? 'Mock run: no AI model read them.' : 'Their full extracted text was read.') : ''}
              </p>
            </Panel>
            <Panel title="Evidence basis" note="Findings by distinct supporting documents">
              <AgreementBar findings={included} />
            </Panel>
            <Panel title="Analyst review" note="All findings of this analysis">
              <ReviewBar findings={project.findings} />
            </Panel>
          </div>
          {isLive && project.analysis?.completeness && (
            <div className="mt-4 rounded-md border border-line p-3.5" data-brief-completeness>
              <div className="mb-1 text-[12.5px] font-semibold text-ink-900">Analytical completeness</div>
              <CompletenessPanel completeness={project.analysis.completeness} compact />
            </div>
          )}
        </section>

        <footer className="flex flex-wrap items-center gap-3 border-t border-line pt-4 text-[11.5px] text-ink-500">
          <span className="min-w-0 flex-1">
            {isLive ? `Generated by ${run?.isMock ? 'an offline mock provider (no AI model)' : run?.modelLabel} from the documents analysed; ` : 'Synthetic demonstration; '}
            every finding, explanation, quotation, contradiction and limitation is in the complete research report, which is also what the PDF export contains.
          </span>
          <button type="button" onClick={onOpenReport} className="inline-flex items-center gap-1 font-medium text-accent-700 hover:underline" data-open-report>
            Open the complete research report <ArrowRight className="size-3" />
          </button>
        </footer>
      </div>
    </article>
  )
}

function SheetHeading({ n, title, meta }: { n: string; title: string; meta?: string }) {
  return (
    <div className="mb-3 flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-b border-ink-900 pb-1.5">
      <span className="tnum text-[11px] font-semibold text-accent-700">{n}</span>
      <h2 className="font-serif text-[19px] font-semibold tracking-[-0.01em] text-navy-900">{title}</h2>
      {meta && <span className="ml-auto text-[11px] text-ink-500">{meta}</span>}
    </div>
  )
}

function Panel({ title, note, children }: { title: string; note: string; children: ReactNode }) {
  return (
    <div className="rounded-md border border-line p-3.5">
      <div className="text-[12.5px] font-semibold text-ink-900">{title}</div>
      <div className="mb-2.5 text-[10.5px] text-ink-500">{note}</div>
      {children}
    </div>
  )
}

function Risk({ icon: Icon, n, label, tone, children }: { icon: typeof Layers; n?: number; label: string; tone?: 'warn' | 'alert'; children: ReactNode }) {
  return (
    <li className="flex gap-2.5 rounded-md border border-line px-3 py-2">
      <Icon className={cn('mt-0.5 size-4 shrink-0', tone === 'alert' ? 'text-signal-rose' : tone === 'warn' ? 'text-signal-amber' : 'text-ink-400')} aria-hidden />
      <div className="min-w-0">
        <div className="text-[12.5px] text-ink-900">
          {n !== undefined && <span className="tnum mr-1 font-semibold">{n}</span>}
          {label}
        </div>
        <div className="mt-0.5 text-[11.5px] leading-snug text-ink-600">{children}</div>
      </div>
    </li>
  )
}

/** Every project document as a square: cited by findings, analysed but not cited, or not part of this analysis. */
export function DocSquares({ analysed, cited }: { analysed: string[]; cited: Set<string> }) {
  const { project } = useWorkspace()
  const kind = (id: string) => (!analysed.includes(id) ? 'out' : cited.has(id) ? 'cited' : 'read')
  const style = { cited: { background: '#0C6156', color: '#fff' }, read: { background: '#D2EEEA', color: '#0C6156' }, out: { background: HATCH, color: '#9CA3AF', boxShadow: 'inset 0 0 0 1px #D3D8E0' } }
  return (
    <div data-doc-squares>
      <div className="flex flex-wrap gap-1">
        {project.sources.map((s) => (
          <span key={s.id} title={`${s.id} · ${s.title}: ${kind(s.id) === 'cited' ? 'cited by findings' : kind(s.id) === 'read' ? 'analysed, not cited' : 'not part of this analysis'}`} className="inline-flex h-7 min-w-[34px] items-center justify-center rounded-[3px] px-1 font-mono text-[10px] font-semibold" style={style[kind(s.id)]}>
            {s.id}
          </span>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10.5px] text-ink-600">
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-[2px]" style={{ background: '#0C6156' }} /> Cited
        </span>
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-[2px]" style={{ background: '#D2EEEA' }} /> Analysed, not cited
        </span>
        {project.sources.some((s) => !analysed.includes(s.id)) && (
          <span className="flex items-center gap-1">
            <span className="h-2.5 w-2.5 rounded-[2px]" style={{ background: HATCH, boxShadow: 'inset 0 0 0 1px #D3D8E0' }} /> Not analysed
          </span>
        )}
      </div>
    </div>
  )
}

