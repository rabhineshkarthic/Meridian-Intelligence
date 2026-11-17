// Evidence-quality pieces shown beside the analysis: geographic scope of a finding's evidence, figures not found in its
// own citations, AI recommendations (with the findings they rest on) and analytical completeness. All read-only views of
// the saved run: nothing here changes or completes the AI output.
import { AlertTriangle, CheckCircle2, CircleDashed, Globe2, MapPin, MinusCircle, Sparkles } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Completeness, EvidenceScope, Finding, VerificationStatus } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { WorkflowPanel } from './workflow'
import type { Selection } from '@/components/inspector/Inspector'

const scopeStyle: Record<string, string> = {
  US: 'border-[#C9D3F5] bg-[#EEF1FC] text-[#3B46B0]',
  'Non-US': 'border-line bg-canvas text-ink-600',
  Mixed: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]',
}

/** Where a finding's verified support comes from: US-specific documents, other (global/company-wide) documents, or both. */
export function ScopeBadge({ scope, nonUsContext }: { scope?: EvidenceScope; nonUsContext?: string[] }) {
  if (!scope?.scope) return null
  const short = scope.scope === 'US' ? 'US evidence' : scope.scope === 'Mixed' ? 'US + global evidence' : 'Global / company-wide evidence'
  return (
    <span
      className={cn('inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded border px-1.5 py-px text-[10.5px] font-medium', scopeStyle[scope.scope])}
      title={`${scope.label}${nonUsContext?.length ? `. Context also cited from ${nonUsContext.join(', ')}, which ${nonUsContext.length === 1 ? 'is' : 'are'} not US-specific.` : ''}`}
      data-scope={scope.scope}
    >
      {scope.scope === 'US' ? <MapPin className="size-3" aria-hidden /> : <Globe2 className="size-3" aria-hidden />}
      {short}
      {nonUsContext?.length ? <span className="font-normal opacity-75">· non-US context</span> : null}
    </span>
  )
}

/** Figures in a finding that none of its own cited passages contain. The figure may be right; its evidence does not show it. */
export function FigureFlag({ finding }: { finding: Finding }) {
  if (!finding.unsupportedFigures?.length) return null
  return (
    <p className="mt-1.5 flex items-start gap-1.5 text-[11px] leading-snug text-[#8A5D0A]" data-figure-flag={finding.id}>
      <AlertTriangle className="mt-px size-3 shrink-0" aria-hidden />
      <span>
        {finding.unsupportedFigures.join(', ')} {finding.unsupportedFigures.length === 1 ? 'is' : 'are'} not in this finding&rsquo;s cited passages. Check the
        source before relying on {finding.unsupportedFigures.length === 1 ? 'it' : 'them'}.
      </span>
    </p>
  )
}

/** AI-generated recommendations. Staged analyses link each one to the verified findings it rests on. */
export function Recommendations({ onSelect, compact, testId }: { onSelect?: (s: Selection) => void; compact?: boolean; testId?: string }) {
  const { project, verification } = useWorkspace()
  const details = project.recommendationDetails ?? []
  const plain = details.length ? [] : project.recommendations
  if (!details.length && !plain.length) return <p className="text-sm text-ink-500">The analysis returned no recommendations.</p>
  const status = (id: string): VerificationStatus => verification(id).status
  return (
    <div data-recommendations={testId}>
      <p className="mb-2 text-[11px] font-medium text-[#3B46B0]">
        <Sparkles className="mr-1 inline size-3.5 align-[-2px]" aria-hidden />
        AI-generated recommendations, not analyst-verified
        {!details.length && <span className="block font-normal text-ink-500">This analysis did not link them to specific findings.</span>}
      </p>
      <ol className={cn('space-y-2', compact && 'space-y-1.5')}>
        {details.map((r, i) => {
          const verified = r.findingIds.every((id) => status(id) === 'verified')
          return (
            <li key={r.id} className="rounded-md border border-line px-3 py-2.5" data-recommendation={r.id}>
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <span className="tnum text-[11px] font-semibold text-ink-400">{i + 1}.</span>
                <span className="min-w-0 flex-1 text-[13px] font-semibold leading-snug text-ink-900">{r.title}</span>
                <span className="text-[10.5px] text-ink-500">
                  {r.priority} priority · {r.horizon}
                </span>
              </div>
              {r.owner && <div className="mt-0.5 text-[11px] text-ink-500">For: <span className="font-medium text-ink-700">{r.owner}</span></div>}
              {!compact && <p className="mt-1 text-[12px] leading-relaxed text-ink-600"><span className="font-medium text-ink-700">Rationale: </span>{r.text}</p>}
              {!compact && (r.implementation || r.risks || r.validate) && (
                <dl className="mt-1.5 grid gap-1 text-[11.5px] leading-snug text-ink-600 sm:grid-cols-3" data-recommendation-detail={r.id}>
                  {r.implementation && <div><dt className="font-semibold text-ink-700">Implementation</dt><dd>{r.implementation}</dd></div>}
                  {r.risks && <div><dt className="font-semibold text-ink-700">Risks and uncertainties</dt><dd>{r.risks}</dd></div>}
                  {r.validate && <div><dt className="font-semibold text-ink-700">Validate before acting</dt><dd>{r.validate}</dd></div>}
                </dl>
              )}
              {(r.checks?.length ?? 0) > 0 && !compact && (
                <p className="mt-1 text-[10.5px] text-[#8A5D0A]" data-recommendation-checks={r.id}>{r.checks!.map((c) => c.text).join(' ')}</p>
              )}
              <div className="mt-1.5 flex flex-wrap items-center gap-1 text-[10.5px] text-ink-500">
                Rests on
                {r.findingIds.map((id) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => onSelect?.({ kind: 'finding', id })}
                    className={cn('rounded px-1 font-mono font-semibold', status(id) === 'verified' ? 'bg-accent-50 text-accent-700' : 'bg-[#FBF3E3] text-[#8A5D0A]')}
                    title={`${id}: ${status(id) === 'verified' ? 'analyst-verified' : 'not yet verified by an analyst'}`}
                  >
                    {id}
                  </button>
                ))}
                {(r.cellIds?.length ?? 0) > 0 && <span className="ml-1">· competitor evidence {r.cellIds!.join(', ')}</span>}
                {!verified && <span className="text-[#8A5D0A]">· rests on findings not yet approved by an analyst</span>}
              </div>
            </li>
          )
        })}
        {plain.map((r, i) => (
          <li key={i} className="rounded-md border border-line px-3 py-2 text-[12.5px] leading-snug text-ink-800" data-recommendation={`plain-${i + 1}`}>
            <span className="tnum mr-1.5 text-[11px] font-semibold text-ink-400">{i + 1}.</span>
            {r}
          </li>
        ))}
      </ol>
    </div>
  )
}

export function LandscapeInsights({ testId }: { testId?: string }) {
  const { project } = useWorkspace()
  if (!project.landscapeInsights.length) return null
  return (
    <div data-landscape-insights={testId}>
      <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium text-[#3B46B0]">
        <Sparkles className="size-3.5" aria-hidden /> AI interpretation of the competitive landscape{project.competitors.length ? '' : ' (no company records were returned)'}
      </p>
      <ul className="space-y-1">
        {project.landscapeInsights.map((t) => (
          <li key={t} className="flex gap-2 text-[12.5px] leading-snug text-ink-800">
            <span className="mt-1.5 size-1 shrink-0 rounded-full bg-ink-400" aria-hidden />
            {t}
          </li>
        ))}
      </ul>
    </div>
  )
}

const statusMeta: Record<string, { label: string; cls: string; icon: typeof CheckCircle2 }> = {
  ok: { label: 'Returned', cls: 'text-accent-700', icon: CheckCircle2 },
  none: { label: 'None (optional)', cls: 'text-ink-500', icon: MinusCircle },
  missing: { label: 'Missing', cls: 'text-[#9C3A5E]', icon: AlertTriangle },
  below: { label: 'Below requested', cls: 'text-[#8A5D0A]', icon: AlertTriangle },
  above: { label: 'Above requested', cls: 'text-[#8A5D0A]', icon: AlertTriangle },
  dropped: { label: 'Failed verification', cls: 'text-[#9C3A5E]', icon: AlertTriangle },
  unknown: { label: 'Unknown', cls: 'text-ink-400', icon: CircleDashed },
}

/** Which analytical categories the analysis was asked for, what the model returned and what survived verification. */
export function CompletenessPanel({ completeness, compact }: { completeness?: Completeness | null; compact?: boolean }) {
  if (!completeness) return <p className="text-sm text-ink-500">Completeness is recorded for live analyses only.</p>
  if (completeness.workflow) return <WorkflowPanel compact={compact} />
  const rows = compact ? completeness.categories.filter((c) => ['missing', 'below', 'above', 'dropped', 'unknown'].includes(c.status)) : completeness.categories
  const optionalNone = completeness.categories.filter((c) => c.status === 'none').map((c) => c.label.toLowerCase())
  return (
    <div data-completeness>
      <p className={cn('text-[12.5px] leading-snug', completeness.missing.length ? 'text-[#8A5D0A]' : 'text-accent-700')} data-completeness-summary>
        {completeness.summary}
      </p>
      {completeness.stages.length > 0 && (
        <ol className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Analysis stages">
          {completeness.stages.map((s, i) => (
            <li key={s.key} className={cn('rounded border px-2 py-1 text-[11px]', s.status === 'completed' ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]')} title={s.error ?? undefined} data-stage={s.key} data-stage-status={s.status}>
              Stage {i + 1} · {s.label}: <strong className="font-semibold">{s.status}</strong>
            </li>
          ))}
        </ol>
      )}
      {compact && optionalNone.length > 0 && (
        <p className="mt-2 text-[11.5px] text-ink-500" data-completeness-optional>
          Optional, evidence-dependent and not returned: {optionalNone.join(', ')}.
        </p>
      )}
      {rows.length > 0 && (
        <div className="scroll-thin mt-3 overflow-x-auto">
          <table className="w-full min-w-[520px] text-xs">
            <thead>
              <tr className="border-b border-line text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
                <th className="py-1.5 pr-3">Category</th>
                <th className="py-1.5 pr-3">Requested</th>
                <th className="py-1.5 pr-3 text-right">Returned</th>
                <th className="py-1.5 pr-3 text-right">Verified</th>
                <th className="py-1.5">Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => {
                const m = statusMeta[c.status] ?? statusMeta.unknown
                return (
                  <tr key={c.key} className="border-b border-line-soft align-top last:border-0" data-completeness-row={c.key} data-status={c.status}>
                    <td className="py-1.5 pr-3 font-medium text-ink-800">{c.label}</td>
                    <td className="py-1.5 pr-3 text-ink-600">{c.requested.required ? `${c.requested.min}–${c.requested.max ?? 'any'}` : 'Where evidence allows'}</td>
                    <td className="tnum py-1.5 pr-3 text-right text-ink-700">{c.returned ?? '—'}</td>
                    <td className="tnum py-1.5 pr-3 text-right font-semibold text-ink-900">{c.kept}</td>
                    <td className="py-1.5">
                      <span className={cn('inline-flex items-center gap-1 font-medium', m.cls)}>
                        <m.icon className="size-3.5" aria-hidden />
                        {m.label}
                      </span>
                      {c.note && <span className="block text-[11px] leading-snug text-ink-500">{c.note}</span>}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

export function QualityNote({ children }: { children: ReactNode }) {
  return <p className="text-[11px] leading-relaxed text-ink-500">{children}</p>
}
