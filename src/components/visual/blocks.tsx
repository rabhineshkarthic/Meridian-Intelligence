// Compact visual building blocks for the analysis views: KPI tiles, labelled stacked bars, the theme distribution
// chart and insight cards. Each takes counts from lib/visual (saved records only) and says what it counts.
import { ChevronDown, Search } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { Finding, FindingCategory, VerificationStatus } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import type { Selection } from '@/components/inspector/Inspector'
import { CategoryTag } from '@/components/shared/intel'
import { PassageRef, agreementOf, sourcesByStance, type Agreement } from '@/components/shared/research'
import { FigureFlag, ScopeBadge } from './quality'
import { EvidenceQuality } from './workflow'
import { TrustBadges } from '@/components/shared/trust'
import { AGREEMENT_ORDER, REVIEW_ORDER, agreementShort, agreementTally, reviewLabel, type ThemeCount } from '@/lib/visual'

export const HATCH = 'repeating-linear-gradient(135deg, #E4E7EC 0 3px, #FFFFFF 3px 6px)'
export const reviewColor: Record<VerificationStatus, string> = { verified: '#14917F', flagged: '#B97E12', rejected: '#C2547A', pending: '#D1D5DB' }
export const agreementColor: Record<Agreement, string> = { corroborated: '#14917F', single: '#B97E12', contested: '#4F5BD5', unsupported: HATCH }

/* ------------------------------------------------------------------ KPI tiles */

export function KpiStrip({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn('grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line shadow-panel sm:grid-cols-3 xl:grid-cols-6', className)}>{children}</div>
}

/** One headline count. `unit` names what is counted so a number is never ambiguous. */
export function Kpi({ label, value, unit, sub, children, onClick, tone, testId }: { label: string; value: ReactNode; unit?: string; sub?: ReactNode; children?: ReactNode; onClick?: () => void; tone?: 'warn' | 'alert'; testId?: string }) {
  const body = (
    <>
      <span className="block text-[11px] font-medium text-ink-500">{label}</span>
      <span className="mt-1 flex items-baseline gap-1.5">
        <span className={cn('tnum text-[22px] font-semibold leading-none tracking-[-0.01em]', tone === 'alert' ? 'text-[#9C3A5E]' : tone === 'warn' ? 'text-[#8A5D0A]' : 'text-ink-900')}>{value}</span>
        {unit && <span className="text-[11px] text-ink-500">{unit}</span>}
      </span>
      {children && <span className="mt-2 block">{children}</span>}
      {sub && <span className="mt-1.5 block text-[11px] leading-snug text-ink-500">{sub}</span>}
    </>
  )
  return onClick ? (
    <button type="button" onClick={onClick} data-kpi={testId} className="bg-white px-3.5 py-3 text-left transition-colors hover:bg-[#FAFBFC] focus-visible:relative focus-visible:z-10 focus-visible:ring-2 focus-visible:ring-accent-400">
      {body}
    </button>
  ) : (
    <div data-kpi={testId} className="bg-white px-3.5 py-3">
      {body}
    </div>
  )
}

/* ------------------------------------------------------------------ stacked bar */

export interface Segment {
  key: string
  label: string
  n: number
  color: string
  onClick?: () => void
  active?: boolean
}

/** Parts of one whole (e.g. findings by review status) with a legend that always shows the counts. */
export function StackedBar({ segments, unit, height = 10, legend = true, className, label }: { segments: Segment[]; unit: string; height?: number; legend?: boolean; className?: string; label: string }) {
  const total = segments.reduce((a, s) => a + s.n, 0)
  return (
    <div className={className}>
      <div className="flex w-full gap-[2px] overflow-hidden rounded-[3px]" style={{ height }} role="img" aria-label={`${label}: ${segments.map((s) => `${s.n} ${s.label.toLowerCase()}`).join(', ')}`}>
        {total === 0 ? (
          <span className="h-full w-full bg-ink-900/[0.05]" />
        ) : (
          segments
            .filter((s) => s.n > 0)
            .map((s) => (
              <span
                key={s.key}
                title={`${s.label}: ${s.n} ${unit}`}
                onClick={s.onClick}
                className={cn('h-full', s.onClick && 'cursor-pointer', s.active === false && 'opacity-35')}
                style={{ width: `${(s.n / total) * 100}%`, background: s.color, boxShadow: s.color === HATCH ? 'inset 0 0 0 1px #D3D8E0' : undefined }}
              />
            ))
        )}
      </div>
      {legend && (
        <ul className="mt-2 flex flex-wrap gap-x-3.5 gap-y-1 text-[11px] text-ink-600">
          {segments.map((s) => {
            const inner = (
              <>
                <span className="inline-block h-2.5 w-2.5 shrink-0 rounded-[2px]" style={{ background: s.color, boxShadow: s.color === HATCH ? 'inset 0 0 0 1px #D3D8E0' : undefined }} aria-hidden />
                {s.label}
                <span className="tnum font-semibold text-ink-900">{s.n}</span>
              </>
            )
            return (
              <li key={s.key}>
                {s.onClick ? (
                  <button type="button" onClick={s.onClick} aria-pressed={!!s.active} className={cn('inline-flex items-center gap-1.5 rounded px-1 py-0.5 -mx-1 hover:bg-ink-900/[0.04]', s.active && 'bg-ink-900/[0.06] font-medium text-ink-900')}>
                    {inner}
                  </button>
                ) : (
                  <span className="inline-flex items-center gap-1.5">{inner}</span>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export function ReviewBar({ findings, legend = true, height }: { findings: Finding[]; legend?: boolean; height?: number }) {
  const { verification } = useWorkspace()
  const n = (s: VerificationStatus) => findings.filter((f) => verification(f.id).status === s).length
  return (
    <StackedBar
      label="Analyst review"
      unit="findings"
      legend={legend}
      height={height}
      segments={REVIEW_ORDER.map((s) => ({ key: s, label: reviewLabel[s], n: n(s), color: reviewColor[s] }))}
    />
  )
}

/** Findings by how their verified quotations line up: several documents, one, a conflicting quotation, or none. */
export function AgreementBar({ findings, active, onPick, legend = true }: { findings: Finding[]; active?: Agreement | null; onPick?: (a: Agreement | null) => void; legend?: boolean }) {
  const t = agreementTally(findings)
  return (
    <StackedBar
      label="Evidence basis of findings"
      unit="findings"
      legend={legend}
      segments={AGREEMENT_ORDER.map((a) => ({
        key: a,
        label: agreementShort[a],
        n: t[a].length,
        color: agreementColor[a],
        onClick: onPick ? () => onPick(active === a ? null : a) : undefined,
        active: active ? active === a : undefined,
      }))}
    />
  )
}

/* ------------------------------------------------------------------ theme distribution */

/** Saved findings per research theme. Selecting a bar filters whatever the page pairs it with. */
export function ThemeDistribution({ rows, active, onPick, compact, hint }: { rows: ThemeCount[]; active?: FindingCategory | null; onPick?: (t: FindingCategory | null) => void; compact?: boolean; hint?: string }) {
  const max = Math.max(1, ...rows.map((r) => r.findings.length))
  if (rows.length === 0) return <p className="text-sm text-ink-500">No findings to group by theme.</p>
  return (
    <div data-chart="theme-distribution">
      <div className="mb-2 flex items-baseline justify-between text-[11px] text-ink-500">
        <span>Theme</span>
        <span>Findings</span>
      </div>
      <ul className={cn(compact ? 'space-y-1' : 'space-y-1.5')}>
        {rows.map((r) => {
          const on = active === r.theme
          return (
            <li key={r.theme}>
              <button
                type="button"
                data-theme-bar={r.theme}
                aria-pressed={on}
                disabled={!onPick}
                onClick={() => onPick?.(on ? null : r.theme)}
                title={`${r.theme}: ${r.findings.length} finding${r.findings.length === 1 ? '' : 's'} (${r.findings.map((f) => f.id).join(', ')})`}
                className={cn('group grid w-full grid-cols-[minmax(84px,128px)_minmax(0,1fr)_24px] items-center gap-2.5 rounded-md px-1.5 py-1 text-left transition-colors', onPick && 'hover:bg-canvas', on && 'bg-accent-50 ring-1 ring-accent-200')}
              >
                <span className={cn('truncate text-xs', on ? 'font-semibold text-ink-900' : 'text-ink-700')}>{r.theme}</span>
                <span className="relative block h-3">
                  <span
                    className="absolute inset-y-0 left-0 rounded-r-[4px] transition-colors"
                    style={{ width: `${(r.findings.length / max) * 100}%`, background: active && !on ? '#A6DDD5' : '#14917F' }}
                  />
                </span>
                <span className="tnum text-right text-xs font-semibold text-ink-900">{r.findings.length}</span>
              </button>
            </li>
          )
        })}
      </ul>
      {onPick && <p className="mt-2 text-[11px] text-ink-400">{hint ?? (active ? 'Select the theme again to clear the filter.' : 'Select a theme to filter the findings.')}</p>}
    </div>
  )
}

/* ------------------------------------------------------------------ insight cards */

const reviewWord: Record<VerificationStatus, string> = { pending: 'Not reviewed', verified: 'Analyst-verified', flagged: 'Flagged', rejected: 'Rejected' }
const reviewChip: Record<VerificationStatus, string> = {
  pending: 'border-line bg-white text-ink-600',
  verified: 'border-accent-200 bg-accent-50 text-accent-700',
  flagged: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]',
  rejected: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]',
}

export function ReviewChip({ status, findingId }: { status: VerificationStatus; findingId?: string }) {
  const cls = cn('inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded border px-1.5 py-px text-[10.5px] font-medium', reviewChip[status])
  const dot = <span className="size-1.5 rounded-full" style={{ background: reviewColor[status] }} aria-hidden />
  return findingId ? (
    <Link to={`/evidence?f=${findingId}`} className={cn(cls, 'hover:brightness-95')} data-review-chip={status}>
      {dot}
      {reviewWord[status]}
    </Link>
  ) : (
    <span className={cls} data-review-chip={status}>
      {dot}
      {reviewWord[status]}
    </span>
  )
}

/** Distinct supporting documents as filled squares, out of the documents analysed (one square per document). */
export function SupportPips({ finding, analysed }: { finding: Finding; analysed: number }) {
  const by = sourcesByStance(finding)
  const n = by.supports.length
  const shown = Math.min(Math.max(analysed, n), 12)
  return (
    <span className="inline-flex items-center gap-1.5" title={`${n} of ${analysed} analysed documents with a verified supporting quotation${by.contradicts.length ? `; ${by.contradicts.length} with a contradicting quotation` : ''}`}>
      <span className="inline-flex gap-[2px]" aria-hidden>
        {Array.from({ length: shown }, (_, i) => (
          <span key={i} className="h-2.5 w-[5px] rounded-[1.5px]" style={{ background: i < n ? '#14917F' : '#E4E7EC' }} />
        ))}
      </span>
      <span className="tnum text-[11px] text-ink-600">
        <span className="font-semibold text-ink-900">{n}</span> supporting doc{n === 1 ? '' : 's'}
      </span>
      {by.contradicts.length > 0 && (
        <span className="inline-flex items-center gap-1 text-[11px] text-[#3B46B0]">
          <span className="size-2 rotate-45 rounded-[1px] bg-[#4F5BD5]" aria-hidden />
          {by.contradicts.length} conflicting
        </span>
      )}
    </span>
  )
}

/**
 * One finding at a glance: theme, concise title, one-line explanation, distinct supporting documents, review status and
 * an evidence action. The full statement, AI interpretation and every cited passage open in a drawer on demand.
 */
export function InsightCard({ finding: f, analysed, onSelect, rank, active }: { finding: Finding; analysed: number; onSelect: (s: Selection) => void; rank?: number; active?: boolean }) {
  const { verification } = useWorkspace()
  const [open, setOpen] = useState(false)
  const st = verification(f.id).status
  const ev = (s: 'supports' | 'context' | 'contradicts') => f.evidence.filter((e) => e.stance === s)
  return (
    <article
      data-insight={f.id}
      data-agreement={agreementOf(f)}
      className={cn('flex flex-col rounded-lg border bg-white shadow-panel transition-shadow', active ? 'border-navy-900 ring-1 ring-navy-900' : 'border-line hover:shadow-[0_6px_16px_-10px_rgba(16,24,40,0.25)]', st === 'rejected' && 'opacity-60')}
    >
      <div className="flex flex-1 flex-col px-4 pb-3 pt-3.5">
        <div className="flex items-center gap-2">
          {rank !== undefined && <span className="tnum inline-flex size-5 items-center justify-center rounded bg-navy-900 text-[10.5px] font-semibold text-white">{rank}</span>}
          <CategoryTag category={f.category} />
          <span className="font-mono text-[10.5px] text-ink-400">{f.id}</span>
          <span className="ml-auto text-[10.5px] font-medium uppercase tracking-wide text-ink-400">{f.impact} impact</span>
        </div>
        <h3 className="mt-2 text-[14.5px] font-semibold leading-snug tracking-[-0.005em] text-ink-900">{f.title}</h3>
        <p className={cn('mt-1 text-[12.5px] leading-relaxed text-ink-600', !open && 'line-clamp-1')}>{f.statement}</p>
        <FigureFlag finding={f} />
        <EvidenceQuality finding={f} />
        <TrustBadges finding={f} className="mt-1.5" />
        <div className="mt-auto flex flex-wrap items-center gap-x-3 gap-y-2 pt-3">
          <SupportPips finding={f} analysed={analysed} />
          <ScopeBadge scope={f.evidenceScope} nonUsContext={f.nonUsContext} />
          <span className="ml-auto">
            <ReviewChip status={st} findingId={f.id} />
          </span>
        </div>
      </div>
      <div className="flex border-t border-line-soft text-[11.5px]">
        <button type="button" onClick={() => onSelect({ kind: 'finding', id: f.id })} className="inline-flex flex-1 items-center justify-center gap-1.5 py-2 font-medium text-accent-700 hover:bg-accent-50" data-inspect={f.id}>
          <Search className="size-3.5" /> Inspect evidence
        </button>
        <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} className="inline-flex flex-1 items-center justify-center gap-1 border-l border-line-soft py-2 text-ink-600 hover:bg-canvas" data-details={f.id}>
          {open ? 'Hide details' : 'Full explanation'} <ChevronDown className={cn('size-3.5 transition-transform', open && 'rotate-180')} />
        </button>
      </div>
      {open && (
        <div className="space-y-2 border-t border-line-soft bg-[#FAFBFC] px-4 py-3 text-[12px] leading-relaxed text-ink-700" data-drawer={f.id}>
          {f.rationale && (
            <p>
              <span className="font-medium text-ink-900">AI interpretation: </span>
              {f.rationale}
            </p>
          )}
          {(['supports', 'context', 'contradicts'] as const).map((s) =>
            ev(s).length ? (
              <div key={s} className="flex flex-wrap items-center gap-1.5">
                <span className="w-[92px] shrink-0 text-[11px] text-ink-500">{s === 'supports' ? 'Supported by' : s === 'context' ? 'Context from' : 'Contradicted by'}</span>
                {ev(s).map((e) => (
                  <PassageRef key={e.excerptId} excerptId={e.excerptId} stance={s} onOpen={() => onSelect({ kind: 'evidence', findingId: f.id, excerptId: e.excerptId })} />
                ))}
              </div>
            ) : null,
          )}
          {f.evidence.length === 0 && <p className="text-ink-500">No verified quotation was saved for this finding.</p>}
        </div>
      )}
    </article>
  )
}

/** A titled visual panel; lighter than a Block, used for charts. */
export function Card({ title, note, actions, children, className, id }: { title: ReactNode; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; id?: string }) {
  return (
    <section id={id} className={cn('rounded-lg border border-line bg-white shadow-panel', className)}>
      <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line-soft px-4 py-2.5">
        <h2 className="text-[13px] font-semibold text-ink-900">{title}</h2>
        {note && <p className="min-w-[200px] flex-1 text-[11.5px] text-ink-500">{note}</p>}
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </header>
      <div className="p-4">{children}</div>
    </section>
  )
}

/** Secondary detail kept one click away. */
export function More({ summary, children, defaultOpen, testId }: { summary: ReactNode; children: ReactNode; defaultOpen?: boolean; testId?: string }) {
  return (
    <details className="group rounded-lg border border-line bg-white shadow-panel" open={defaultOpen} data-more={testId}>
      <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-[13px] font-semibold text-ink-900 [&::-webkit-details-marker]:hidden">
        <ChevronDown className="size-4 -rotate-90 text-ink-400 transition-transform group-open:rotate-0" />
        {summary}
      </summary>
      <div className="border-t border-line-soft">{children}</div>
    </details>
  )
}
