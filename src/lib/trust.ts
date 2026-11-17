// What each statement in an analysis has, and has not, been checked for. One vocabulary on every screen and in the PDF:
// a matched citation shows the quoted words exist in the source, not that the claim or its interpretation is correct.
// Pure functions (no React), so they are unit-tested directly (src/lib/trust.test.ts).
import type { Correction, Finding, VerificationStatus } from '@/data/types'

export type TrustTone = 'ok' | 'info' | 'warn' | 'bad' | 'muted'

export interface TrustLabel {
  key: 'citation' | 'corroboration' | 'interpretation' | 'review' | 'uncertain'
  label: string
  tone: TrustTone
  title: string
}

export const TRUST_TERMS: { key: TrustLabel['key'] | 'workflow'; label: string; meaning: string }[] = [
  { key: 'workflow', label: 'Workflow completed', meaning: 'The software task ran and its output passed Meridian Intelligence’s format and contract checks.' },
  { key: 'citation', label: 'Citation matched', meaning: 'The quoted words were found in the extracted source text. This does not show the claim is true or correctly interpreted.' },
  { key: 'corroboration', label: 'Independently corroborated', meaning: 'Supporting quotations come from two or more independent organisations (several documents from one publisher count once).' },
  { key: 'interpretation', label: 'AI-generated interpretation', meaning: 'Wording, relevance and conclusions written by the AI beyond the quoted words.' },
  { key: 'review', label: 'Analyst reviewed / approved', meaning: 'A recorded analyst decision. Approved = an analyst marked the finding verified.' },
  { key: 'uncertain', label: 'Incomplete or uncertain', meaning: 'A module or check did not finish, or a deterministic check raised a doubt.' },
]

const UNCERTAIN_CHECKS = new Set(['no_support', 'unsupported_figure', 'period_not_in_evidence', 'no_period', 'compound_claim'])

export function findingTrust(f: Finding, review: VerificationStatus): TrustLabel[] {
  const out: TrustLabel[] = []
  const cc = f.citationCheck
  const supporting = cc?.supporting ?? f.evidence.filter((e) => e.stance === 'supports').length
  if (f.evidenceStatus === 'insufficient' || supporting === 0) {
    out.push({ key: 'citation', label: 'No matched supporting quotation', tone: 'bad', title: 'No supporting quotation was found in the source text.' })
  } else {
    const total = cc?.total ?? f.evidence.length
    out.push({
      key: 'citation',
      label: `Citation matched · ${total} quotation${total === 1 ? '' : 's'}`,
      tone: 'info',
      title: 'The quoted words were found in the extracted source text. This does not show that the claim is true or correctly interpreted.',
    })
  }
  const ind = f.independence?.independent ?? 0
  if (ind >= 2) out.push({ key: 'corroboration', label: `Independently corroborated · ${ind} organisations`, tone: 'ok', title: (f.independence?.groups ?? []).map((g) => g.label).join(', ') })
  else if (ind === 1) out.push({ key: 'corroboration', label: 'Single independent source', tone: 'warn', title: f.independence?.groups[0]?.label ?? '' })
  out.push({ key: 'interpretation', label: 'AI-generated interpretation', tone: 'muted', title: 'The statement’s wording and its relevance were written by the AI.' })
  out.push(
    review === 'verified'
      ? { key: 'review', label: 'Analyst approved', tone: 'ok', title: 'An analyst marked this finding verified.' }
      : review === 'flagged'
        ? { key: 'review', label: 'Analyst reviewed · flagged', tone: 'warn', title: 'An analyst flagged this finding for follow-up.' }
        : review === 'rejected'
          ? { key: 'review', label: 'Analyst reviewed · rejected', tone: 'bad', title: 'An analyst rejected this finding.' }
          : { key: 'review', label: 'Not analyst-reviewed', tone: 'warn', title: 'No analyst decision has been recorded.' },
  )
  const doubts = (f.checks ?? []).filter((c) => UNCERTAIN_CHECKS.has(c.kind))
  if ((f.unsupportedFigures?.length ?? 0) > 0 && !doubts.some((c) => c.kind === 'unsupported_figure')) doubts.push({ kind: 'unsupported_figure', text: `${f.unsupportedFigures!.join(', ')} not found in the cited passages.` })
  if (doubts.length) out.push({ key: 'uncertain', label: `Uncertain · ${doubts.length} check${doubts.length === 1 ? '' : 's'}`, tone: 'bad', title: doubts.map((c) => c.text).join(' ') })
  return out
}

/** Corrections that apply to one statement (by target and optional id), active first. */
export function correctionsFor(all: Correction[] | undefined, target: string, targetId?: string, statement?: string): Correction[] {
  return (all ?? [])
    .filter((c) => c.target === target && (!targetId || !c.targetId || c.targetId === targetId) && (!statement || !c.statement || statement.includes(c.statement.slice(0, 40))))
    .sort((a, b) => (a.status === b.status ? 0 : a.status === 'active' ? -1 : 1))
}

/** Splits a text into the sentences that have an active correction and those that do not, so a correction can be shown
 *  directly beside the sentence it corrects while the AI wording stays exactly as saved. */
export function annotate(text: string, corrections: Correction[]): { text: string; corrections: Correction[] }[] {
  const active = corrections.filter((c) => c.status === 'active' && c.statement)
  if (!text || !active.length) return [{ text, corrections: [] }]
  const parts: { text: string; corrections: Correction[] }[] = []
  let rest = text
  for (const c of active) {
    const i = rest.indexOf(c.statement)
    if (i < 0) continue
    if (i > 0) parts.push({ text: rest.slice(0, i), corrections: [] })
    parts.push({ text: c.statement, corrections: [c] })
    rest = rest.slice(i + c.statement.length)
  }
  if (rest) parts.push({ text: rest, corrections: [] })
  return parts.length ? parts : [{ text, corrections: [] }]
}

/** Neutral reading of a benchmark cell: its rank among the compared cells, never "advantage" or "gap". */
export function rankText(c: { rankLabel?: string; vsMarket?: string; smallBase?: boolean }, marketLabel?: string): string {
  const bits = [c.rankLabel]
  if (c.vsMarket && marketLabel) bits.push(c.vsMarket === 'equal' ? `equal to ${marketLabel.toLowerCase()}` : `${c.vsMarket} ${marketLabel.toLowerCase()}`)
  if (c.smallBase) bits.push('small base')
  return bits.filter(Boolean).join(' · ')
}

/** Per-run versus cumulative costs, worded so a resumed task's total is not mistaken for one request. */
export function costLabel(costUsd: number, attempts: number): string {
  const v = `$${costUsd.toFixed(5)}`
  return attempts > 1 ? `${v} total across ${attempts} requests` : v
}
