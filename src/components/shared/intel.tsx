import {
  AlertTriangle,
  BarChart3,
  Building2,
  CheckCircle2,
  CircleDashed,
  FileBarChart,
  FileText,
  Flag,
  Gavel,
  Lightbulb,
  Loader2,
  Mic,
  Newspaper,
  Presentation,
  Radio,
  XCircle,
  type LucideIcon,
} from 'lucide-react'
import type { ReactNode } from 'react'
import type { EvidenceStatus, FindingCategory, Level, Reliability, SourceStatus, SourceType, Stance, VerificationStatus } from '@/data/types'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Tip } from '@/components/ui/primitives'

/* ---------------------------------------------------------- Page header */

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  children,
}: {
  eyebrow?: ReactNode
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="border-b border-line bg-white">
      <div className="mx-auto max-w-[1440px] px-6 pt-5">
        <div className="flex items-start gap-6 pb-4">
          <div className="min-w-0 flex-1">
            {eyebrow && <div className="eyebrow mb-1.5 flex items-center gap-2">{eyebrow}</div>}
            <h1 className="text-[19px] font-semibold tracking-[-0.01em] text-ink-900">{title}</h1>
            {description && <p className="mt-1 max-w-3xl text-sm text-ink-500">{description}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2 pt-1">{actions}</div>}
        </div>
        {children}
      </div>
    </div>
  )
}

/* ---------------------------------------------------------- Confidence */

export function ConfidenceMeter({ score, level, compact }: { score?: number; level: Level; compact?: boolean }) {
  const color = level === 'High' ? 'bg-accent-500' : level === 'Medium' ? 'bg-signal-indigo' : 'bg-signal-amber'
  if (score === undefined) {
    // Live analysis: qualitative evidence basis counted from verified citations, never a model-generated number.
    const n = level === 'High' ? 3 : level === 'Medium' ? 2 : 1
    return (
      <Tip content={`Evidence basis: ${level}. High = verified support from 2+ independent sources and no contradicting citation; Medium = verified support from 1 source, or contested; Low = no verified supporting quotation.`}>
        <div className="inline-flex items-center gap-1.5">
          <div className={cn('flex gap-[2px]', compact ? 'w-8' : 'w-10')}>
            {[1, 2, 3].map((i) => (
              <span key={i} className={cn('h-1.5 flex-1 rounded-[1px]', i <= n ? color : 'bg-ink-900/[0.08]')} />
            ))}
          </div>
          <span className="text-xs font-medium text-ink-700">{level}</span>
        </div>
      </Tip>
    )
  }
  return (
    <Tip content={`Model confidence ${score}/100 · ${level}. Based on source agreement, reliability and recency.`}>
      <div className="inline-flex items-center gap-1.5">
        <div className={cn('flex gap-[2px]', compact ? 'w-10' : 'w-14')}>
          {[0, 1, 2, 3, 4].map((i) => (
            <span key={i} className={cn('h-1.5 flex-1 rounded-[1px]', score > i * 20 ? color : 'bg-ink-900/[0.08]')} />
          ))}
        </div>
        <span className="tnum text-xs font-medium text-ink-700">{score}</span>
      </div>
    </Tip>
  )
}

export function LevelText({ level, label, tone = 'risk' }: { level: Level; label?: string; tone?: 'risk' | 'neutral' }) {
  const c =
    tone === 'neutral'
      ? level === 'High' ? 'text-navy-800' : level === 'Medium' ? 'text-ink-600' : 'text-ink-500'
      : level === 'High' ? 'text-signal-rose' : level === 'Medium' ? 'text-signal-amber' : 'text-ink-500'
  return (
    <span className={cn('inline-flex items-center gap-1 text-xs font-medium', c)}>
      <span className="flex items-end gap-[1.5px]">
        {[1, 2, 3].map((i) => (
          <span
            key={i}
            className={cn('w-[3px] rounded-[1px]', i <= (level === 'High' ? 3 : level === 'Medium' ? 2 : 1) ? 'bg-current' : 'bg-ink-900/10')}
            style={{ height: 3 + i * 2.5 }}
          />
        ))}
      </span>
      {label ?? level}
    </span>
  )
}

/* ---------------------------------------------------------- Verification */

const verificationMeta: Record<VerificationStatus, { label: string; icon: LucideIcon; tone: 'accent' | 'neutral' | 'amber' | 'rose' }> = {
  verified: { label: 'Verified', icon: CheckCircle2, tone: 'accent' },
  pending: { label: 'Needs review', icon: CircleDashed, tone: 'neutral' },
  flagged: { label: 'Flagged', icon: Flag, tone: 'amber' },
  rejected: { label: 'Rejected', icon: XCircle, tone: 'rose' },
}

export function VerificationPill({ status }: { status: VerificationStatus }) {
  const m = verificationMeta[status]
  const Icon = m.icon
  return (
    <Badge tone={m.tone}>
      <Icon />
      {m.label}
    </Badge>
  )
}

/* ---------------------------------------------------------- Category */

export const categoryDot: Record<FindingCategory, string> = {
  Market: 'bg-navy-600',
  Pricing: 'bg-accent-500',
  Technology: 'bg-signal-indigo',
  Regulation: 'bg-signal-amber',
  'Supply chain': 'bg-signal-rose',
  Consumer: 'bg-[#2E8BC0]',
  'Business model': 'bg-ink-500',
  Risk: 'bg-signal-amber',
  Product: 'bg-[#7A5AA6]',
  Strategy: 'bg-navy-800',
}

export function CategoryTag({ category }: { category: FindingCategory }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-600">
      <span className={cn('size-1.5 rounded-full', categoryDot[category])} />
      {category}
    </span>
  )
}

/* ---------------------------------------------------------- Sources */

export const sourceTypeIcon: Record<SourceType, LucideIcon> = {
  Document: FileText,
  'Analyst report': FileBarChart,
  News: Newspaper,
  'Earnings call': Mic,
  Regulatory: Gavel,
  'Patent digest': Lightbulb,
  'Press release': Radio,
  Interview: Mic,
  Dataset: BarChart3,
  'Investor deck': Presentation,
}

export function SourceIcon({ type, className }: { type: SourceType; className?: string }) {
  const Icon = sourceTypeIcon[type] ?? FileText
  return (
    <span className={cn('inline-flex size-7 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-ink-500', className)}>
      <Icon className="size-3.5" />
    </span>
  )
}

export function ReliabilityDots({ level }: { level: Reliability }) {
  const n = level === 'High' ? 3 : level === 'Medium' ? 2 : level === 'Low' ? 1 : 0
  return (
    <Tip content={level === 'Unrated' ? 'Source reliability not yet rated by an analyst' : `Source reliability: ${level}`}>
      <span className="inline-flex items-center gap-[3px]">
        {[1, 2, 3].map((i) => (
          <span key={i} className={cn('size-[6px] rounded-full', i <= n ? 'bg-navy-700' : 'bg-ink-900/10')} />
        ))}
      </span>
    </Tip>
  )
}

export function SourceStatusLabel({ status }: { status: SourceStatus }) {
  if (status === 'Processed')
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-ink-600">
        <span className="size-1.5 rounded-full bg-accent-500" /> Processed
      </span>
    )
  if (status === 'Partial')
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-[#8A5D0A]">
        <span className="size-1.5 rounded-full bg-signal-amber" /> Partly readable
      </span>
    )
  if (status === 'Unreadable')
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-signal-rose">
        <AlertTriangle className="size-3" /> Unreadable
      </span>
    )
  if (status === 'Processing')
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-signal-indigo">
        <Loader2 className="size-3 animate-spin" /> Extracting
      </span>
    )
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-500">
      <span className="size-1.5 rounded-full bg-ink-300" /> Queued
    </span>
  )
}

/* ---------------------------------------------------------- Citations */

export function Citation({ excerptId, stance, onClick }: { excerptId: string; stance?: Stance; onClick?: () => void }) {
  const { project } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)
  const ex = excerptById.get(excerptId)
  const src = ex ? sourceById.get(ex.sourceId) : undefined
  const label = excerptId.replace('-', '.')
  const tone =
    stance === 'contradicts'
      ? 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E] hover:border-signal-rose/60'
      : stance === 'context'
        ? 'border-line-strong bg-white text-ink-600 hover:border-ink-400'
        : 'border-accent-200 bg-accent-50 text-accent-700 hover:border-accent-400'
  return (
    <Tip
      content={
        ex && src ? (
          <div className="space-y-1">
            <div className="text-2xs uppercase tracking-wide text-navy-300">
              {src.publisher} · {ex.location}
            </div>
            <div className="leading-snug">“{ex.text}”</div>
          </div>
        ) : (
          excerptId
        )
      }
    >
      <button
        onClick={onClick}
        className={cn('inline-flex h-[18px] items-center rounded border px-1 font-mono text-[10px] font-medium transition-colors', tone)}
      >
        {label}
      </button>
    </Tip>
  )
}

/* ---------------------------------------------------------- Sparkline */

export function Sparkline({ data, width = 72, height = 22, className }: { data: number[]; width?: number; height?: number; className?: string }) {
  const max = Math.max(...data)
  const min = Math.min(...data)
  const pts = data.map((v, i) => {
    const x = (i / (data.length - 1)) * (width - 4) + 2
    const y = height - 3 - ((v - min) / (max - min || 1)) * (height - 6)
    return [x, y] as const
  })
  const d = pts.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`).join(' ')
  const last = pts[pts.length - 1]
  return (
    <svg width={width} height={height} className={cn('text-accent-500', className)} aria-hidden>
      <path d={`${d} L${last[0]},${height} L2,${height} Z`} fill="currentColor" opacity={0.08} />
      <path d={d} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={last[0]} cy={last[1]} r={2.25} fill="currentColor" />
    </svg>
  )
}

/* ---------------------------------------------------------- Misc */

export function SyntheticTag({ className }: { className?: string }) {
  return (
    <Tip content="All companies, sources, figures and AI outputs in this demonstration project are synthetic and are not real-world evidence.">
      <span className={cn('inline-flex items-center gap-1 rounded border border-dashed border-signal-amber/50 bg-[#FBF3E3]/70 px-1.5 h-[18px] text-2xs font-semibold uppercase tracking-wide text-[#8A5D0A]', className)}>
        <AlertTriangle className="size-3" /> Synthetic data
      </span>
    </Tip>
  )
}

/** Header tag that says where the visible intelligence came from: synthetic demo, mock run, saved AI analysis, or none yet. */
export function ProvenanceTag({ className }: { className?: string }) {
  const { project } = useWorkspace()
  if (project.mode !== 'live') return <SyntheticTag className={className} />
  const run = project.analysis?.run
  const base = 'inline-flex items-center gap-1 rounded border px-1.5 h-[18px] text-2xs font-semibold uppercase tracking-wide'
  if (!run)
    return <span className={cn(base, 'border-line-strong bg-canvas text-ink-500', className)}>No analysis yet</span>
  if (run.isMock)
    return (
      <Tip content="Produced by the offline mock provider for testing. No AI model was called; relevance and relationships were not assessed.">
        <span className={cn(base, 'border-dashed border-signal-amber/50 bg-[#FBF3E3]/70 text-[#8A5D0A]', className)}>
          <AlertTriangle className="size-3" /> Mock analysis
        </span>
      </Tip>
    )
  return (
    <Tip content={`Saved AI analysis ${run.label}, generated by ${run.modelLabel} on ${new Date(run.completedAt ?? run.startedAt).toLocaleString('en-GB')}. Citations verified against source text; findings need analyst review.`}>
      <span className={cn(base, 'border-accent-200 bg-accent-50 text-accent-700', className)}>
        AI analysis · {run.label}
      </span>
    </Tip>
  )
}

const evidenceStatusMeta: Record<EvidenceStatus, { label: string; tip: string; tone: 'accent' | 'amber' | 'rose' }> = {
  validated: { label: 'Quotes matched', tip: 'Every quotation cited for this finding was found in the source text. This confirms the words appear in the source, not that the finding is correct.', tone: 'accent' },
  partial: { label: 'Some quotes rejected', tip: 'At least one quotation the AI cited could not be found in the source and was discarded. The remaining quotations matched.', tone: 'amber' },
  insufficient: { label: 'Insufficient evidence', tip: 'No supporting quotation could be verified in the source text. Treat this finding as unsupported.', tone: 'rose' },
}

export function EvidenceStatusBadge({ status }: { status?: EvidenceStatus }) {
  if (!status) return null
  const m = evidenceStatusMeta[status]
  return (
    <Tip content={m.tip}>
      <span>
        <Badge tone={m.tone}>{m.label}</Badge>
      </span>
    </Tip>
  )
}

export function CompanyChip({ name }: { name: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded bg-ink-900/[0.04] px-1.5 h-[18px] text-2xs font-medium text-ink-600">
      <Building2 className="size-2.5 text-ink-400" />
      {name}
    </span>
  )
}

export function EmptyState({ icon: Icon, title, description }: { icon: LucideIcon; title: string; description?: string }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
      <span className="mb-3 inline-flex size-9 items-center justify-center rounded-lg border border-line bg-canvas text-ink-400">
        <Icon className="size-4" />
      </span>
      <div className="text-sm font-medium text-ink-800">{title}</div>
      {description && <div className="mt-1 max-w-xs text-xs text-ink-500">{description}</div>}
    </div>
  )
}
