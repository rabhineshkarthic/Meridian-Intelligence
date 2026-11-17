// Trust presentation shared by the dashboard, the brief and the PDF report: what each statement has been checked for,
// corrections shown beside the statements they correct, and which documents actually reached the AI. Read-only views of
// the saved run; the AI output is never edited.
import { AlertTriangle, BadgeCheck, ChevronDown, FileWarning, Info, ShieldAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type { Correction, Finding } from '@/data/types'
import { annotate, findingTrust, TRUST_TERMS, type TrustTone } from '@/lib/trust'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'

const toneCls: Record<TrustTone, string> = {
  ok: 'border-accent-200 bg-accent-50 text-accent-700',
  info: 'border-[#C9D3F5] bg-[#EEF1FC] text-[#3B46B0]',
  warn: 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]',
  bad: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]',
  muted: 'border-line bg-canvas text-ink-600',
}

/** One row of labels per finding: citation match, corroboration, AI interpretation, analyst decision, open doubts. */
export function TrustBadges({ finding, className }: { finding: Finding; className?: string }) {
  const { verification, isLive } = useWorkspace()
  if (!isLive) return null
  return (
    <span className={cn('inline-flex flex-wrap items-center gap-1', className)} data-trust={finding.id}>
      {findingTrust(finding, verification(finding.id).status).map((l) => (
        <span key={l.key} title={l.title} data-trust-label={l.key} className={cn('whitespace-nowrap rounded border px-1.5 py-px font-sans text-[10.5px] font-medium', toneCls[l.tone])}>
          {l.label}
        </span>
      ))}
    </span>
  )
}

export function TrustLegend({ className }: { className?: string }) {
  return (
    <dl className={cn('grid gap-x-6 gap-y-1.5 font-sans text-[11.5px] sm:grid-cols-2', className)} data-trust-legend>
      {TRUST_TERMS.map((t) => (
        <div key={t.key}>
          <dt className="font-semibold text-ink-800">{t.label}</dt>
          <dd className="text-ink-600">{t.meaning}</dd>
        </div>
      ))}
    </dl>
  )
}

/** AI text as saved, with any sentence that has an active correction marked and the correction shown directly beside it. */
export function CorrectedText({ text, corrections, className }: { text: string; corrections: Correction[]; className?: string }) {
  const parts = annotate(text, corrections)
  return (
    <span className={className}>
      {parts.map((p, i) =>
        p.corrections.length ? (
          <span key={i} data-corrected-statement>
            <span className="bg-[#FBEEF3] line-through decoration-[#9C3A5E]/60 decoration-1">{p.text}</span>
            {p.corrections.map((c) => (
              <span key={c.id} className="ml-1 inline rounded border border-[#F2D3DF] bg-white px-1.5 py-px font-sans text-[11px] not-italic text-[#9C3A5E]" data-correction={c.id}>
                <strong className="font-semibold">{c.kind === 'system' ? 'Meridian Intelligence correction' : 'Analyst correction'}:</strong> {c.text}
              </span>
            ))}
          </span>
        ) : (
          <span key={i}>{p.text}</span>
        ),
      )}
    </span>
  )
}

/** Active corrections first and prominent; resolved corrections and processing history collapsed below. */
export function CorrectionsPanel({ printable }: { printable?: boolean }) {
  const { project } = useWorkspace()
  const [open, setOpen] = useState(false)
  const active = (project.corrections ?? []).filter((c) => c.status === 'active')
  const resolved = (project.corrections ?? []).filter((c) => c.status === 'resolved')
  const notes = project.systemNotes ?? []
  const current = notes.filter((n) => n.state !== 'resolved')
  const history = notes.filter((n) => n.state === 'resolved')
  if (!active.length && !resolved.length && !notes.length) return null
  return (
    <div className="space-y-2" data-corrections>
      {active.map((c) => (
        <div key={c.id} className="rounded-md border border-[#F2D3DF] bg-[#FBEEF3] px-3 py-2 text-[12px] text-ink-800 print:break-inside-avoid" data-active-correction={c.id}>
          <div className="flex items-center gap-1.5 font-semibold text-[#9C3A5E]">
            <ShieldAlert className="size-3.5" /> Active correction · {c.kind === 'system' ? 'Meridian Intelligence consistency check' : c.author}
          </div>
          {c.statement && (
            <p className="mt-1 text-ink-600">
              AI statement (kept unchanged): <span className="italic">“{c.statement}”</span>
            </p>
          )}
          <p className="mt-0.5">{c.text}</p>
        </div>
      ))}
      {current.map((n) => (
        <div key={n.at} className="rounded-md border border-line bg-canvas px-3 py-2 text-[12px] text-ink-700" data-system-note data-note-state="current">
          <span className="font-semibold">Meridian Intelligence note (current):</span> {n.text}
        </div>
      ))}
      {(resolved.length > 0 || history.length > 0) && (
        <div className="text-[12px]">
          {!printable && (
            <button type="button" className="inline-flex items-center gap-1 text-ink-500 hover:text-ink-800" onClick={() => setOpen(!open)} data-toggle-history>
              <ChevronDown className={cn('size-3.5 transition-transform', open && 'rotate-180')} />
              {resolved.length + history.length} resolved item{resolved.length + history.length === 1 ? '' : 's'} (history of earlier problems, since addressed)
            </button>
          )}
          {(open || printable) && (
            <ul className="mt-1.5 space-y-1 border-l border-line pl-3 text-ink-500" data-history>
              {resolved.map((c) => (
                <li key={c.id}>
                  Resolved correction: {c.text} {c.resolution ? `(${c.resolution})` : ''}
                </li>
              ))}
              {history.map((n) => (
                <li key={n.at} data-note-state="resolved">
                  <span className="text-ink-400">{new Date(n.at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })} · resolved:</span> {n.text}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

/** Uploaded → indexed → selected → sent to the AI → cited, and the documents that never reached the AI. */
export function CoveragePanel({ compact }: { compact?: boolean }) {
  const { project } = useWorkspace()
  const c = project.documentCoverage
  if (!c) return null
  const steps: [string, number, string][] = [
    ['Uploaded', c.uploaded, 'Documents in the project'],
    ['Indexed', c.indexed, 'Readable documents split into citable passages'],
    ['Selected', c.selected, 'Documents chosen for this analysis'],
    ['Sent to the AI', c.sentToAi, `At least one passage sent (${c.passagesSent.toLocaleString()} of ${c.passagesIndexed.toLocaleString()} passages)`],
    ['Cited', c.cited, 'At least one verified quotation in the results'],
  ]
  const singles = project.findings.filter((f) => f.evidenceStatus !== 'insufficient' && (f.independence?.independent ?? 0) === 1).length
  const valid = project.findings.filter((f) => f.evidenceStatus !== 'insufficient').length
  return (
    <div data-coverage-panel>
      <ol className="grid grid-cols-5 gap-px overflow-hidden rounded-md border border-line bg-line text-center">
        {steps.map(([k, v, t]) => (
          <li key={k} className="bg-white px-2 py-2" title={t}>
            <div className="tnum text-[18px] font-semibold text-ink-900">{v}</div>
            <div className="text-[10.5px] font-medium uppercase tracking-wide text-ink-500">{k}</div>
          </li>
        ))}
      </ol>
      {valid > 0 && singles / valid >= 0.5 && (
        <p className="mt-2 flex items-start gap-1.5 text-[12px] text-[#8A5D0A]" data-single-source-warning>
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          {singles} of {valid} findings rest on a single independent source. Corroborate them before relying on them.
        </p>
      )}
      {!compact && (c.notSent.length > 0 || c.unusedRelevant.length > 0 || c.sentNotCited.length > 0) && (
        <div className="mt-2 space-y-1 text-[12px] text-ink-700">
          {c.unusedRelevant.length > 0 && (
            <p className="flex items-start gap-1.5" data-unused-relevant>
              <FileWarning className="mt-0.5 size-3.5 shrink-0 text-[#9C3A5E]" />
              <span>
                <strong className="font-semibold">Relevant but not used:</strong> {c.unusedRelevant.map((x) => `${x.sourceId}${x.module ? ` (${x.module})` : ''}`).join(', ')}. They hold matching passages that did not fit within the task limits.
              </span>
            </p>
          )}
          {c.notSent.length > 0 && (
            <p className="flex items-start gap-1.5" data-not-sent>
              <Info className="mt-0.5 size-3.5 shrink-0 text-ink-400" />
              <span>
                <strong className="font-semibold">Selected but never sent to the AI:</strong> {c.notSent.map((x) => `${x.sourceId} (${x.title})`).join('; ')}.
              </span>
            </p>
          )}
          {c.sentNotCited.length > 0 && (
            <p className="flex items-start gap-1.5 text-ink-500">
              <BadgeCheck className="mt-0.5 size-3.5 shrink-0 text-ink-400" />
              <span>Sent but not cited in any verified result: {c.sentNotCited.map((x) => x.sourceId).join(', ')}.</span>
            </p>
          )}
        </div>
      )}
    </div>
  )
}

export function TrustNote({ children }: { children: ReactNode }) {
  return <p className="mt-1 font-sans text-[11px] leading-relaxed text-ink-500">{children}</p>
}
