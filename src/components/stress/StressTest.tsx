// Evidence Stress Test building blocks shared by Cross-Source Analysis (the test itself) and the Intelligence Brief
// (the scenario preview). Everything here recounts saved citations in the browser; nothing is written anywhere.
import { CircleAlert, CircleDashed, CircleHelp, GitCompareArrows, Layers } from 'lucide-react'
import { useCallback, useMemo } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { coverageFacts } from '@/components/shared/research'
import { analysedDocuments, documentInfluence, parseExcluded, resilienceLabel, stressContradictions, stressFindings, tally, type FindingStress, type Resilience } from '@/lib/stressTest'

/** The current scenario, kept in the URL (?exclude=D7,D9) so a reload or the Brief preview shows the same one. */
export function useScenario() {
  const { project, verification } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const analysed = analysedDocuments(project)
  const raw = params.get('exclude')
  const excluded = useMemo(() => parseExcluded(raw, analysed), [raw, analysed.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps
  const write = useCallback(
    (next: Set<string>) =>
      setParams(
        (p) => {
          const q = new URLSearchParams(p)
          if (next.size) q.set('exclude', analysed.filter((id) => next.has(id)).join(','))
          else q.delete('exclude')
          return q
        },
        { replace: true },
      ),
    [setParams, analysed.join(',')], // eslint-disable-line react-hooks/exhaustive-deps
  )
  const toggle = (id: string) => {
    const next = new Set(excluded)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    write(next)
  }
  // Findings an analyst rejected are shown, but kept apart from the counts.
  const findings = project.findings.filter((f) => verification(f.id).status !== 'rejected')
  const rows = stressFindings(findings, excluded)
  const contradictions = stressContradictions(project, excluded)
  return {
    analysed,
    excluded,
    toggle,
    restore: () => write(new Set()),
    rows,
    before: tally(rows, 'before'),
    after: tally(rows, 'after'),
    contradictions,
    rejected: project.findings.length - findings.length,
    query: excluded.size ? `exclude=${analysed.filter((id) => excluded.has(id)).join(',')}` : '',
  }
}

export const resilienceStyle: Record<Resilience, { icon: typeof Layers; cls: string; dot: string }> = {
  multiple: { icon: Layers, cls: 'border-accent-200 bg-accent-50 text-accent-700', dot: 'bg-accent-600' },
  single: { icon: CircleAlert, cls: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]', dot: 'bg-[#B7791F]' },
  none: { icon: CircleDashed, cls: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]', dot: 'bg-signal-rose' },
  conflict: { icon: GitCompareArrows, cls: 'border-[#D6DAF7] bg-[#EEF0FC] text-[#3B46B0]', dot: 'bg-[#3B46B0]' },
  nodata: { icon: CircleHelp, cls: 'border-line bg-canvas text-ink-600', dot: 'bg-ink-400' },
}

export const RESILIENCE_ORDER: Resilience[] = ['multiple', 'single', 'none', 'conflict', 'nodata']
/** Bar colours for the resilience distribution; the tiles carry the same colour as a key. */
export const resilienceFill: Record<Resilience, string> = { multiple: '#14917F', single: '#B97E12', none: '#C2547A', conflict: '#4F5BD5', nodata: '#D1D5DB' }

export function ResilienceBadge({ r, className }: { r: Resilience; className?: string }) {
  const s = resilienceStyle[r]
  const Icon = s.icon
  return (
    <span data-resilience={r} className={cn('inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-medium', s.cls, className)}>
      <Icon className="size-3" aria-hidden />
      {resilienceLabel[r]}
    </span>
  )
}

/** Scenario before → after counts per category, one tile each. */
export function ResilienceTally({ before, after, active }: { before: Record<Resilience, number>; after: Record<Resilience, number>; active: boolean }) {
  return (
    <dl className={cn('grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line', before.nodata > 0 ? 'sm:grid-cols-3 xl:grid-cols-5' : 'xl:grid-cols-4')}>
      {RESILIENCE_ORDER.filter((r) => r !== 'nodata' || before.nodata > 0).map((r) => {
        const s = resilienceStyle[r]
        const Icon = s.icon
        const changed = active && before[r] !== after[r]
        return (
          <div key={r} className="bg-white px-3.5 py-3" data-tally={r} style={{ boxShadow: `inset 0 3px 0 ${resilienceFill[r]}` }}>
            <dt className="flex items-start gap-1.5 text-[11.5px] leading-snug text-ink-600">
              <Icon className={cn('mt-px size-3.5 shrink-0', s.cls.split(' ').find((c) => c.startsWith('text-')))} aria-hidden />
              {resilienceLabel[r]}
            </dt>
            <dd className="mt-1.5 flex items-baseline gap-1.5">
              {active && (
                <>
                  <span className="tnum text-sm text-ink-400 line-through decoration-ink-300" aria-label={`originally ${before[r]}`}>
                    {before[r]}
                  </span>
                  <span className="text-ink-300" aria-hidden>→</span>
                </>
              )}
              <span className={cn('tnum text-[22px] font-semibold leading-none', changed ? 'text-ink-900' : 'text-ink-800')} data-tally-after>
                {active ? after[r] : before[r]}
              </span>
              <span className="text-[11px] text-ink-500">finding{(active ? after[r] : before[r]) === 1 ? '' : 's'}</span>
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/**
 * Intelligence Brief: optional Evidence Resilience view. Shown on screen only (never printed), above the unchanged brief,
 * and labelled as a scenario whenever documents are set aside.
 */
export function BriefResilience({ onClose }: { onClose: () => void }) {
  const { project } = useWorkspace()
  const sc = useScenario()
  const active = sc.excluded.size > 0
  const runLabel = project.analysis?.run?.label ?? 'this analysis'
  const facts = coverageFacts(project)
  const influence = documentInfluence(project, sc.rows.map((r) => r.finding))
  const most = Math.max(0, ...influence.map((d) => d.supports.length))
  const key = influence.filter((d) => d.soleSupport.length > 0 || (d.supports.length > 0 && d.supports.length === most))
  const group = (r: Resilience) => sc.rows.filter((x) => x.after === r)
  const list = (rows: FindingStress[], extra?: (x: FindingStress) => string) =>
    rows.length ? (
      <ul className="mt-1 space-y-0.5">
        {rows.map((x) => (
          <li key={x.finding.id} className="text-[12.5px] leading-snug text-ink-700">
            <span className="font-mono text-[11px] text-ink-400">{x.finding.id}</span> {x.finding.title}
            {extra && <span className="text-ink-500"> · {extra(x)}</span>}
          </li>
        ))}
      </ul>
    ) : (
      <p className="mt-1 text-[12.5px] text-ink-400">None</p>
    )
  const docs = (x: FindingStress) => `${x.supportsAfter.join(', ') || 'no document'}${active && x.lost.length ? ` (was ${x.supportsBefore.join(', ')})` : ''}`

  return (
    <section className={cn('no-print mb-6 overflow-hidden rounded-lg border bg-white shadow-panel', active ? 'border-navy-900' : 'border-line')} data-brief-resilience={active ? 'scenario' : 'original'}>
      <div className={cn('flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3', active ? 'bg-navy-900 text-white' : 'border-b border-line-soft')}>
        <div className="min-w-0 flex-1">
          <div className={cn('text-[10.5px] font-semibold uppercase tracking-[0.14em]', active ? 'text-accent-400' : 'text-accent-700')}>
            {active ? 'Scenario preview · not the original AI analysis' : `Evidence resilience · ${runLabel}`}
          </div>
          <h2 className={cn('mt-0.5 text-[15px] font-semibold', active ? 'text-white' : 'text-ink-900')}>
            {active ? `${sc.analysed.filter((id) => sc.excluded.has(id)).join(', ')} set aside` : 'How the findings depend on the analysed documents'}
          </h2>
        </div>
        <Link to={`/analysis/stress-test${sc.query ? `?${sc.query}` : ''}`} className={cn('text-xs font-medium hover:underline', active ? 'text-accent-400' : 'text-accent-700')}>
          Open the Evidence Stress Test
        </Link>
        <button onClick={onClose} className={cn('text-xs hover:underline', active ? 'text-navy-300' : 'text-ink-500')}>
          Hide
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-1.5 border-b border-line-soft px-5 py-2.5 text-xs text-ink-600">
        <span className="mr-1">Documents in {runLabel}:</span>
        {sc.analysed.map((id) => {
          const off = sc.excluded.has(id)
          return (
            <button key={id} onClick={() => sc.toggle(id)} aria-pressed={!off} className={cn('rounded border px-1.5 py-px font-mono text-[11px] font-semibold', off ? 'border-dashed border-ink-300 text-ink-400 line-through' : 'border-accent-200 bg-accent-50 text-accent-700 hover:border-accent-400')}>
              {id}
            </button>
          )
        })}
        {active && (
          <button onClick={sc.restore} className="ml-1 text-xs font-medium text-accent-700 hover:underline">
            Restore all
          </button>
        )}
      </div>
      <div className="grid gap-x-8 gap-y-4 px-5 py-4 md:grid-cols-2">
        <div>
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-900"><ResilienceDot r="multiple" /> Supported by several documents · {group('multiple').length}</h3>
          {list(group('multiple'), docs)}
        </div>
        <div>
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-900"><ResilienceDot r="single" /> Dependent on one document · {group('single').length}</h3>
          {list(group('single'), docs)}
        </div>
        <div>
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-900"><ResilienceDot r="none" /> No recorded support {active ? 'in this scenario' : ''} · {group('none').length}</h3>
          {list(group('none'), (x) => (active ? `was ${x.supportsBefore.join(', ')}` : 'no verified supporting quotation'))}
          {group('none').length > 0 && <p className="mt-1 text-[11.5px] text-ink-500">Lacking recorded support is not evidence that a finding is false.</p>}
        </div>
        <div>
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink-900"><ResilienceDot r="conflict" /> Recorded conflicts · {sc.contradictions.length}</h3>
          {sc.contradictions.length ? (
            <ul className="mt-1 space-y-0.5">
              {sc.contradictions.map((c) => (
                <li key={c.contradiction.id} className="text-[12.5px] leading-snug text-ink-700">
                  <span className="font-mono text-[11px] text-ink-400">{c.contradiction.id}</span> {c.contradiction.title} ·{' '}
                  <span className={c.excludedSides.length ? 'text-[#3B46B0]' : 'text-ink-500'}>
                    {c.excludedSides.length ? `not represented (${c.excludedSides.join(', ')} set aside; not resolved)` : 'still represented'}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-[12.5px] text-ink-400">None recorded in {runLabel}.</p>
          )}
          {group('conflict').length > 0 && <p className="mt-1 text-[11.5px] text-ink-500">Findings with contradicting evidence still included: {group('conflict').map((x) => x.finding.id).join(', ')}.</p>}
        </div>
        <div className="md:col-span-2">
          <h3 className="text-xs font-semibold text-ink-900">Documents with high influence on the recorded evidence</h3>
          {key.length ? (
            <ul className="mt-1 space-y-0.5">
              {key.map((d) => (
                <li key={d.id} className="text-[12.5px] leading-snug text-ink-700">
                  <span className="font-mono text-[11px] font-semibold text-ink-900">{d.id}</span> {d.title} · supports {d.supports.length} of {sc.rows.length} findings
                  {d.soleSupport.length > 0 && <span className="text-[#8A5D0A]"> · only support for {d.soleSupport.join(', ')}</span>}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-1 text-[12.5px] text-ink-400">No document supports a finding.</p>
          )}
        </div>
      </div>
      <p className="border-t border-line-soft bg-canvas px-5 py-2.5 text-[11.5px] leading-relaxed text-ink-500">
        Counted from the citations saved with {runLabel}, as distinct documents (provenance is not recorded, so they are not necessarily independent).
        {facts?.focused && ' Focused reading: passages not sent to the AI were never read, so more evidence may exist than is recorded.'}
        {sc.rejected > 0 && ` ${sc.rejected} analyst-rejected finding${sc.rejected === 1 ? ' is' : 's are'} not counted.`} This view is on screen only: the brief below and its PDF export are the original analysis.
      </p>
    </section>
  )
}

function ResilienceDot({ r }: { r: Resilience }) {
  const Icon = resilienceStyle[r].icon
  return <Icon className={cn('size-3.5', resilienceStyle[r].cls.split(' ').find((c) => c.startsWith('text-')))} aria-hidden />
}
