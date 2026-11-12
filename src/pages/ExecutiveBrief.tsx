import { AlertTriangle, CheckCircle2, CircleDashed, FileText, Flag, FlaskConical, LayoutDashboard, Printer, ShieldCheck } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Finding, VerificationStatus } from '@/data/types'
import { SYNTHETIC_NOTICE } from '@/data'
import { positionOf, positionStyle, type Position } from '@/lib/intel'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Segmented } from '@/components/ui/primitives'
import { AnalysisGate, usePhaseTimer } from '@/components/shared/live'
import { BriefResilience } from '@/components/stress/StressTest'
import { StageHeader, agreementLabel, agreementOf, coverageFacts, sourcesByStance } from '@/components/shared/research'
import { VisualBrief } from '@/components/visual/VisualBrief'
import { byPriority } from '@/lib/visual'

const SECTIONS = [
  { id: 'scope', label: 'Research question and scope' },
  { id: 'summary', label: 'Executive summary' },
  { id: 'findings', label: 'Priority findings' },
  { id: 'evidence', label: 'Cross-source evidence' },
  { id: 'uncertainty', label: 'Contradictions and uncertainties' },
  { id: 'implications', label: 'Strategic implications' },
  { id: 'references', label: 'Source references' },
  { id: 'coverage', label: 'Coverage and limitations' },
]

const stamp: Record<VerificationStatus, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  verified: { label: 'Analyst-verified', icon: CheckCircle2, cls: 'border-accent-200 bg-accent-50 text-accent-700' },
  pending: { label: 'Unverified draft', icon: CircleDashed, cls: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]' },
  flagged: { label: 'Flagged — follow-up', icon: Flag, cls: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]' },
  rejected: { label: 'Rejected', icon: AlertTriangle, cls: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]' },
}

function Stamp({ status }: { status: VerificationStatus }) {
  const st = stamp[status]
  return (
    <span className={cn('inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-px font-sans text-[10px] font-semibold uppercase tracking-wide', st.cls)}>
      <st.icon className="size-3" /> {st.label}
    </span>
  )
}


/** Stage 3: the saved analysis as a consulting deliverable. Content comes only from the saved run and analyst decisions. */
export default function ExecutiveBrief() {
  const { project, verification, isLive } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)
  usePhaseTimer('correction', isLive)
  const run = project.analysis?.run
  const facts = coverageFacts(project)
  const briefDate = isLive && run ? new Date(run.completedAt ?? run.startedAt).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : '25 October 2026'
  const sourceCount = run?.sourceIds.length ?? project.sources.filter((s) => s.status === 'Processed').length
  const [scope, setScope] = useState<'all' | 'verified'>('all')
  const [active, setActive] = useState('scope')
  // Optional Evidence Resilience view (?resilience=1, with any ?exclude= scenario). The brief itself is never altered.
  const [params, setParams] = useSearchParams()
  const resilience = params.get('resilience') === '1'
  // Two presentations of the same saved analysis: the executive visual brief (default) and the complete research report.
  const mode: 'visual' | 'report' = params.get('mode') === 'report' ? 'report' : 'visual'
  const setMode = (m: 'visual' | 'report', then?: () => void) => {
    setParams(
      (p) => {
        const q = new URLSearchParams(p)
        if (m === 'report') q.set('mode', 'report')
        else q.delete('mode')
        return q
      },
      { replace: true },
    )
    if (then) setTimeout(then, 120)
  }
  const exportPdf = () => (mode === 'report' ? window.print() : setMode('report', () => window.print()))
  const openFinding = (id: string) =>
    setMode('report', () => document.querySelector(`[data-priority-finding="${id}"]`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }))
  const showResilience = (on: boolean) =>
    setParams(
      (p) => {
        const q = new URLSearchParams(p)
        if (on) q.set('resilience', '1')
        else {
          q.delete('resilience')
          q.delete('exclude')
        }
        return q
      },
      { replace: true },
    )

  const status = (id: string) => verification(id).status
  const included: Finding[] = useMemo(
    () => project.findings.filter((f) => (scope === 'verified' ? status(f.id) === 'verified' : status(f.id) !== 'rejected')),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [project, scope, verification],
  )
  // Three to five priority findings: highest impact first, then the best-corroborated. The rest stay listed below them.
  const ordered = useMemo(() => byPriority(included), [included])
  const priority = ordered.slice(0, 5)
  const others = ordered.slice(5)
  const counts = (['verified', 'pending', 'flagged', 'rejected'] as VerificationStatus[]).map((s) => ({ s, n: project.findings.filter((f) => status(f.id) === s).length }))
  const verifiedN = counts[0].n

  // Citations numbered by first appearance through the document.
  const refs = useMemo(() => {
    const order: string[] = []
    const add = (id?: string) => id && !order.includes(id) && order.push(id)
    ordered.forEach((f) => f.evidence.forEach((e) => add(e.excerptId)))
    project.trends.forEach((t) => t.evidence?.forEach(add))
    project.connections.forEach((k) => [k.from.excerptId, k.to.excerptId].forEach(add))
    project.contradictions.forEach((c) => [c.claimA.excerptId, c.claimB.excerptId].forEach(add))
    return order
  }, [ordered, project])
  const refNo = (id: string) => refs.indexOf(id) + 1

  useEffect(() => {
    const root = document.getElementById('main-scroll')
    if (!root) return
    const onScroll = () => {
      let cur = SECTIONS[0].id
      for (const s of SECTIONS) {
        const el = document.getElementById(`sec-${s.id}`)
        if (el && el.getBoundingClientRect().top < 170) cur = s.id
      }
      setActive(cur)
    }
    root.addEventListener('scroll', onScroll, { passive: true })
    return () => root.removeEventListener('scroll', onScroll)
  }, [])

  const jump = (id: string) => document.getElementById(`sec-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  const Sup = ({ id }: { id?: string }) =>
    id && refNo(id) > 0 ? (
      <a
        href={`#ref-${refNo(id)}`}
        onClick={(e) => {
          e.preventDefault()
          document.getElementById(`ref-${refNo(id)}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
        }}
        className="ml-px align-super font-sans text-[9.5px] font-semibold text-accent-700 hover:underline"
      >
        [{refNo(id)}]
      </a>
    ) : null

  const single = included.filter((f) => agreementOf(f) === 'single')
  const unsupported = included.filter((f) => agreementOf(f) === 'unsupported')
  const analysedSources = project.sources.filter((s) => (run ? run.sourceIds.includes(s.id) : s.status === 'Processed'))
  const question = project.analysis?.question || project.researchQuestions[0]?.question || project.objective

  const statusNote = (
    <>
              {!isLive ? (
                <>
                  <strong className="font-semibold text-ink-800">Synthetic demonstration.</strong> {SYNTHETIC_NOTICE}
                </>
              ) : run?.isMock ? (
                <>
                  <strong className="font-semibold text-ink-800">Mock analysis, not AI-generated.</strong> Produced by MarketRadar&apos;s offline test provider. Quotations are real, but relevance and relationships
                  were not assessed. Not for client use.
                </>
              ) : (
                <>
                  <strong className="font-semibold text-ink-800">
                    {verifiedN === 0
                      ? 'AI-generated analysis, not yet reviewed by an analyst.'
                      : verifiedN === project.findings.length
                        ? 'AI-generated analysis; every finding analyst-verified.'
                        : 'AI-generated analysis, partly analyst-verified.'}
                  </strong>{' '}
                  Findings marked “unverified draft” have not been approved by an analyst and should not be presented as confirmed.
                </>
              )}
    </>
  )

  return (
    <AnalysisGate page="the Intelligence Brief" banner={false}>
      <div className="min-h-full bg-[#ECEEF2] print:bg-white">
        <StageHeader
          stage={3}
          title="Intelligence Brief"
          description="The saved analysis as a deliverable: an executive visual brief, or the complete research report. Only analyst-verified findings should be presented as confirmed."
          actions={
            <>
              <Segmented
                size="xs"
                value={scope}
                onChange={setScope}
                options={[
                  { value: 'all', label: 'All findings, status marked' },
                  { value: 'verified', label: 'Verified only', count: verifiedN },
                ]}
              />
              <Button onClick={() => showResilience(!resilience)} aria-pressed={resilience} className={cn(resilience && 'border-accent-400 bg-accent-50 text-accent-700')} data-resilience-toggle>
                <FlaskConical /> Evidence resilience
              </Button>
              <Button variant="primary" onClick={exportPdf} title="The PDF contains the complete research report" data-export-pdf>
                <Printer /> {mode === 'report' ? 'Export PDF' : 'Export full report (PDF)'}
              </Button>
            </>
          }
        >
          <nav className="-mb-px flex gap-5 overflow-x-auto text-[13px]" aria-label="Brief presentation" data-brief-modes>
            {(
              [
                ['visual', 'Executive visual brief', LayoutDashboard],
                ['report', 'Complete research report', FileText],
              ] as const
            ).map(([m, label, Icon]) => (
              <button
                key={m}
                type="button"
                onClick={() => setMode(m)}
                aria-current={mode === m ? 'page' : undefined}
                data-brief-mode={m}
                className={cn('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap border-b-2 pb-2.5 transition-colors', mode === m ? 'border-navy-900 font-medium text-ink-900' : 'border-transparent text-ink-500 hover:border-ink-300 hover:text-ink-900')}
              >
                <Icon className="size-3.5" />
                {label}
              </button>
            ))}
          </nav>
        </StageHeader>

        {resilience && (
          <div className="mx-auto max-w-[1240px] px-6 pt-8">
            <BriefResilience onClose={() => showResilience(false)} />
          </div>
        )}
        {mode === 'visual' ? (
          <div className="mx-auto max-w-[1240px] px-4 py-8 sm:px-6">
            <VisualBrief included={included} statusNote={statusNote} briefDate={briefDate} onOpenFinding={openFinding} onOpenReport={() => setMode('report', () => window.scrollTo?.(0, 0))} />
            <p className="hidden text-sm print:block">The PDF export contains the complete research report. Open the Intelligence Brief, choose &ldquo;Export full report (PDF)&rdquo;.</p>
          </div>
        ) : (
        <div className="mx-auto flex max-w-[1240px] gap-8 px-6 py-8 print:block print:max-w-none print:p-0" data-report>
          <nav className="no-print sticky top-6 hidden h-fit w-[196px] shrink-0 lg:block">
            <div className="eyebrow mb-2">Contents</div>
            <ol className="space-y-0.5 border-l border-line">
              {SECTIONS.map((s, i) => (
                <li key={s.id}>
                  <button
                    onClick={() => jump(s.id)}
                    className={cn('-ml-px flex w-full items-baseline gap-2 border-l-2 py-1 pl-3 text-left text-xs transition-colors', active === s.id ? 'border-navy-900 font-medium text-ink-900' : 'border-transparent text-ink-500 hover:text-ink-800')}
                  >
                    <span className="tnum w-3 text-ink-400">{i + 1}</span>
                    {s.label}
                  </button>
                </li>
              ))}
            </ol>
            <div className="mt-6 rounded-md border border-line bg-white p-3 text-2xs text-ink-500">
              <div className="mb-1.5 flex items-center gap-1 font-semibold text-ink-700">
                <ShieldCheck className="size-3 text-accent-600" /> Review status
              </div>
              {counts.map(({ s, n }) => (
                <div key={s} className="flex justify-between py-0.5">
                  <span>{stamp[s].label}</span>
                  <span className="tnum font-semibold text-ink-800">{n}</span>
                </div>
              ))}
              <Link to="/evidence" className="mt-2 block font-medium text-accent-700 hover:underline">
                Review findings
              </Link>
            </div>
          </nav>

          <article data-brief className="print-page min-w-0 flex-1 overflow-hidden rounded-sm bg-white shadow-[0_1px_3px_rgba(16,24,40,0.08),0_12px_32px_-12px_rgba(16,24,40,0.14)]">
            {/* Cover */}
            <header className="relative bg-navy-900 px-6 pb-10 pt-10 text-white sm:px-12 print:flex print:min-h-[297mm] print:break-after-page print:flex-col print:justify-center print:px-16">
              <div className="flex items-center justify-between gap-3 text-[10.5px] font-medium uppercase tracking-[0.16em] text-navy-300">
                <span>MarketRadar · Intelligence Brief</span>
                <span>{project.code}</span>
              </div>
              <h1 className="mt-10 max-w-[600px] font-serif text-[32px] font-semibold leading-[1.12] tracking-[-0.01em]">{project.name}</h1>
              {project.takeaway && <p className="mt-4 max-w-[620px] font-serif text-[17px] italic leading-snug text-navy-300">{project.takeaway}</p>}
              <dl className="mt-10 grid grid-cols-2 gap-6 border-t border-white/10 pt-4 text-[11px] md:grid-cols-4">
                {[
                  ['Date of analysis', briefDate],
                  ['Documents analysed', `${sourceCount}${isLive ? ` of ${project.sources.length}` : ''}`],
                  ['Verified quotations', isLive && project.analysis?.validation?.citations ? String(project.analysis.validation.citations.valid) : String(refs.length)],
                  ['Analyst review', `${verifiedN} of ${project.findings.length} findings verified`],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt className="text-navy-400">{k}</dt>
                    <dd className="mt-0.5 font-medium text-white">{v}</dd>
                  </div>
                ))}
              </dl>
              <div className="absolute bottom-0 left-6 h-[3px] w-16 translate-y-1/2 bg-accent-400 sm:left-12" />
            </header>

            <p className="flex items-start gap-2 border-b border-line bg-canvas px-6 py-2.5 text-[11.5px] leading-relaxed text-ink-600 sm:px-12" data-brief-status>
              <ShieldCheck className="mt-px size-3.5 shrink-0 text-accent-600" />
              <span>{statusNote}</span>
            </p>

            <div className="space-y-12 px-6 py-10 font-serif text-[14.5px] leading-[1.7] text-ink-800 sm:px-12">
              {/* Review status band */}
              <div className="grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-line bg-line font-sans sm:grid-cols-4 print:break-inside-avoid">
                {counts.map(({ s, n }) => {
                  const st = stamp[s]
                  return (
                    <div key={s} className="bg-white px-4 py-3">
                      <div className="flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
                        <st.icon className="size-3" /> {st.label}
                      </div>
                      <div className="tnum mt-0.5 text-[22px] font-semibold text-ink-900">{n}</div>
                    </div>
                  )
                })}
              </div>
              <Sec id="scope" n={1} title="Research question and scope">
                <p className="text-[16px] font-medium leading-snug text-ink-900">{question}</p>
                {project.objective && project.objective !== question && <p className="mt-2 font-sans text-[12.5px] text-ink-600">Objective: {project.objective}</p>}
                <p className="mt-3 font-sans text-[12.5px] leading-relaxed text-ink-600">
                  {facts ? (
                    <>
                      {facts.scope} {facts.reading}
                    </>
                  ) : (
                    `${sourceCount} fictional documents, analysed together.`
                  )}
                </p>
              </Sec>

              <Sec id="summary" n={2} title="Executive summary">
                <p className="first-letter:float-left first-letter:mr-1.5 first-letter:font-serif first-letter:text-[46px] first-letter:font-semibold first-letter:leading-[0.9] first-letter:text-navy-900">{project.executiveSummary}</p>
                {isLive && <Caption>Written by {run?.isMock ? 'the mock provider' : run?.modelLabel} from the cited documents; it has not been edited by an analyst.</Caption>}
              </Sec>

              <Sec id="findings" n={3} title="Priority findings" meta={`${priority.length} of ${included.length} included findings, by impact`}>
                {included.length === 0 ? (
                  <p className="font-sans text-sm text-ink-500">
                    No findings verified yet.{' '}
                    <Link to="/evidence" className="font-medium text-accent-700 underline">
                      Review findings
                    </Link>
                  </p>
                ) : (
                  <div className="space-y-8">
                    {priority.map((f, i) => {
                      const st = status(f.id)
                      const note = verification(f.id).note
                      const by = sourcesByStance(f)
                      return (
                        <div key={f.id} className="grid grid-cols-[34px_1fr] gap-2 print:break-inside-avoid" data-priority-finding={f.id}>
                          <div className="tnum pt-0.5 font-sans text-[13px] font-semibold text-ink-400">3.{i + 1}</div>
                          <div className={cn('border-l-2 pl-4', st === 'verified' ? 'border-accent-500' : 'border-dashed border-[#E2C88E]')}>
                            <div className="mb-1.5 flex flex-wrap items-center gap-2">
                              <Stamp status={st} />
                              <span className="font-sans text-[11.5px] text-ink-500">
                                {agreementLabel[agreementOf(f)]} · {by.supports.length ? `supported by ${by.supports.join(', ')}` : 'no supporting document'}
                                {by.contradicts.length ? ` · contradicted by ${by.contradicts.join(', ')}` : ''} · impact {f.impact.toLowerCase()}
                              </span>
                            </div>
                            <h3 className="font-serif text-[17px] font-semibold leading-snug text-ink-900">{f.title}</h3>
                            <p className="mt-1">
                              {f.statement}
                              {f.evidence.map((e) => (
                                <Sup key={e.excerptId} id={e.excerptId} />
                              ))}
                            </p>
                            <p className="mt-1.5 font-sans text-[12px] text-ink-500">
                              <span className="font-medium text-ink-600">{isLive ? 'AI interpretation: ' : 'Basis: '}</span>
                              {f.rationale}
                            </p>
                            {note && (
                              <p className="mt-1.5 border-l-2 border-accent-600 pl-2.5 font-sans text-[12px] text-ink-700">
                                <span className="font-medium">Analyst note: </span>
                                {note}
                              </p>
                            )}
                          </div>
                        </div>
                      )
                    })}
                    {others.length > 0 && (
                      <div className="font-sans text-[12.5px] print:break-inside-avoid">
                        <h3 className="mb-2 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Further findings</h3>
                        <ul className="space-y-1.5">
                          {others.map((f) => (
                            <li key={f.id} className="flex flex-wrap items-baseline gap-x-2">
                              <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
                              <span className="text-ink-800">{f.title}</span>
                              {f.evidence.map((e) => (
                                <Sup key={e.excerptId} id={e.excerptId} />
                              ))}
                              <Stamp status={status(f.id)} />
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}
              </Sec>

              <Sec id="evidence" n={4} title="Cross-source evidence">
                <p className="mb-4">How the analysed documents line up behind each finding. Document IDs refer to the source list in section 7.</p>
                <Table head={['Finding', 'Supporting', 'Context', 'Contradicting', 'Assessment']}>
                  {ordered.map((f) => {
                    const by = sourcesByStance(f)
                    return (
                      <tr key={f.id} className="border-b border-line align-top print:break-inside-avoid">
                        <td className="py-2 pr-4 text-ink-900">
                          <span className="mr-1.5 font-mono text-[10.5px] text-ink-400">{f.id}</span>
                          {f.title}
                        </td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-ink-800">{by.supports.join(', ') || '—'}</td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-ink-500">{by.context.join(', ') || '—'}</td>
                        <td className="py-2 pr-3 font-mono text-[11px] text-[#9C3A5E]">{by.contradicts.join(', ') || '—'}</td>
                        <td className="py-2 text-ink-700">{agreementLabel[agreementOf(f)]}</td>
                      </tr>
                    )
                  })}
                </Table>
                {project.connections.length > 0 && (
                  <div className="mt-6 space-y-3">
                    {project.connections.map((k) => (
                      <p key={k.id} className="print:break-inside-avoid">
                        <strong className="font-semibold text-ink-900">{k.title}.</strong> {k.description}{' '}
                        <span className="font-sans text-[11px] text-ink-500">
                          ({k.from.sourceId} and {k.to.sourceId}, {k.strength.toLowerCase()} strength)
                        </span>
                        <Sup id={k.from.excerptId} />
                        <Sup id={k.to.excerptId} />
                      </p>
                    ))}
                  </div>
                )}
                {project.trends.length > 0 && (
                  <>
                    <h3 className="mb-2 mt-7 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Patterns across documents</h3>
                    <div className="space-y-3">
                      {project.trends.map((t) => (
                        <p key={t.id} className="print:break-inside-avoid">
                          <strong className="font-semibold text-ink-900">{t.title}.</strong> {t.description}{' '}
                          <span className="font-sans text-[11px] text-ink-500">
                            ({t.direction.toLowerCase()}
                            {t.horizon && t.horizon !== 'Not stated' ? `, ${t.horizon}` : ''}; {t.sourceIds.join(', ')})
                          </span>
                          {t.evidence?.map((x) => (
                            <Sup key={x} id={x} />
                          ))}
                        </p>
                      ))}
                    </div>
                    <Caption>Direction and horizon are AI interpretations of the cited passages; no quantitative trend data is implied.</Caption>
                  </>
                )}
              </Sec>

              <Sec id="uncertainty" n={5} title="Contradictions and uncertainties">
                {project.contradictions.length === 0 ? (
                  <p>No contradictions between comparable claims were found in the {facts?.focused ? 'passages read' : 'documents analysed'}.</p>
                ) : (
                  <div className="space-y-4">
                    {project.contradictions.map((c) => (
                      <div key={c.id} className="border-t border-line pt-3 print:break-inside-avoid">
                        <div className="flex flex-wrap items-baseline gap-x-2 font-sans">
                          <span className="font-mono text-[10.5px] text-ink-400">{c.id}</span>
                          <span className="text-[13px] font-semibold text-ink-900">{c.title}</span>
                          <span className="ml-auto text-[11px] text-ink-500">
                            {c.comparability === 'unclear' ? 'comparability not established · ' : ''}
                            {c.severity.toLowerCase()} severity
                          </span>
                        </div>
                        <div className="mt-2 grid gap-4 text-[13.5px] md:grid-cols-2">
                          <p>
                            <span className="block font-sans text-[10.5px] font-medium uppercase tracking-[0.06em] text-ink-500">Claim A</span>
                            {c.claimA.text}
                            <Sup id={c.claimA.excerptId} />
                          </p>
                          <p>
                            <span className="block font-sans text-[10.5px] font-medium uppercase tracking-[0.06em] text-ink-500">Claim B</span>
                            {c.claimB.text}
                            <Sup id={c.claimB.excerptId} />
                          </p>
                        </div>
                        <p className="mt-2 font-sans text-[12px] leading-relaxed text-ink-600">
                          <span className="font-medium text-ink-800">AI assessment: </span>
                          {c.assessment}
                          {c.scopeCheck && (
                            <span className="mt-1 block">
                              <span className="font-medium text-ink-800">Period, place and definition check (AI): </span>
                              {c.scopeCheck}
                            </span>
                          )}
                          {isLive && (
                            <span className="mt-1 block">
                              <span className="font-medium text-accent-700">Analyst decision: </span>
                              {c.review
                                ? `${c.review.status}${c.review.note ? `, ${c.review.note}` : ''} (${c.review.by}, ${new Date(c.review.updatedAt).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })})`
                                : 'not yet reviewed.'}
                            </span>
                          )}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
                {(single.length > 0 || unsupported.length > 0) && (
                  <p className="mt-4">
                    {single.length > 0 && (
                      <>
                        {single.length === 1 ? 'One finding rests' : `${single.length} findings rest`} on a single document ({single.map((f) => f.id).join(', ')}) and should be corroborated before
                        being relied on.{' '}
                      </>
                    )}
                    {unsupported.length > 0 && <>{unsupported.map((f) => f.id).join(', ')} {unsupported.length === 1 ? 'has' : 'have'} no verified supporting quotation.</>}
                  </p>
                )}
                {project.openQuestions.length > 0 && (
                  <>
                    <h3 className="mb-2 mt-6 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Open questions</h3>
                    <Table head={['Priority', 'Question', 'Why it matters', 'Suggested sources']}>
                      {project.openQuestions.map((q) => (
                        <tr key={q.id} className="border-b border-line align-top print:break-inside-avoid">
                          <td className="py-2.5 pr-3 text-ink-700">{q.priority}</td>
                          <td className="py-2.5 pr-4 font-medium text-ink-900">{q.question}</td>
                          <td className="py-2.5 pr-4 text-ink-600">{q.why}</td>
                          <td className="py-2.5 text-ink-600">{q.suggestedSources}</td>
                        </tr>
                      ))}
                    </Table>
                  </>
                )}
              </Sec>

              <Sec id="implications" n={6} title="Strategic implications">
                <div className="space-y-6">
                  {project.implications.map((im, i) => {
                    const basis = project.findings.filter((f) => im.findingIds.includes(f.id))
                    const allVerified = basis.length > 0 && basis.every((f) => status(f.id) === 'verified')
                    return (
                      <div key={im.id} className="grid grid-cols-[34px_1fr] gap-2 print:break-inside-avoid">
                        <div className="tnum pt-0.5 font-sans text-[13px] font-semibold text-ink-400">6.{i + 1}</div>
                        <div>
                          <h3 className="font-serif text-[16.5px] font-semibold text-ink-900">{im.title}</h3>
                          <p className="mt-1">{im.description}</p>
                          <p className="mt-1 font-sans text-[11.5px] text-ink-500">
                            {im.label} · {im.horizon.toLowerCase()} · based on{' '}
                            {basis.map((f, j) => (
                              <span key={f.id}>
                                {j > 0 && ', '}
                                {f.id} ({stamp[status(f.id)].label.toLowerCase()})
                              </span>
                            ))}
                            {!allVerified && <span className="text-[#8A5D0A]"> · rests partly on unverified findings</span>}
                          </p>
                        </div>
                      </div>
                    )
                  })}
                </div>
                {project.recommendations.length > 0 && (
                  <>
                    <h3 className="mb-2 mt-7 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Recommended next steps</h3>
                    <ol className="space-y-2">
                      {project.recommendations.map((r, i) => (
                        <li key={i} className="grid grid-cols-[34px_1fr] gap-2">
                          <span className="tnum font-sans text-[13px] font-semibold text-ink-400">{i + 1}.</span>
                          <span>{r}</span>
                        </li>
                      ))}
                    </ol>
                  </>
                )}
                <Caption>Implications and next steps are AI interpretations of the findings above, not analyst recommendations, unless an analyst has verified the findings they rest on.</Caption>
              </Sec>

              <Sec id="references" n={7} title="Source references" meta={`${analysedSources.length} documents · ${refs.length} quotations`}>
                <ol className="space-y-1 font-sans text-[12px]">
                  {analysedSources.map((s) => (
                    <li key={s.id} className="grid grid-cols-[34px_1fr] gap-2">
                      <span className="font-mono text-ink-500">{s.id}</span>
                      <span className="text-ink-800">
                        {s.title}
                        {s.publisher && s.publisher !== 'Uploaded document' ? `, ${s.publisher}` : ''}
                        {s.date && s.date !== '—' ? `, ${s.date}` : ''}
                        {s.filename ? <span className="text-ink-400"> · {s.filename}</span> : null}
                      </span>
                    </li>
                  ))}
                </ol>
                <h3 className="mb-2 mt-6 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Quotations cited</h3>
                <ol className="space-y-2.5 font-sans text-[12px]">
                  {refs.map((id, i) => {
                    const ex = excerptById.get(id)
                    const src = ex && sourceById.get(ex.sourceId)
                    if (!ex || !src) return null
                    return (
                      <li key={id} id={`ref-${i + 1}`} className="grid scroll-mt-32 grid-cols-[34px_1fr] gap-2 print:break-inside-avoid">
                        <span className="tnum font-semibold text-accent-700">[{i + 1}]</span>
                        <div>
                          <div className="text-ink-800">
                            <span className="font-mono">{ex.sourceId}</span> · {src.title}, {ex.location}
                            {ex.passageId && <span className="text-ink-400"> · passage {ex.passageId}</span>}
                          </div>
                          <div className="mt-0.5 font-serif text-[12.5px] italic text-ink-600">“{isLive ? ex.highlight ?? ex.text : ex.text}”</div>
                        </div>
                      </li>
                    )
                  })}
                </ol>
              </Sec>

              <Sec id="coverage" n={8} title="Coverage and limitations">
                <ul className="list-disc space-y-1.5 pl-5 font-sans text-[12.5px] leading-relaxed text-ink-700">
                  {facts && <li>{facts.scope}</li>}
                  {facts && <li>{facts.reading}</li>}
                  {isLive && project.analysis?.validation?.citations && (
                    <li>
                      {project.analysis.validation.citations.valid} quotations were matched against the extracted source text
                      {project.analysis.validation.citations.rejected ? `; ${project.analysis.validation.citations.rejected} could not be found and were discarded` : ''}. A match confirms that the words
                      appear in the source, not that the interpretation is correct.
                    </li>
                  )}
                  <li>
                    {verifiedN} of {project.findings.length} findings have been verified by an analyst; {counts[1].n} are unreviewed drafts, {counts[2].n} flagged and {counts[3].n} rejected
                    {scope === 'verified' ? '. This copy shows verified findings only.' : '. Rejected findings are omitted from this brief.'}
                  </li>
                  {project.analysis?.stale
                    .filter((x) => !x.startsWith('This analysis covers'))
                    .map((x) => (
                      <li key={x} className="text-[#8A5D0A]">
                        {x}
                      </li>
                    ))}
                  <li>Evidence basis counts independent documents with verified supporting quotations; it is not a probability that a claim is true.</li>
                  {!isLive && <li>{SYNTHETIC_NOTICE}</li>}
                </ul>
              </Sec>

              {project.competitors.length > 0 && (
                <Sec id="appendix" n={9} title="Appendix: company comparison">
                  {project.landscapeInsights.length > 0 && (
                    <ul className="mb-4 space-y-1">
                      {project.landscapeInsights.map((t) => (
                        <li key={t}>{t.replace(/\.$/, '')}.</li>
                      ))}
                    </ul>
                  )}
                  <div className="overflow-x-auto">
                    <table className="w-full font-sans text-[11.5px] print:text-[10px]">
                      <thead>
                        <tr className="border-y border-ink-800 text-left text-[10px] uppercase tracking-wide text-ink-600">
                          <th className="py-2 pr-3 font-semibold">Company</th>
                          {project.themes.map((t) => (
                            <th key={t} className="py-2 pr-3 font-semibold">
                              {t}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {project.competitors.map((c) => (
                          <tr key={c.id} className="border-b border-line align-top print:break-inside-avoid">
                            <td className="py-2 pr-3">
                              <div className="font-semibold text-ink-900">{c.name}</div>
                              <div className="text-[10.5px] text-ink-500">{c.segment}</div>
                            </td>
                            {project.themes.map((t) => {
                              const cell = project.matrix[c.id]?.[t]
                              if (!cell) return <td key={t} />
                              const p = positionOf(cell)
                              return (
                                <td key={t} className="py-2 pr-3">
                                  <span className="flex items-center gap-1.5">
                                    <span className={cn('size-2 shrink-0 rounded-full', cell.sourceIds.length ? positionStyle[p].dot : 'border border-ink-400')} />
                                    <span className={cn('text-ink-800', !cell.sourceIds.length && 'italic text-ink-500')}>{cell.label}</span>
                                  </span>
                                </td>
                              )
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Caption>
                    {(['Advantage', 'Parity', 'Gap'] as Position[]).map((p) => (
                      <span key={p} className="mr-3 inline-flex items-center gap-1">
                        <span className={cn('size-2 rounded-full', positionStyle[p].dot)} /> {positionStyle[p].label}
                      </span>
                    ))}
                    {isLive ? 'Positions are AI assessments from quoted passages within this peer set, not measured scores.' : 'Positions are analyst-coded within this peer set, not measured scores.'}
                  </Caption>
                </Sec>
              )}

              <footer className="border-t border-line pt-4 font-sans text-[11px] leading-relaxed text-ink-500">
                <span className="font-medium text-ink-700">Method. </span>
                {isLive ? (
                  <>
                    Findings were generated by {run?.isMock ? 'an offline mock provider (no AI model)' : run?.modelLabel} from the documents listed in section 7, analysed together against the research
                    question. Every cited quotation was matched against the extracted text; unmatched citations were discarded and findings without a verified quotation are marked.
                  </>
                ) : (
                  <>Findings were generated from a defined, fictional source corpus. {SYNTHETIC_NOTICE}</>
                )}
              </footer>
            </div>
          </article>
        </div>
        )}
      </div>
    </AnalysisGate>
  )
}

function Sec({ id, n, title, meta, children }: { id: string; n: number; title: string; meta?: string; children: ReactNode }) {
  return (
    <section id={`sec-${id}`} className="scroll-mt-24">
      <div className="mb-4 flex items-baseline gap-3 border-b border-ink-900 pb-2 print:break-after-avoid">
        <span className="tnum font-sans text-[11px] font-semibold text-accent-700">{String(n).padStart(2, '0')}</span>
        <h2 className="font-serif text-[22px] font-semibold tracking-[-0.01em] text-navy-900">{title}</h2>
        {meta && <span className="ml-auto font-sans text-[11px] text-ink-500">{meta}</span>}
      </div>
      {children}
    </section>
  )
}

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="scroll-thin overflow-x-auto">
    <table className="w-full min-w-[520px] font-sans text-[12.5px]">
      <thead>
        <tr className="border-y border-ink-800 text-left text-[10.5px] uppercase tracking-wide text-ink-600">
          {head.map((h) => (
            <th key={h} className="py-2 pr-4 font-semibold">
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>{children}</tbody>
    </table>
    </div>
  )
}

function Caption({ children }: { children: ReactNode }) {
  return <p className="mt-2.5 font-sans text-[11px] leading-relaxed text-ink-500">{children}</p>
}
