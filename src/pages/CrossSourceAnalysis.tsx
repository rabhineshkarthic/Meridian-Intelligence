import { ArrowRight, ChevronDown, Network, Table2 } from 'lucide-react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import type { FindingCategory, VerificationStatus } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Segmented } from '@/components/ui/primitives'
import { AnalysisGate, usePhaseTimer } from '@/components/shared/live'
import { Inspector, type Selection } from '@/components/inspector/Inspector'
import { EvidenceHeatmap, SourceCoverageChart } from '@/components/charts/evidence'
import { AnalysisTabs, type AnalysisView } from '@/pages/EvidenceStressTest'
import { CoverageStatement, PassageRef, StageHeader, agreementLabel, agreementOf, coverageFacts, sourcesByStance, type Agreement } from '@/components/shared/research'
import { AgreementBar, Card, InsightCard, Kpi, KpiStrip, More, ReviewBar, ReviewChip, ThemeDistribution } from '@/components/visual/blocks'
import { EvidenceNetwork } from '@/components/visual/EvidenceNetwork'
import { CompanyMatrix, ContradictionOverview, SourceContributionChart } from '@/components/visual/compare'
import { CompletenessPanel, LandscapeInsights, Recommendations } from '@/components/visual/quality'
import { analysedIds, byPriority, evidenceGaps, findingsByTheme, priorityFindings, reviewTally } from '@/lib/visual'

const VIEWS: AnalysisView[] = ['overview', 'map', 'compare', 'gaps']

/** Stage 2: the saved analysis as a visual workspace. Overview, evidence map, source comparison and gaps share one run. */
export default function CrossSourceAnalysis() {
  return (
    <AnalysisGate page="Cross-Source Analysis" banner={false}>
      <CrossSourceInner />
    </AnalysisGate>
  )
}

function CrossSourceInner() {
  const { project, verification, isLive } = useWorkspace()
  usePhaseTimer('verification', isLive)
  const [params, setParams] = useSearchParams()
  const raw = params.get('view') as AnalysisView | null
  const view: AnalysisView = raw && VIEWS.includes(raw) ? raw : 'overview'
  const [selection, setSelection] = useState<Selection | null>(null)
  useEffect(() => setSelection(null), [project.id])
  const go = (v: AnalysisView, extra?: Record<string, string>) =>
    setParams(() => {
      const q = new URLSearchParams()
      if (v !== 'overview') q.set('view', v)
      Object.entries(extra ?? {}).forEach(([k, x]) => q.set(k, x))
      return q
    })

  const status = (id: string) => verification(id).status
  const findings = project.findings.filter((f) => status(f.id) !== 'rejected')
  const rejected = project.findings.length - findings.length

  return (
    <div className="min-h-full bg-canvas">
      <StageHeader
        stage={2}
        title="Cross-Source Analysis"
        description="What the analysed documents agree on, where they conflict and where evidence runs out. Every number counts saved records of this analysis; findings stay drafts until an analyst verifies them."
        actions={
          <>
            <Link to="/evidence">
              <Button>Review findings</Button>
            </Link>
            <Link to="/brief">
              <Button variant="primary">
                Intelligence Brief <ArrowRight />
              </Button>
            </Link>
          </>
        }
      >
        <AnalysisTabs current={view} />
      </StageHeader>

      <div className={cn('mx-auto max-w-[1440px] space-y-5 px-4 py-5 transition-[padding] sm:px-6', selection && '2xl:pr-[460px]')} data-view={view}>
        {view === 'overview' && <Overview open={setSelection} go={go} />}
        {view === 'map' && <EvidenceMap open={setSelection} />}
        {view === 'compare' && <CompareSources open={setSelection} />}
        {view === 'gaps' && <EvidenceGaps open={setSelection} initial={params.get('gap')} />}
        {rejected > 0 && (
          <p className="text-xs text-ink-500">
            {rejected} finding{rejected === 1 ? '' : 's'} rejected by an analyst {rejected === 1 ? 'is' : 'are'} left out of these counts.
          </p>
        )}
      </div>

      <Inspector selection={selection} onSelect={setSelection} onClose={() => setSelection(null)} />
    </div>
  )
}

/* ------------------------------------------------------------------ shared context line */

/** The research question once, the run that answered it and what was read. Full coverage text on demand. */
function RunContext() {
  const { project } = useWorkspace()
  const run = project.analysis?.run
  const facts = coverageFacts(project)
  const [open, setOpen] = useState(false)
  const question = project.analysis?.question || project.researchQuestions[0]?.question
  const c = run?.coverage
  return (
    <div className="rounded-lg border border-line bg-white px-4 py-3 shadow-panel" data-run-context>
      <div className="flex flex-wrap items-start gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 font-serif text-[16px] leading-snug text-ink-900" data-research-question>
          {question}
        </p>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex shrink-0 items-center gap-1 text-[11.5px] font-medium text-accent-700 hover:underline" data-coverage-toggle>
          Coverage details <ChevronDown className={cn('size-3.5 transition-transform', open && 'rotate-180')} />
        </button>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
        {run ? (
          <>
            <Chip>{run.isMock ? 'Mock run · no AI model' : run.modelLabel}</Chip>
            <Chip>
              {run.label} · {new Date(run.completedAt ?? run.startedAt).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}
            </Chip>
            {run.startedBy && <Chip>Started by {run.startedBy}</Chip>}
            <Chip tone={facts?.focused ? 'warn' : undefined}>{facts?.focused && c ? `Focused reading · ${c.percentWords}% of words read` : 'Complete reading of selected documents'}</Chip>
            {project.analysis?.historical && <Chip tone="warn">Earlier saved analysis · read-only</Chip>}
          </>
        ) : (
          <Chip>Demonstration project · fictional documents, pre-computed analysis</Chip>
        )}
      </div>
      {open && <div className="mt-3">{project.mode === 'live' ? <CoverageStatement className="shadow-none" /> : <p className="text-[12.5px] text-ink-600">Demonstration project: fictional documents and a pre-computed analysis.</p>}</div>}
    </div>
  )
}

function Chip({ children, tone }: { children: ReactNode; tone?: 'warn' }) {
  return <span className={cn('rounded border px-1.5 py-0.5', tone === 'warn' ? 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]' : 'border-line bg-canvas/60 text-ink-600')}>{children}</span>
}

/* ------------------------------------------------------------------ Overview */

function Overview({ open, go }: { open: (s: Selection) => void; go: (v: AnalysisView, extra?: Record<string, string>) => void }) {
  const { project, verification } = useWorkspace()
  const navigate = useNavigate()
  const status = (id: string) => verification(id).status
  const findings = project.findings.filter((f) => status(f.id) !== 'rejected')
  const analysed = analysedIds(project)
  const gaps = evidenceGaps(project, findings, status)
  const corroborated = findings.filter((f) => agreementOf(f) === 'corroborated')
  const cited = new Set(findings.flatMap((f) => f.evidence.map((e) => e.excerptId.split('-')[0])))
  const tally = reviewTally(project.findings, status)
  const reviewed = project.findings.length - tally.pending
  const themes = findingsByTheme(findings)
  const [theme, setTheme] = useState<FindingCategory | null>(null)
  const [all, setAll] = useState(false)
  const priority = priorityFindings(findings)
  const shown = theme ? byPriority(findings.filter((f) => f.category === theme)) : all ? byPriority(findings) : priority

  return (
    <>
      <RunContext />
      <KpiStrip>
        <Kpi testId="findings" label="Findings" value={findings.length} unit={findings.length === 1 ? 'finding' : 'findings'} sub={`${themes.length} theme${themes.length === 1 ? '' : 's'}`} onClick={() => go('map')} />
        <Kpi
          testId="documents"
          label="Documents analysed"
          value={
            <>
              {analysed.length}
              <span className="text-[14px] font-medium text-ink-400"> of {project.sources.length}</span>
            </>
          }
          unit="documents"
          sub={`${[...cited].filter((id) => analysed.includes(id)).length} cited by findings`}
          onClick={() => go('compare')}
        >
          <DocBar total={project.sources.length} analysed={analysed.length} cited={[...cited].filter((id) => analysed.includes(id)).length} />
        </Kpi>
        <Kpi testId="agreements" label="Agreements" value={corroborated.length} unit={corroborated.length === 1 ? 'finding' : 'findings'} sub="Supported by 2+ documents, no conflicting quotation" onClick={() => go('gaps', { gap: 'corroborated' })} />
        <Kpi testId="contradictions" label="Recorded contradictions" value={project.contradictions.length} sub={`${gaps.contested.length} finding${gaps.contested.length === 1 ? '' : 's'} with a conflicting quotation`} onClick={() => go('compare')} />
        <Kpi
          testId="gaps"
          label="Evidence gaps"
          value={gaps.single.length + gaps.unsupported.length}
          unit="findings"
          tone={gaps.single.length + gaps.unsupported.length ? 'warn' : undefined}
          sub={`${gaps.single.length} single-document · ${gaps.unsupported.length} without verified support`}
          onClick={() => go('gaps')}
        />
        <Kpi
          testId="review"
          label="Analyst review"
          value={
            <>
              {reviewed}
              <span className="text-[14px] font-medium text-ink-400"> of {project.findings.length}</span>
            </>
          }
          unit="reviewed"
          sub={`${tally.verified} verified · ${tally.flagged} flagged · ${tally.rejected} rejected`}
          onClick={() => navigate('/evidence')}
        >
          <ReviewBar findings={project.findings} legend={false} height={6} />
        </Kpi>
      </KpiStrip>

      {project.mode === 'live' && (
        <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
          <Card title="Recommendations" note="From the saved analysis; AI-generated until an analyst verifies the findings they rest on">
            <Recommendations onSelect={open} compact testId="overview" />
          </Card>
          <Card title="Analytical completeness" note="What the analysis was asked for, what the model returned and what survived verification" actions={<button type="button" onClick={() => go('gaps')} className="text-xs font-medium text-accent-700 hover:underline">Details</button>}>
            <CompletenessPanel completeness={project.analysis?.completeness} compact />
          </Card>
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[300px_minmax(0,1fr)]">
        <aside className="min-w-0 space-y-5 lg:sticky lg:top-4 lg:h-fit">
          <Card title="Findings per theme" note="Count of saved findings">
            <ThemeDistribution rows={themes} active={theme} onPick={setTheme} />
          </Card>
          <Card title="Evidence basis" note="Findings by distinct supporting documents">
            <AgreementBar findings={findings} onPick={(a) => a && go('gaps', { gap: a })} />
          </Card>
        </aside>
        <section className="min-w-0" aria-label="Insights">
          <div className="mb-2.5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <h2 className="text-sm font-semibold text-ink-900" data-insight-heading>
              {theme ? `${theme}` : all ? 'All findings' : 'Priority insights'}
            </h2>
            <span className="text-xs text-ink-500">
              {theme
                ? `${shown.length} finding${shown.length === 1 ? '' : 's'} in this theme`
                : all
                  ? `${shown.length} findings, highest impact first`
                  : `${shown.length} of ${findings.length}, highest impact first, then best corroborated (the Intelligence Brief order)`}
            </span>
            <span className="ml-auto flex items-center gap-2">
              {theme && (
                <button type="button" onClick={() => setTheme(null)} className="text-xs font-medium text-accent-700 hover:underline">
                  Clear theme filter
                </button>
              )}
              {!theme && findings.length > priority.length && (
                <button type="button" onClick={() => setAll(!all)} className="text-xs font-medium text-accent-700 hover:underline" data-show-all>
                  {all ? 'Show priority insights only' : `Show all ${findings.length} findings`}
                </button>
              )}
            </span>
          </div>
          {shown.length === 0 ? (
            <p className="rounded-lg border border-line bg-white px-4 py-6 text-sm text-ink-500">The analysis produced no findings.</p>
          ) : (
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {shown.map((f) => (
                <InsightCard key={f.id} finding={f} analysed={analysed.length} onSelect={open} rank={!theme && !all ? priority.indexOf(f) + 1 : undefined} />
              ))}
            </div>
          )}
        </section>
      </div>
    </>
  )
}

/** Uploaded → analysed → cited documents, as one small bar. */
function DocBar({ total, analysed, cited }: { total: number; analysed: number; cited: number }) {
  if (!total) return null
  const w = (n: number) => `${(n / total) * 100}%`
  return (
    <span className="relative block h-1.5 w-full overflow-hidden rounded-full bg-ink-900/[0.06]" title={`${cited} cited · ${analysed} analysed · ${total} in project`}>
      <span className="absolute inset-y-0 left-0 rounded-full bg-[#A6DDD5]" style={{ width: w(analysed) }} />
      <span className="absolute inset-y-0 left-0 rounded-full bg-accent-700" style={{ width: w(cited) }} />
    </span>
  )
}

/* ------------------------------------------------------------------ Evidence Map */

function EvidenceMap({ open }: { open: (s: Selection) => void }) {
  const { project } = useWorkspace()
  const analysed = analysedIds(project)
  const links = project.findings.reduce((a, f) => a + f.evidence.length, 0)
  const useful = analysed.length >= 2 && links > 0
  const [mode, setMode] = useState<'network' | 'matrix'>(useful ? 'network' : 'matrix')
  return (
    <Card
      title="Evidence relationship network"
      note="Documents, findings and themes, joined only by recorded relationships: a verified quotation from a document for a finding, and the finding's theme."
      actions={
        useful && (
          <Segmented
            size="xs"
            value={mode}
            onChange={setMode}
            options={[
              { value: 'network', label: <><Network /> Network</> },
              { value: 'matrix', label: <><Table2 /> Matrix</> },
            ]}
          />
        )
      }
    >
      {!useful && (
        <p className="mb-3 rounded-md border border-dashed border-line-strong bg-canvas/60 px-4 py-3 text-[12.5px] text-ink-600" data-network-fallback>
          {links === 0
            ? 'This analysis saved no verified quotations, so there are no relationships to draw.'
            : `With ${analysed.length} analysed document there is no cross-source relationship to show; the evidence matrix below lists every recorded quotation.`}
        </p>
      )}
      {mode === 'network' && useful ? <EvidenceNetwork findings={project.findings} onSelect={open} /> : links > 0 && <EvidenceHeatmap onSelect={open} />}
    </Card>
  )
}

/* ------------------------------------------------------------------ Compare Sources */

const DIFF_LABEL: Record<string, string> = { revision: 'revised figure', definition: 'different definitions', period: 'different periods', geography: 'different geographies' }

function CompareSources({ open }: { open: (s: Selection) => void }) {
  const { project, verification } = useWorkspace()
  const findings = project.findings.filter((f) => verification(f.id).status !== 'rejected')
  const run = project.analysis?.run
  const live = project.mode === 'live'
  const scopeDiffs = (project.analysis?.validation?.dropped ?? []).filter((d) => d.kind === 'contradiction' && d.reason.startsWith('explained by scope'))
  const unclear = project.contradictions.filter((c) => c.comparability === 'unclear')
  return (
    <>
      <Card title="Source contribution" note="What the findings cite from each document, next to its length and how much of it the AI read. Select a document to inspect it.">
        <SourceContributionChart findings={findings} onOpen={(id) => open({ kind: 'source', id })} />
      </Card>
      <Card title="Contradiction overview" note="Recorded conflicts only, grouped by the documents involved, with their original quotations.">
        <ContradictionOverview findings={findings} onSelect={open} />
      </Card>
      {(project.sourceDifferences?.length ?? 0) > 0 && (
        <Card title="Revisions and definition differences" note="Figures that differ because a later report revised them or because they count different things, periods or places. They are not contradictions; check which definition a statement uses.">
          <ul className="space-y-3" data-source-differences>
            {project.sourceDifferences!.map((c) => (
              <li key={c.id} className="text-[12.5px] leading-snug text-ink-800">
                <div className="font-semibold text-ink-900">
                  {c.title} <span className="text-[11px] font-normal text-ink-500">· {DIFF_LABEL[c.category ?? 'definition']}</span>
                </div>
                <div className="mt-0.5 grid gap-2 sm:grid-cols-2">
                  <button type="button" className="text-left hover:text-accent-700" onClick={() => open({ kind: 'source', id: c.claimA.excerptId.split('-')[0] })}>A ({c.claimA.excerptId.split('-')[0]}): {c.claimA.text}</button>
                  <button type="button" className="text-left hover:text-accent-700" onClick={() => open({ kind: 'source', id: c.claimB.excerptId.split('-')[0] })}>B ({c.claimB.excerptId.split('-')[0]}): {c.claimB.text}</button>
                </div>
                {c.assessment && <div className="mt-0.5 text-[11.5px] text-ink-500">AI assessment: {c.assessment}</div>}
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card title="Company comparison" note={live ? 'Quotation-backed assessments per company and dimension. Select a cell for its evidence.' : 'Analyst-coded positions from the fictional sources. Select a cell for its evidence.'}>
        {live && project.landscapeInsights.length > 0 && (
          <div className="mb-4 border-b border-line-soft pb-3">
            <LandscapeInsights testId="compare" />
          </div>
        )}
        <CompanyMatrix onSelect={open} />
      </Card>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <Card title="Links between documents" note={`${project.connections.length} recorded${live ? ', AI-assessed' : ''}`}>
          {project.connections.length === 0 ? (
            <p className="text-sm text-ink-500">No links between documents were recorded.</p>
          ) : (
            <ul className="space-y-2">
              {project.connections.map((k) => (
                <Expandable
                  key={k.id}
                  testId={`connection-${k.id}`}
                  head={
                    <>
                      <span className="font-mono text-[11px] font-semibold text-ink-800">
                        {k.from.sourceId} ⟷ {k.to.sourceId}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink-900">{k.title}</span>
                      <span className="shrink-0 text-[10.5px] text-ink-500">
                        {k.relation.toLowerCase()} · {k.strength.toLowerCase()}
                      </span>
                    </>
                  }
                >
                  <p className="text-[12.5px] leading-relaxed text-ink-700">{k.description}</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {k.from.excerptId && <PassageRef excerptId={k.from.excerptId} onOpen={() => open({ kind: 'connection', id: k.id })} />}
                    {k.to.excerptId && <PassageRef excerptId={k.to.excerptId} onOpen={() => open({ kind: 'connection', id: k.id })} />}
                  </div>
                </Expandable>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Patterns across documents" note="Direction and horizon are AI readings of the cited passages, not measured data">
          {project.trends.length === 0 ? (
            <p className="text-sm text-ink-500">No pattern was supported by verified quotations.</p>
          ) : (
            <ul className="space-y-2">
              {project.trends.map((t) => (
                <Expandable
                  key={t.id}
                  testId={`trend-${t.id}`}
                  head={
                    <>
                      <span className="rounded bg-navy-900 px-1.5 py-px text-[10px] font-medium text-white">{t.direction}</span>
                      <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink-900">{t.title}</span>
                      <span className="shrink-0 font-mono text-[10.5px] text-ink-500">{t.sourceIds.join(' ')}</span>
                    </>
                  }
                >
                  <p className="text-[12.5px] leading-relaxed text-ink-700">{t.description}</p>
                  {t.horizon && t.horizon !== 'Not stated' && <p className="mt-1 text-[11px] text-ink-500">Horizon: {t.horizon}</p>}
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {t.evidence?.map((x) => (
                      <PassageRef key={x} excerptId={x} onOpen={() => open({ kind: 'trend', id: t.id })} />
                    ))}
                  </div>
                </Expandable>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <More summary={<>Differences in scope <span className="tnum font-normal text-ink-500">{scopeDiffs.length + unclear.length}</span></>} testId="scope">
        {scopeDiffs.length === 0 && unclear.length === 0 ? (
          <p className="px-4 py-3 text-sm text-ink-500">The analysis recorded no apparent conflicts explained by a difference in period, geography, metric or context.</p>
        ) : (
          <ul className="divide-y divide-line-soft">
            {scopeDiffs.map((d) => (
              <li key={d.title} className="px-4 py-3">
                <div className="text-sm font-medium text-ink-900">{d.title}</div>
                <p className="mt-0.5 text-[13px] leading-relaxed text-ink-600">{d.reason.replace(/^explained by scope:\s*/, '')}</p>
                <p className="mt-1 text-[11px] text-ink-400">Excluded from contradictions by the scope check (AI); quotations are kept in the saved response.</p>
              </li>
            ))}
            {unclear.map((c) => (
              <li key={c.id} className="px-4 py-3">
                <div className="text-sm font-medium text-ink-900">
                  {c.title} <span className="text-xs font-normal text-[#8A5D0A]">· comparability not established, listed under contradictions for review</span>
                </div>
                {c.scopeCheck && <p className="mt-0.5 text-[13px] leading-relaxed text-ink-600">{c.scopeCheck}</p>}
              </li>
            ))}
          </ul>
        )}
      </More>
      <More summary={<>Reading coverage per document{run ? ` · ${run.label}` : ''}</>} testId="reading-coverage">
        <div className="p-4">
          <SourceCoverageChart onOpen={(id) => open({ kind: 'source', id })} />
        </div>
      </More>
    </>
  )
}

function Expandable({ head, children, testId }: { head: ReactNode; children: ReactNode; testId?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <li className="rounded-md border border-line" data-expandable={testId}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-2 px-3 py-2 text-left hover:bg-canvas/70">
        {head}
        <ChevronDown className={cn('size-3.5 shrink-0 text-ink-400 transition-transform', open && 'rotate-180')} />
      </button>
      {open && <div className="border-t border-line-soft px-3 py-2.5">{children}</div>}
    </li>
  )
}

/* ------------------------------------------------------------------ Evidence Gaps */

type GapKey = Agreement | 'review' | 'incomplete' | 'uncited' | 'excluded' | 'questions'

function EvidenceGaps({ open, initial }: { open: (s: Selection) => void; initial: string | null }) {
  const { project, verification } = useWorkspace()
  const status = (id: string) => verification(id).status
  const findings = project.findings.filter((f) => status(f.id) !== 'rejected')
  const g = evidenceGaps(project, findings, status)
  const facts = coverageFacts(project)
  const corroborated = findings.filter((f) => agreementOf(f) === 'corroborated')
  const tiles: { key: GapKey; label: string; n: number; unit: string; tone?: 'warn' | 'alert'; note: string }[] = [
    { key: 'single', label: 'One supporting document', n: g.single.length, unit: 'findings', tone: g.single.length ? 'warn' : undefined, note: 'Rest on a single document; corroborate before relying on them.' },
    { key: 'unsupported', label: 'No verified support', n: g.unsupported.length, unit: 'findings', tone: g.unsupported.length ? 'alert' : undefined, note: 'No supporting quotation could be verified in the source text.' },
    { key: 'contested', label: 'Conflicting quotation', n: g.contested.length, unit: 'findings', note: 'A verified quotation from another document contradicts them.' },
    { key: 'review', label: 'Awaiting analyst review', n: g.awaitingReview.length, unit: 'findings', note: 'Drafts until an analyst verifies, flags or rejects them.' },
    { key: 'incomplete', label: 'Incomplete extraction', n: g.incomplete.length, unit: 'documents', tone: g.incomplete.length ? 'warn' : undefined, note: 'Analysed documents with pages or text that could not be extracted.' },
    { key: 'uncited', label: 'Analysed, not cited', n: g.uncited.length, unit: 'documents', note: 'Read by the analysis but quoted by no finding.' },
    { key: 'excluded', label: 'Not in this analysis', n: g.notIncluded.length, unit: 'documents', note: 'In the project but not selected for this run, so not compared.' },
    { key: 'questions', label: 'Open questions', n: project.openQuestions.length, unit: 'questions', note: 'What the documents do not establish, raised by the analysis.' },
  ]
  const valid = (k: string | null): k is GapKey => !!k && (tiles.some((t) => t.key === k) || k === 'corroborated')
  const [pick, setPick] = useState<GapKey>(valid(initial) ? (initial as GapKey) : (tiles.find((t) => t.n > 0)?.key ?? 'single'))
  const list = useMemo(() => {
    const m: Partial<Record<GapKey, typeof findings>> = { single: g.single, unsupported: g.unsupported, contested: g.contested, review: g.awaitingReview, corroborated }
    return m[pick]
  }, [pick, g, corroborated])
  const tile = tiles.find((t) => t.key === pick)

  return (
    <>
      {project.mode === 'live' && (
        <Card title="Analytical completeness" note="Requested versus returned versus verified, per category. Missing categories are reported, never filled in.">
          <CompletenessPanel completeness={project.analysis?.completeness} />
        </Card>
      )}
      <Card title="Evidence basis of findings" note="Every finding, by how many distinct documents support it with a verified quotation. Select a part to list its findings.">
        <AgreementBar findings={findings} active={['corroborated', 'single', 'contested', 'unsupported'].includes(pick) ? (pick as Agreement) : null} onPick={(a) => a && setPick(a)} />
      </Card>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" role="group" aria-label="Evidence gaps">
        {tiles.map((t) => (
          <button
            key={t.key}
            type="button"
            onClick={() => setPick(t.key)}
            aria-pressed={pick === t.key}
            data-gap={t.key}
            className={cn('rounded-lg border bg-white px-3.5 py-3 text-left shadow-panel transition-colors', pick === t.key ? 'border-navy-900 ring-1 ring-navy-900' : 'border-line hover:border-line-strong')}
          >
            <span className="block text-[11px] font-medium text-ink-500">{t.label}</span>
            <span className="mt-1 flex items-baseline gap-1.5">
              <span className={cn('tnum text-[22px] font-semibold leading-none', t.tone === 'alert' ? 'text-[#9C3A5E]' : t.tone === 'warn' ? 'text-[#8A5D0A]' : 'text-ink-900')}>{t.n}</span>
              <span className="text-[11px] text-ink-500">{t.unit}</span>
            </span>
          </button>
        ))}
      </div>
      <Card title={pick === 'corroborated' ? 'Supported by two or more documents' : (tile?.label ?? '')} note={pick === 'corroborated' ? 'Agreements: verified support from several documents and no conflicting quotation.' : tile?.note}>
        <div data-gap-list={pick}>
          {list ? (
            list.length === 0 ? (
              <p className="text-sm text-ink-500">None.</p>
            ) : (
              <ul className="divide-y divide-line-soft">
                {list.map((f) => (
                  <GapFinding key={f.id} id={f.id} open={open} status={status(f.id)} />
                ))}
              </ul>
            )
          ) : pick === 'questions' ? (
            project.openQuestions.length === 0 ? (
              <p className="text-sm text-ink-500">The analysis raised no open questions.</p>
            ) : (
              <ul className="divide-y divide-line-soft">
                {project.openQuestions.map((q) => (
                  <li key={q.id} className="py-2.5">
                    <div className="flex flex-wrap items-baseline gap-x-3">
                      <span className="font-mono text-xs text-ink-400">{q.id}</span>
                      <span className="text-[13px] font-medium text-ink-900">{q.question}</span>
                      <span className="text-xs text-ink-500">{q.priority} priority</span>
                    </div>
                    <p className="mt-1 text-[12.5px] leading-relaxed text-ink-600">{q.why}</p>
                    {q.suggestedSources && <p className="mt-1 text-xs text-ink-500">Suggested sources: {q.suggestedSources}</p>}
                  </li>
                ))}
              </ul>
            )
          ) : (
            <DocList ids={pick === 'incomplete' ? g.incomplete.map((s) => s.id) : pick === 'uncited' ? g.uncited : g.notIncluded} open={open} warnings={pick === 'incomplete'} />
          )}
        </div>
      </Card>
      <ul className="list-disc space-y-1 pl-5 text-[11.5px] leading-relaxed text-ink-500">
        <li>A document that is not cited for a finding has simply not been quoted for it; that is not evidence that it disagrees.</li>
        {g.focused && <li>Focused reading: passages not selected for the AI were not read, so evidence they contain is not reflected here.</li>}
        {facts && facts.notIncluded.length > 0 && <li>Run a new analysis from Source Integration to include documents that were not part of this one.</li>}
      </ul>
    </>
  )
}

function GapFinding({ id, open, status }: { id: string; open: (s: Selection) => void; status: VerificationStatus }) {
  const { project } = useWorkspace()
  const f = project.findings.find((x) => x.id === id)!
  const by = sourcesByStance(f)
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1.5 py-2.5" data-gap-finding={f.id}>
      <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
      <button type="button" onClick={() => open({ kind: 'finding', id: f.id })} className="min-w-0 flex-1 text-left text-[13px] font-medium text-ink-900 hover:underline">
        {f.title}
      </button>
      <span className="text-[11px] text-ink-500">{agreementLabel[agreementOf(f)]}</span>
      <span className="flex flex-wrap gap-1">
        {f.evidence
          .filter((e) => e.stance !== 'context')
          .map((e) => (
            <PassageRef key={e.excerptId} excerptId={e.excerptId} stance={e.stance} onOpen={() => open({ kind: 'evidence', findingId: f.id, excerptId: e.excerptId })} />
          ))}
        {by.supports.length === 0 && by.contradicts.length === 0 && <span className="text-[11px] text-ink-400">no verified quotation</span>}
      </span>
      <ReviewChip status={status} findingId={f.id} />
    </li>
  )
}

function DocList({ ids, open, warnings }: { ids: string[]; open: (s: Selection) => void; warnings?: boolean }) {
  const { project } = useWorkspace()
  if (ids.length === 0) return <p className="text-sm text-ink-500">None.</p>
  return (
    <ul className="divide-y divide-line-soft">
      {ids.map((id) => {
        const s = project.sources.find((x) => x.id === id)
        return (
          <li key={id} className="py-2.5" data-gap-doc={id}>
            <button type="button" onClick={() => open({ kind: 'source', id })} className="flex w-full items-baseline gap-2 text-left">
              <span className="font-mono text-[11px] font-semibold text-ink-700">{id}</span>
              <span className="min-w-0 flex-1 truncate text-[13px] text-ink-900 hover:underline">{s?.title}</span>
              {s?.wordCount != null && <span className="tnum shrink-0 text-[11px] text-ink-500">{s.wordCount.toLocaleString()} words</span>}
            </button>
            {warnings && s?.warnings?.length ? <p className="mt-0.5 pl-8 text-[11.5px] text-[#8A5D0A]">{s.warnings.join(' ')}</p> : null}
          </li>
        )
      })}
    </ul>
  )
}
