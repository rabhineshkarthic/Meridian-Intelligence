import { AlertTriangle, CheckCircle2, CircleDashed, FileText, Flag, FlaskConical, LayoutDashboard, Printer, ShieldCheck } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Finding, FindingCategory, VerificationStatus } from '@/data/types'
import { SYNTHETIC_NOTICE } from '@/data'
import { positionOf, positionStyle, type Position } from '@/lib/intel'
import { correctionsFor, rankText } from '@/lib/trust'
import { CorrectedText, CorrectionsPanel, TrustBadges, TrustLegend } from '@/components/shared/trust'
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
  { id: 'corrections', label: 'Corrections' },
  { id: 'summary', label: 'Executive summary' },
  { id: 'themes', label: 'Cross-perspective connections' },
  { id: 'market', label: 'Market performance and trends' },
  { id: 'topics', label: 'Consumers, pricing and regulation' },
  { id: 'competitors', label: 'Competitor benchmarking' },
  { id: 'evidence', label: 'Cross-source evidence' },
  { id: 'uncertainty', label: 'Contradictions and uncertainties' },
  { id: 'implications', label: 'Strategic implications' },
  { id: 'recommendations', label: 'Recommendations' },
  { id: 'questions', label: 'Open questions' },
  { id: 'review', label: 'Review status and limitations' },
  { id: 'references', label: 'Supporting sources' },
  { id: 'coverage', label: 'Source coverage' },
]

// Findings are grouped by the workflow module that produced them, or (earlier single-pass runs) by category.
const TOPICS: { key: string; title: string; cats: FindingCategory[] }[] = [
  { key: 'market', title: 'Market performance and trends', cats: ['Market', 'Technology', 'Supply chain', 'Business model'] },
  { key: 'consumers', title: 'Consumers and demand', cats: ['Consumer'] },
  { key: 'pricing', title: 'Pricing and value', cats: ['Pricing'] },
  { key: 'regulation', title: 'Risks, regulation and external factors', cats: ['Regulation', 'Risk'] },
  { key: 'product', title: 'Product and customer experience', cats: ['Product'] },
  { key: 'strategyscan', title: 'Strategic position (evidence scan for Strategy)', cats: ['Strategy'] },
]
// Focus area (Meridian Intelligence) of each report topic; null = shown whenever it has findings.
const TOPIC_FOCUS: Record<string, string> = { market: 'trends', consumers: 'consumer', pricing: 'pricing', regulation: 'risks', product: 'product', strategyscan: 'strategy' }
const topicOf = (f: Finding) => (f.module && TOPICS.some((t) => t.key === f.module) ? f.module : (TOPICS.find((t) => t.cats.includes(f.category))?.key ?? 'market'))
const CATEGORY_LABEL: Record<string, string> = { revision: 'revised figure', definition: 'different definitions', period: 'different periods', geography: 'different geographies', contradiction: 'contradiction' }

const stamp: Record<VerificationStatus, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  verified: { label: 'Analyst-approved', icon: CheckCircle2, cls: 'border-accent-200 bg-accent-50 text-accent-700' },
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
  // The PDF's file name comes from the page title while printing.
  const printNamed = () => {
    const before = document.title
    document.title = `Meridian Intelligence — ${project.name} — Intelligence Brief`
    window.print()
    document.title = before
  }
  const exportPdf = () => (mode === 'report' ? printNamed() : setMode('report', printNamed))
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
    project.sourceDifferences?.forEach((c) => [c.claimA.excerptId, c.claimB.excerptId].forEach(add))
    return order
  }, [ordered, project])
  const refNo = (id: string) => refs.indexOf(id) + 1

  useEffect(() => {
    const root = document.getElementById('main-scroll')
    if (!root) return
    const onScroll = () => {
      let cur = SECTIONS[0].id
      for (const s of SECTIONS) {
        if (!document.getElementById(`sec-${s.id}`)) continue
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
  const activeCorrections = (project.corrections ?? []).filter((c) => c.status === 'active')
  const hasCorrections = activeCorrections.length > 0 || (project.systemNotes?.length ?? 0) > 0 || (project.corrections?.length ?? 0) > 0
  const byTopic: Record<string, Finding[]> = Object.fromEntries(TOPICS.map((t) => [t.key, ordered.filter((f) => topicOf(f) === t.key)]))
  // Focused analyses report only the selected areas; unselected areas are listed as not assessed, never as failed.
  const analysisScope = project.workflow?.scope ?? null
  const synth = project.workflow?.synthesis ?? null
  const inScope = (area: string) => !analysisScope || analysisScope.selected.some((f) => f.key === area)
  const topicModule = (k: string) => {
    const m = project.workflow?.modules.find((x) => x.key === k)
    return m && m.status !== 'not_selected' ? m : undefined
  }
  const showTopic = (k: string) => byTopic[k].length > 0 || (!!topicModule(k) && inScope(TOPIC_FOCUS[k]))
  const otherTopics = TOPICS.filter((t) => t.key !== 'market' && showTopic(t.key))
  const show: Record<string, boolean> = {
    corrections: hasCorrections,
    themes: (project.synthesisThemes?.length ?? 0) > 0 || !!synth,
    market: !analysisScope || showTopic('market'),
    topics: otherTopics.length > 0,
    competitors: inScope('competitors') || project.competitors.length > 0,
    implications: inScope('strategy') || project.implications.length > 0,
    recommendations: inScope('strategy') || project.recommendations.length > 0,
  }
  const topicsTitle = analysisScope ? 'Findings by focus area' : 'Consumers, pricing and regulation'
  const sections = SECTIONS.filter((x) => show[x.id] ?? true).map((x) => (x.id === 'topics' ? { ...x, label: topicsTitle } : x))
  const num = (id: string) => sections.findIndex((x) => x.id === id) + 1
  const priorityIds = new Set(priority.map((f) => f.id))

  const findingBlock = (f: Finding, label: string) => {
    const st = status(f.id)
    const note = verification(f.id).note
    const by = sourcesByStance(f)
    const fixes = correctionsFor(project.corrections, 'finding', f.id)
    const doubts = (f.checks ?? []).filter((c) => !['single_source'].includes(c.kind))
    return (
      <div key={f.id} className="grid grid-cols-[34px_1fr] gap-2 print:break-inside-avoid" data-priority-finding={f.id} data-report-finding={f.id}>
        <div className="tnum pt-0.5 font-sans text-[13px] font-semibold text-ink-400">{label}</div>
        <div className={cn('border-l-2 pl-4', st === 'verified' ? 'border-accent-500' : 'border-dashed border-[#E2C88E]')}>
          <div className="mb-1.5 flex flex-wrap items-center gap-2">
            <Stamp status={st} />
            {priorityIds.has(f.id) && <span className="font-sans text-[10.5px] font-semibold uppercase tracking-wide text-navy-700">Priority</span>}
            <span className="font-sans text-[11.5px] text-ink-500">
              {by.supports.length ? `supported by ${by.supports.join(', ')}` : 'no supporting document'}
              {by.contradicts.length ? ` · contradicted by ${by.contradicts.join(', ')}` : ''} · impact {f.impact.toLowerCase()}
              {f.period ? ` · ${f.period}` : ''}
              {f.nature && f.nature !== 'historical' ? ` · ${f.nature}` : ''}
            </span>
          </div>
          <h3 className="font-serif text-[17px] font-semibold leading-snug text-ink-900">{f.title}</h3>
          <p className="mt-1">
            {f.statement}
            {f.evidence.map((e) => (
              <Sup key={e.excerptId} id={e.excerptId} />
            ))}
          </p>
          {f.definition && <p className="mt-1 font-sans text-[11.5px] text-ink-500">Definition: {f.definition}</p>}
          {f.origins && f.origins.length > 0 && (
            <p className="mt-1 font-sans text-[11.5px] text-ink-500" data-finding-origins>
              From earlier {f.origins.length === 1 ? 'analysis' : 'analyses'}: {f.origins.map((o) => `${o.alias} (${o.runLabel}) ${o.findingId}`).join(' · ')}
              {f.origins.length > 1 ? ' · the same evidence, counted once' : ''}
            </p>
          )}
          <TrustBadges finding={f} className="mt-1.5" />
          {doubts.length > 0 && <p className="mt-1 font-sans text-[11.5px] text-[#8A5D0A]">Checks: {doubts.map((c) => c.text).join(' ')}</p>}
          <p className="mt-1.5 font-sans text-[12px] text-ink-500">
            <span className="font-medium text-ink-600">{isLive ? 'AI interpretation: ' : 'Basis: '}</span>
            {f.rationale}
          </p>
          {fixes.map((c) => (
            <p key={c.id} className="mt-1.5 border-l-2 border-[#9C3A5E] pl-2.5 font-sans text-[12px] text-[#9C3A5E]" data-correction={c.id}>
              <span className="font-medium">{c.status === 'active' ? 'Correction' : 'Resolved correction'} ({c.author}): </span>
              {c.text}
            </p>
          ))}
          {note && (
            <p className="mt-1.5 border-l-2 border-accent-600 pl-2.5 font-sans text-[12px] text-ink-700">
              <span className="font-medium">Analyst note: </span>
              {note}
            </p>
          )}
        </div>
      </div>
    )
  }

  const topicBody = (k: string) => {
    const list = byTopic[k] ?? []
    const m = topicModule(k)
    if (!list.length)
      return (
        <p className="font-sans text-[12.5px] text-ink-500" data-topic-empty={k}>
          {m ? `${m.statusLabel}. ${m.notes[0] ?? ''}` : 'No findings on this topic in this analysis.'} Nothing has been added to fill this section.
        </p>
      )
    return (
      <div className="space-y-7">
        {m && m.status !== 'verified' && <p className="font-sans text-[12px] text-[#8A5D0A]">Module status: {m.statusLabel}. {m.notes.slice(0, 2).join(' ')}</p>}
        {list.map((f, i) => findingBlock(f, `${num(k === 'market' ? 'market' : 'topics')}.${k === 'market' ? i + 1 : `${TOPICS.findIndex((t) => t.key === k)}.${i + 1}`}`))}
      </div>
    )
  }

  const competitorSection = () => {
    const b = project.benchmark
    const comp = project.competitors
    if (!b && !comp.length) return <p className="font-sans text-[12.5px] text-ink-500">This analysis contains no competitor benchmarking. {topicModule('competitors')?.statusLabel ?? ''}</p>
    return (
      <div className="space-y-6 font-sans text-[12.5px]">
        {comp.length > 0 && (
          <div>
            <h3 className="mb-2 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Companies identified</h3>
            <ul className="space-y-1.5">
              {comp.map((c) => (
                <li key={c.id} className="print:break-inside-avoid">
                  <span className="font-semibold text-ink-900">{c.name}</span>
                  {c.roleLabel && <span className="text-ink-500"> · {c.roleLabel}</span>}
                  {c.segment && c.segment !== 'Not stated' && <span className="text-ink-500"> · {c.segment}</span>}
                  <span className="text-ink-700"> — {c.summary}</span>
                  {c.evidence?.map((e) => <Sup key={e} id={e} />)}
                  {(c.profile?.length ?? 0) > 0 && (
                    <ul className="mt-1 list-disc pl-5 text-ink-700">
                      {c.profile!.map((x, i) => (
                        <li key={i}>
                          <span className="font-medium">{x.dimension}:</span> {x.text}
                          {x.evidence.map((e) => <Sup key={e} id={e} />)}
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {b && b.groups.map((g) => (
          <div key={g.id} className="print:break-inside-avoid">
            <h3 className="text-[13px] font-semibold text-ink-900">{g.metric}</h3>
            <p className="text-[11.5px] text-ink-500">
              {g.unit} · {g.period} · {g.geography}
              {g.direction !== 'neither' ? ` · ${g.direction} is favourable` : ''}
            </p>
            <Table head={['Company', 'Stated value', 'Rank among these companies', 'Source']}>
              {[...g.cells].sort((a, c) => (a.rank ?? 99) - (c.rank ?? 99)).map((c) => (
                <tr key={c.id} className="border-b border-line align-top">
                  <td className="py-1.5 pr-3 text-ink-900">{c.company}</td>
                  <td className="tnum py-1.5 pr-3 text-ink-900">
                    {c.display}
                    {c.evidence.map((e) => <Sup key={e} id={e} />)}
                  </td>
                  <td className="py-1.5 pr-3 text-ink-700">{rankText(c, g.marketContext?.label) || '—'}</td>
                  <td className="py-1.5 font-mono text-[11px] text-ink-600">{c.sourceIds.join(', ')}</td>
                </tr>
              ))}
            </Table>
            {g.marketContext && <Caption>Market-wide context: {g.marketContext.note}</Caption>}
            {g.smallBaseNote && <Caption>{g.smallBaseNote}</Caption>}
            {g.notes.map((n) => <Caption key={n}>{n}</Caption>)}
          </div>
        ))}
        {b && b.groups.length === 0 && <p className="text-ink-500">No like-for-like comparison could be verified from the documents.</p>}
        {(b?.suppliers?.length ?? 0) > 0 && <p className="text-ink-600">Not compared (suppliers, not direct competitors): {b!.suppliers!.map((x) => x.name).join(', ')}.</p>}
        {(b?.notAssessed?.length ?? 0) > 0 && <p className="text-ink-600">Named in the documents but not assessed (too little evidence): {b!.notAssessed!.map((x) => `${x.company} (${x.reason})`).join('; ')}.</p>}
        {b && (b.notComparable.length > 0 || b.missing.length > 0) && (
          <div>
            <h3 className="mb-1 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Not compared, and why</h3>
            <ul className="list-disc space-y-0.5 pl-5 text-[12px] text-ink-600">
              {b.notComparable.map((x) => <li key={x.factId}>{x.company}, {x.metric} ({x.display}): {x.reason}</li>)}
              {b.missing.map((x, i) => <li key={`m${i}`}>{x.company}, {x.metric}: no value in the passages provided</li>)}
            </ul>
          </div>
        )}
        {(project.insightDetails?.length ?? project.landscapeInsights.length) > 0 && (
          <div>
            <h3 className="mb-1 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">AI interpretation of the comparison</h3>
            <ul className="list-disc space-y-0.5 pl-5 text-ink-700">
              {(project.insightDetails?.map((i) => i.text) ?? project.landscapeInsights).map((t) => <li key={t}>{t}</li>)}
            </ul>
          </div>
        )}
        {!b && comp.length > 0 && project.themes.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full font-sans text-[11.5px] print:text-[10px]">
              <thead>
                <tr className="border-y border-ink-800 text-left text-[10px] uppercase tracking-wide text-ink-600">
                  <th className="py-2 pr-3 font-semibold">Company</th>
                  {project.themes.map((t) => <th key={t} className="py-2 pr-3 font-semibold">{t}</th>)}
                </tr>
              </thead>
              <tbody>
                {comp.map((c) => (
                  <tr key={c.id} className="border-b border-line align-top print:break-inside-avoid">
                    <td className="py-2 pr-3 font-semibold text-ink-900">{c.name}</td>
                    {project.themes.map((t) => {
                      const cell = project.matrix[c.id]?.[t]
                      if (!cell) return <td key={t} />
                      const p = positionOf(cell)
                      return (
                        <td key={t} className="py-2 pr-3">
                          <span className="flex items-center gap-1.5">
                            <span className={cn('size-2 shrink-0 rounded-full', positionStyle[p].dot)} />
                            <span className="text-ink-800">{cell.label}</span>
                          </span>
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <Caption>
              {(['Advantage', 'Parity', 'Gap'] as Position[]).map((p) => (
                <span key={p} className="mr-3 inline-flex items-center gap-1">
                  <span className={cn('size-2 rounded-full', positionStyle[p].dot)} /> {positionStyle[p].label}
                </span>
              ))}
              {isLive ? 'Positions are AI assessments from quoted passages within this peer set, not measured scores.' : 'Positions are analyst-coded within this peer set, not measured scores.'}
            </Caption>
          </div>
        )}
      </div>
    )
  }

  const recommendationList = () => {
    const details = project.recommendationDetails ?? []
    if (!details.length && !project.recommendations.length) return <p className="font-sans text-sm text-ink-500">No recommendations were returned or linked to verified findings.</p>
    if (!details.length)
      return (
        <ol className="list-decimal space-y-2 pl-5">
          {project.recommendations.map((r, i) => <li key={i}>{r}</li>)}
        </ol>
      )
    return (
      <div className="space-y-6">
        {details.map((r, i) => (
          <div key={r.id} className="grid grid-cols-[34px_1fr] gap-2 print:break-inside-avoid" data-report-recommendation={r.id}>
            <div className="tnum pt-0.5 font-sans text-[13px] font-semibold text-ink-400">{num('recommendations')}.{i + 1}</div>
            <div>
              <h3 className="font-serif text-[16.5px] font-semibold text-ink-900">{r.title}</h3>
              <dl className="mt-1 space-y-1 font-sans text-[12.5px] leading-relaxed text-ink-700">
                {r.owner && <div><dt className="inline font-semibold">For: </dt><dd className="inline">{r.owner}</dd></div>}
                <div><dt className="inline font-semibold">Rationale: </dt><dd className="inline">{r.text}</dd></div>
                <div>
                  <dt className="inline font-semibold">Market evidence: </dt>
                  <dd className="inline">{r.findingIds.length ? r.findingIds.map((id) => `${id} (${stamp[status(id)].label.toLowerCase()})`).join(', ') : 'none linked'}</dd>
                </div>
                <div><dt className="inline font-semibold">Competitor evidence: </dt><dd className="inline">{r.cellIds?.length ? r.cellIds.join(', ') : 'none linked'}</dd></div>
                {r.risks && <div><dt className="inline font-semibold">Risks and uncertainties: </dt><dd className="inline">{r.risks}</dd></div>}
                {r.implementation && <div><dt className="inline font-semibold">Implementation: </dt><dd className="inline">{r.implementation}</dd></div>}
                {r.validate && <div><dt className="inline font-semibold">Validate before acting: </dt><dd className="inline">{r.validate}</dd></div>}
                <div className="text-ink-500">{r.priority} priority · {r.horizon}</div>
                {(r.checks?.length ?? 0) > 0 && <div className="text-[#8A5D0A]">Meridian Intelligence checks: {r.checks!.map((c) => c.text).join(' ')}</div>}
              </dl>
            </div>
          </div>
        ))}
        <Caption>Recommendations are AI interpretations of the findings above. They are not analyst recommendations unless an analyst has approved the findings they rest on.</Caption>
      </div>
    )
  }

  const sourceCoverage = () => {
    const dc = project.documentCoverage
    return (
      <div className="font-sans text-[12px]">
        {dc && (
          <p className="mb-3 text-[12.5px] text-ink-700">
            {dc.uploaded} documents uploaded, {dc.indexed} indexed, {dc.selected} selected, {dc.sentToAi} sent to the AI ({dc.passagesSent.toLocaleString()} of {dc.passagesIndexed.toLocaleString()} passages) and {dc.cited} cited in the verified results.
          </p>
        )}
        <Table head={['Document', 'Publisher (independent source)', 'Passages indexed', 'Sent to AI', 'Quotations cited']}>
          {analysedSources.map((s) => {
            const r = dc?.perSource[s.id]
            return (
              <tr key={s.id} className="border-b border-line align-top">
                <td className="py-1.5 pr-3 text-ink-800"><span className="font-mono text-ink-500">{s.id}</span> {s.title}</td>
                <td className="py-1.5 pr-3 text-ink-600">{s.independenceGroup ?? s.publisher}</td>
                <td className="tnum py-1.5 pr-3 text-ink-700">{r?.indexed ?? s.passageCount ?? '—'}</td>
                <td className={cn('tnum py-1.5 pr-3', r && r.sent === 0 ? 'text-[#9C3A5E]' : 'text-ink-700')}>{r ? r.sent : '—'}</td>
                <td className="tnum py-1.5 text-ink-700">{r ? r.cited : '—'}</td>
              </tr>
            )
          })}
        </Table>
        {dc && dc.notSent.length > 0 && <Caption>Selected but never sent to the AI: {dc.notSent.map((x) => x.sourceId).join(', ')}.</Caption>}
        {dc && dc.unusedRelevant.length > 0 && <Caption>Relevant passages that did not fit within the task limits: {dc.unusedRelevant.map((x) => x.sourceId).join(', ')}.</Caption>}
      </div>
    )
  }

  const statusNote = (
    <>
              {!isLive ? (
                <>
                  <strong className="font-semibold text-ink-800">Synthetic demonstration.</strong> {SYNTHETIC_NOTICE}
                </>
              ) : run?.isMock ? (
                <>
                  <strong className="font-semibold text-ink-800">Mock analysis, not AI-generated.</strong> Produced by Meridian Intelligence&apos;s offline test provider. Quotations are real, but relevance and relationships
                  were not assessed. Not for client use.
                </>
              ) : (
                <>
                  <strong className="font-semibold text-ink-800">
                    {verifiedN === 0
                      ? 'AI-generated analysis, not yet reviewed by an analyst.'
                      : verifiedN === project.findings.length
                        ? 'AI-generated analysis; every finding approved by an analyst.'
                        : 'AI-generated analysis, partly approved by an analyst.'}
                  </strong>{' '}
                  Findings marked “unverified draft” have not been approved by an analyst and should not be presented as confirmed. A matched citation shows the quoted words exist in the source, not that the claim is correct.
                  {project.reviewPace?.rapid ? ` ${project.reviewPace.note}` : ''}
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
          description="The saved analysis as a deliverable: an executive visual brief, or the complete research report. Only analyst-approved findings should be presented as confirmed."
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
              {sections.map((s, i) => (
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
                <span>Meridian Intelligence · Intelligence Brief</span>
                <span>{project.code}</span>
              </div>
              <h1 className="mt-10 max-w-[600px] font-serif text-[32px] font-semibold leading-[1.12] tracking-[-0.01em]">{project.name}</h1>
              {project.takeaway && <p className="mt-4 max-w-[620px] font-serif text-[17px] italic leading-snug text-navy-300">{project.takeaway}</p>}
              <dl className="mt-10 grid grid-cols-2 gap-6 border-t border-white/10 pt-4 text-[11px] md:grid-cols-4">
                {[
                  ['Date of analysis', briefDate],
                  ['Documents analysed', `${sourceCount}${isLive ? ` of ${project.sources.length}` : ''}`],
                  ['Citations matched to source', isLive && project.analysis?.validation?.citations ? String(project.analysis.validation.citations.valid) : String(refs.length)],
                  ['Analyst review', `${verifiedN} of ${project.findings.length} findings approved${project.reviewPace?.rapid ? ' (rapid, no notes)' : ''}`],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt className="text-navy-400">{k}</dt>
                    <dd className="mt-0.5 font-medium text-white">{v}</dd>
                  </div>
                ))}
              </dl>
              {(analysisScope || synth) && (
                <p className="mt-4 text-[11.5px] text-navy-300" data-cover-scope>
                  {synth ? <span className="font-semibold text-white">Grand Synthesis of {synth.sources.length} analyses · </span> : null}
                  {analysisScope && <>Assessed: <span className="text-white">{analysisScope.selected.map((f) => f.label).join(' · ')}</span></>}
                  {analysisScope && analysisScope.notSelected.length > 0 && <> · Not assessed: {analysisScope.notSelected.map((f) => f.label).join(', ')}</>}
                </p>
              )}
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
              <Sec id="scope" n={num('scope')} title="Research question and scope">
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
                {project.scope.length > 0 && <p className="mt-1 font-sans text-[12px] text-ink-500">Project scope: {project.scope.join(' · ')}</p>}
                {analysisScope && (
                  <div className="mt-4 rounded-sm border border-line bg-canvas px-4 py-3 font-sans text-[12.5px]" data-report-scope>
                    <div>
                      <span className="font-semibold text-ink-900">Focus areas assessed: </span>
                      {analysisScope.selected.map((f) => f.label).join(' · ')}
                    </div>
                    {analysisScope.notSelected.length > 0 && (
                      <div className="mt-1 text-ink-600">
                        <span className="font-semibold">Not assessed (not selected): </span>
                        {analysisScope.notSelected.map((f) => f.label).join(' · ')}. This report draws no conclusion about these areas.
                      </div>
                    )}
                  </div>
                )}
                {synth && (
                  <div className="mt-4 font-sans text-[12.5px]" data-report-synthesis>
                    <h3 className="mb-1 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Analyses combined in this Grand Synthesis</h3>
                    <Table head={['', 'Analysis', 'Completed', 'Focus', 'Verified findings', 'Limitations']}>
                      {synth.sources.map((x) => (
                        <tr key={x.alias} className="border-b border-line align-top">
                          <td className="py-1.5 pr-3 font-mono text-[11px] text-ink-500">{x.alias}</td>
                          <td className="py-1.5 pr-3 text-ink-900">{x.runLabel} · {x.question}</td>
                          <td className="py-1.5 pr-3 text-ink-700">{(x.completedAt || '').slice(0, 10)}</td>
                          <td className="py-1.5 pr-3 text-ink-700">{x.focus.join(', ') || 'Full analysis (earlier version)'}</td>
                          <td className="tnum py-1.5 pr-3 text-ink-700">{x.findings}</td>
                          <td className="py-1.5 text-ink-600">{x.limitations || 'None recorded'}</td>
                        </tr>
                      ))}
                    </Table>
                    <Caption>
                      The original analyses are unchanged. Their verified findings were re-checked against the documents; {synth.duplicatesMerged} duplicate finding
                      {synth.duplicatesMerged === 1 ? '' : 's'} (the same statement or the same quotations) were merged and counted once. Independent sources count organisations behind the
                      documents, not analyses.
                    </Caption>
                    {synth.warnings.map((w) => (
                      <Caption key={w}>{w}</Caption>
                    ))}
                  </div>
                )}
              </Sec>

              {hasCorrections && (
                <Sec id="corrections" n={num('corrections')} title="Corrections" meta={`${activeCorrections.length} active`}>
                  <p className="mb-3 font-sans text-[12.5px] text-ink-600">The AI output is reproduced unchanged in this report. Where Meridian Intelligence or an analyst found a statement to be inaccurate, the correction is listed here and shown beside the statement.</p>
                  <CorrectionsPanel printable />
                </Sec>
              )}

              <Sec id="summary" n={num('summary')} title="Executive summary">
                <p className="first-letter:float-left first-letter:mr-1.5 first-letter:font-serif first-letter:text-[46px] first-letter:font-semibold first-letter:leading-[0.9] first-letter:text-navy-900">
                  <CorrectedText text={project.executiveSummary} corrections={correctionsFor(project.corrections, 'executiveSummary')} />
                </p>
                {isLive && <Caption>AI-generated interpretation, written by {run?.isMock ? 'the mock provider' : run?.modelLabel} from the cited documents; it has not been edited by an analyst.</Caption>}
                {project.aiLimitations && (
                  <p className="mt-3 font-sans text-[12.5px] text-ink-700" data-report-limitations>
                    <span className="font-semibold">Limitations stated by the AI: </span>
                    <CorrectedText text={project.aiLimitations} corrections={correctionsFor(project.corrections, 'aiLimitations')} />
                  </p>
                )}
                {priority.length > 0 && (
                  <div className="mt-5 font-sans text-[12.5px]">
                    <h3 className="mb-2 text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Priority findings at a glance</h3>
                    <ol className="space-y-1">
                      {priority.map((f) => (
                        <li key={f.id} className="flex flex-wrap items-baseline gap-x-2">
                          <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
                          <span className="text-ink-900">{f.title}</span>
                          <Stamp status={status(f.id)} />
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
              </Sec>

              {show.themes && (
                <Sec id="themes" n={num('themes')} title="Cross-perspective connections" meta="AI interpretation, linked to verified findings">
                  {(project.synthesisThemes ?? []).length === 0 ? (
                    <p className="font-sans text-[12.5px] text-ink-500">No connection between perspectives was verified (each must rest on findings from two perspectives or analyses).</p>
                  ) : (
                    <div className="space-y-4">
                      {project.synthesisThemes!.map((t) => (
                        <div key={t.id} className="print:break-inside-avoid" data-theme={t.id}>
                          <p>
                            <strong className="font-semibold text-ink-900">{t.title}.</strong> {t.text}
                          </p>
                          {t.detail && <p className="mt-0.5 font-sans text-[12px] text-ink-600">{t.detail}</p>}
                          <p className="mt-0.5 font-sans text-[11px] text-ink-500">
                            {t.type} · {t.strength.toLowerCase()} strength · rests on {t.findingIds.join(', ')}
                            {t.analyses.length > 0 ? ` · from ${t.analyses.join(', ')}` : ''}
                          </p>
                        </div>
                      ))}
                    </div>
                  )}
                </Sec>
              )}

              {TOPICS.filter((t) => t.key === 'market' && show.market).map((t) =>
                t.key === 'market' ? (
                  <Sec key={t.key} id="market" n={num('market')} title={t.title} meta={`${byTopic.market.length} finding${byTopic.market.length === 1 ? '' : 's'}`}>
                    {topicBody('market')}
                    {project.trends.length > 0 && (
                      <>
                        <h3 className="mb-2 mt-7 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Trends reported across documents</h3>
                        <div className="space-y-3">
                          {project.trends.map((tr) => (
                            <p key={tr.id} className="print:break-inside-avoid">
                              <strong className="font-semibold text-ink-900">{tr.title}.</strong> {tr.description}{' '}
                              <span className="font-sans text-[11px] text-ink-500">
                                ({tr.direction.toLowerCase()}
                                {tr.horizon && tr.horizon !== 'Not stated' ? `, ${tr.horizon}` : ''}; {tr.sourceIds.join(', ')})
                              </span>
                              {tr.evidence?.map((x) => (
                                <Sup key={x} id={x} />
                              ))}
                            </p>
                          ))}
                        </div>
                        <Caption>Direction and horizon are AI interpretations of the cited passages; no quantitative trend data is implied.</Caption>
                      </>
                    )}
                  </Sec>
                ) : null,
              )}

              {show.topics && (
                <Sec id="topics" n={num('topics')} title={topicsTitle}>
                  {otherTopics.map((t) => (
                    <div key={t.key} className="mb-8 last:mb-0">
                      <h3 className="mb-3 font-serif text-[17px] font-semibold text-navy-900">{t.title}</h3>
                      {topicBody(t.key)}
                    </div>
                  ))}
                </Sec>
              )}

              {show.competitors && (
                <Sec id="competitors" n={num('competitors')} title="Competitor benchmarking">
                  {competitorSection()}
                </Sec>
              )}

              <Sec id="evidence" n={num('evidence')} title="Cross-source evidence and agreements">
                <p className="mb-4">How the analysed documents line up behind each finding. Document IDs refer to the source list in section {num('references')}.</p>
                <Table head={['Finding', 'Supporting', 'Context', 'Contradicting', 'Independent sources']}>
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
                        <td className="py-2 text-ink-700">{f.independence ? `${f.independence.independent} (${f.independence.groups.map((g) => g.label).join(', ')})` : agreementLabel[agreementOf(f)]}</td>
                      </tr>
                    )
                  })}
                </Table>
                {project.connections.length > 0 && (
                  <div className="mt-6 space-y-3">
                    <h3 className="mb-2 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Agreements and links between documents (AI-identified)</h3>
                    {project.connections.map((k) => (
                      <p key={k.id} className="print:break-inside-avoid">
                        <strong className="font-semibold text-ink-900">{k.title}.</strong> {k.description}{' '}
                        <span className="font-sans text-[11px] text-ink-500">
                          ({k.relation.toLowerCase()}; {k.from.sourceId} and {k.to.sourceId}, {k.strength.toLowerCase()} strength)
                        </span>
                        <Sup id={k.from.excerptId} />
                        <Sup id={k.to.excerptId} />
                      </p>
                    ))}
                  </div>
                )}
              </Sec>

              <Sec id="uncertainty" n={num('uncertainty')} title="Contradictions and uncertainties">
                {project.contradictions.length === 0 ? (
                  <p>No contradictions between comparable claims were found in the {facts?.focused || run?.analysisMode === 'workflow' ? 'passages read' : 'documents analysed'}.</p>
                ) : (
                  <div className="space-y-4">
                    {project.contradictions.map((c) => (
                      <div key={c.id} className="border-t border-line pt-3 print:break-inside-avoid">
                        <div className="flex flex-wrap items-baseline gap-x-2 font-sans">
                          <span className="font-mono text-[10.5px] text-ink-400">{c.id}</span>
                          <span className="text-[13px] font-semibold text-ink-900">{c.title}</span>
                          <span className="ml-auto text-[11px] text-ink-500">
                            {c.category && c.category !== 'contradiction' ? `${CATEGORY_LABEL[c.category]} · ` : ''}
                            {c.comparability === 'unclear' ? 'comparability not established · ' : c.comparability === 'not_comparable' ? 'not comparable (different basis) · ' : ''}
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
                {(project.sourceDifferences?.length ?? 0) > 0 && (
                  <div className="mt-6">
                    <h3 className="mb-2 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Revised figures and differences of definition (not contradictions)</h3>
                    <ul className="space-y-2 font-sans text-[12.5px] text-ink-700">
                      {project.sourceDifferences!.map((c) => (
                        <li key={c.id} className="print:break-inside-avoid">
                          <span className="font-semibold text-ink-900">{c.title}</span> <span className="text-ink-500">({CATEGORY_LABEL[c.category ?? 'definition']})</span>: A — {c.claimA.text}
                          <Sup id={c.claimA.excerptId} /> B — {c.claimB.text}
                          <Sup id={c.claimB.excerptId} />
                          {c.assessment && <span className="block text-[11.5px] text-ink-500">AI assessment: {c.assessment}</span>}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </Sec>

              {show.implications && (
              <Sec id="implications" n={num('implications')} title="Strategic implications">
                {project.implications.length === 0 && <p className="font-sans text-sm text-ink-500">No strategic implications were returned or verified.</p>}
                <div className="space-y-6">
                  {project.implications.map((im, i) => {
                    const basis = project.findings.filter((f) => im.findingIds.includes(f.id))
                    const allVerified = basis.length > 0 && basis.every((f) => status(f.id) === 'verified')
                    return (
                      <div key={im.id} className="grid grid-cols-[34px_1fr] gap-2 print:break-inside-avoid">
                        <div className="tnum pt-0.5 font-sans text-[13px] font-semibold text-ink-400">{num('implications')}.{i + 1}</div>
                        <div>
                          <h3 className="font-serif text-[16.5px] font-semibold text-ink-900">{im.title}</h3>
                          <p className="mt-1">{im.description}</p>
                          <p className="mt-1 font-sans text-[11.5px] text-ink-500">
                            AI interpretation · {im.label} · {im.horizon.toLowerCase()} · based on{' '}
                            {basis.map((f, j) => (
                              <span key={f.id}>
                                {j > 0 && ', '}
                                {f.id} ({stamp[status(f.id)].label.toLowerCase()})
                              </span>
                            ))}
                            {!allVerified && <span className="text-[#8A5D0A]"> · rests partly on findings not approved by an analyst</span>}
                          </p>
                        </div>
                      </div>
                    )
                  })}
                </div>
              </Sec>
              )}

              {show.recommendations && (
                <Sec id="recommendations" n={num('recommendations')} title="Recommendations" meta="AI-generated, not analyst-approved">
                  {recommendationList()}
                </Sec>
              )}

              <Sec id="questions" n={num('questions')} title="Open questions and evidence gaps">
                {project.openQuestions.length > 0 ? (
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
                ) : (
                  <p className="font-sans text-sm text-ink-500">No open questions were returned.</p>
                )}
                {(project.evidenceGaps?.length ?? 0) > 0 && (
                  <>
                    <h3 className="mb-2 mt-6 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Evidence gaps reported by the modules</h3>
                    <ul className="list-disc space-y-1 pl-5 font-sans text-[12.5px] text-ink-700">
                      {project.evidenceGaps!.map((g, i) => (
                        <li key={i}>
                          {g.text} <span className="text-ink-400">({project.workflow?.modules.find((m) => m.key === g.module)?.label ?? g.module})</span>
                        </li>
                      ))}
                    </ul>
                  </>
                )}
              </Sec>

              <Sec id="review" n={num('review')} title="Analyst review status and evidence limitations">
                <ul className="list-disc space-y-1.5 pl-5 font-sans text-[12.5px] leading-relaxed text-ink-700">
                  <li>
                    {verifiedN} of {project.findings.length} findings approved by an analyst; {counts[1].n} not yet reviewed, {counts[2].n} flagged and {counts[3].n} rejected
                    {scope === 'verified' ? '. This copy shows approved findings only.' : '. Rejected findings are omitted from this report.'}
                  </li>
                  {project.reviewPace?.rapid && <li className="text-[#8A5D0A]" data-review-pace>{project.reviewPace.note}</li>}
                  {isLive && project.analysis?.validation?.citations && (
                    <li>
                      {project.analysis.validation.citations.valid} quotations were matched against the extracted source text
                      {project.analysis.validation.citations.rejected ? `; ${project.analysis.validation.citations.rejected} could not be found and were discarded` : ''}. A match shows that the words
                      appear in the source, not that the claim or its interpretation is correct.
                    </li>
                  )}
                  {single.length > 0 && (
                    <li className="text-[#8A5D0A]">
                      {single.length} of {included.length} findings rest on a single independent source ({single.map((f) => f.id).join(', ')}); corroborate them before relying on them.
                    </li>
                  )}
                  {unsupported.length > 0 && <li className="text-[#9C3A5E]">{unsupported.map((f) => f.id).join(', ')} {unsupported.length === 1 ? 'has' : 'have'} no matched supporting quotation.</li>}
                  {project.analysis?.stale
                    .filter((x) => !x.startsWith('This analysis covers'))
                    .map((x) => (
                      <li key={x} className="text-[#8A5D0A]">
                        {x}
                      </li>
                    ))}
                  <li>Evidence basis counts independent organisations with matched supporting quotations; it is not a probability that a claim is true.</li>
                  {!isLive && <li>{SYNTHETIC_NOTICE}</li>}
                </ul>
                {project.workflow && (
                  <>
                    <h3 className="mb-2 mt-6 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">Analysis modules (software status, not an analyst review)</h3>
                    <Table head={['Module', 'Status', 'Notes']}>
                      {project.workflow.modules.map((m) => (
                        <tr key={m.key} className="border-b border-line align-top print:break-inside-avoid">
                          <td className="py-2 pr-4 text-ink-900">{m.label}</td>
                          <td className="py-2 pr-4 text-ink-700">{m.statusLabel}</td>
                          <td className="py-2 text-ink-600">{m.notes.slice(0, 3).join(' ')}</td>
                        </tr>
                      ))}
                    </Table>
                  </>
                )}
                <h3 className="mb-2 mt-6 font-sans text-[11px] font-medium uppercase tracking-[0.06em] text-ink-500">What the labels in this report mean</h3>
                <TrustLegend />
              </Sec>

              <Sec id="references" n={num('references')} title="Supporting sources" meta={`${analysedSources.length} documents · ${refs.length} quotations`}>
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

              <Sec id="coverage" n={num('coverage')} title="Source coverage">
                {sourceCoverage()}
              </Sec>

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
