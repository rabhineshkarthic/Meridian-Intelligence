// Evidence Stress Test: which findings keep their recorded support when chosen documents are set aside.
// Deterministic and local. It recounts the saved, verified citations of one analysis; it never calls the AI,
// never rewrites a finding and never says whether a finding is true. Documents are counted as distinct files:
// their provenance is not recorded, so two reports repeating one study would still count twice.
import type { Contradiction, Finding, Project } from '@/data/types'
import { sourcesByStance } from '@/components/shared/research'

export type Resilience = 'multiple' | 'single' | 'none' | 'conflict' | 'nodata'

export const resilienceLabel: Record<Resilience, string> = {
  multiple: 'Multiple distinct documents retained',
  single: 'Single supporting document retained',
  none: 'No recorded support remaining',
  conflict: 'Conflicting evidence remains',
  nodata: 'Insufficient evidence data to assess',
}

/** Lower = weaker recorded support; used to find the findings whose support changes most. */
const strength: Record<Resilience, number> = { nodata: -1, none: 0, single: 1, conflict: 1, multiple: 2 }

export interface FindingStress {
  finding: Finding
  supportsBefore: string[]
  supportsAfter: string[]
  contradictsBefore: string[]
  contradictsAfter: string[]
  contextAfter: string[]
  before: Resilience
  after: Resilience
  /** Supporting documents lost under the scenario. */
  lost: string[]
  /** The scenario removes at least one of its supporting documents. */
  weakened: boolean
}

export interface ContradictionStress {
  contradiction: Contradiction
  sides: [string | null, string | null]
  /** Documents of this record that the scenario excludes; the record is then not represented. */
  excludedSides: string[]
}

export interface DocumentInfluence {
  id: string
  title: string
  /** Findings this document supports with at least one verified quotation. */
  supports: string[]
  /** Findings for which it is the only supporting document. */
  soleSupport: string[]
  /** Findings that drop from two supporting documents to one without it. */
  lastOfTwo: string[]
  citations: number
  contradictions: number
}

function categorise(supports: string[], contradicts: string[], hadEvidence: boolean): Resilience {
  if (!hadEvidence) return 'nodata'
  if (contradicts.length) return 'conflict'
  if (supports.length >= 2) return 'multiple'
  if (supports.length === 1) return 'single'
  return 'none'
}

/** Documents that were part of the analysis (the stress test can only remove what the analysis used). */
export function analysedDocuments(project: Project): string[] {
  const run = project.analysis?.run
  if (run) return run.sourceIds
  return project.sources.map((s) => s.id)
}

export function stressFindings(findings: Finding[], excluded: Set<string>): FindingStress[] {
  return findings.map((finding) => {
    const by = sourcesByStance(finding)
    // A finding whose citations all failed verification (or that cites nothing) gives nothing to recount.
    const hadEvidence = finding.evidence.length > 0 && !(finding.evidenceStatus === 'insufficient' && by.supports.length === 0 && by.contradicts.length === 0)
    const keep = (ids: string[]) => ids.filter((id) => !excluded.has(id))
    const supportsAfter = keep(by.supports)
    const contradictsAfter = keep(by.contradicts)
    const before = categorise(by.supports, by.contradicts, hadEvidence)
    const after = categorise(supportsAfter, contradictsAfter, hadEvidence)
    const lost = by.supports.filter((id) => excluded.has(id))
    return {
      finding,
      supportsBefore: by.supports,
      supportsAfter,
      contradictsBefore: by.contradicts,
      contradictsAfter,
      contextAfter: keep(by.context),
      before,
      after,
      lost,
      weakened: lost.length > 0,
    }
  })
}

/** Most affected first: biggest drop in category, then the weakest remaining support, then most documents lost. */
export function byImpact(rows: FindingStress[]): FindingStress[] {
  return [...rows].sort(
    (a, b) =>
      strength[b.before] - strength[b.after] - (strength[a.before] - strength[a.after]) ||
      strength[a.after] - strength[b.after] ||
      b.lost.length - a.lost.length ||
      a.finding.id.localeCompare(b.finding.id, undefined, { numeric: true }),
  )
}

export function stressContradictions(project: Project, excluded: Set<string>): ContradictionStress[] {
  const src = (excerptId: string) => project.sources.find((s) => s.excerpts.some((e) => e.id === excerptId))?.id ?? excerptId.split('-')[0] ?? null
  return project.contradictions.map((c) => {
    const sides: [string | null, string | null] = [src(c.claimA.excerptId), src(c.claimB.excerptId)]
    return { contradiction: c, sides, excludedSides: Array.from(new Set(sides.filter((s): s is string => !!s && excluded.has(s)))) }
  })
}

export function documentInfluence(project: Project, findings: Finding[]): DocumentInfluence[] {
  return analysedDocuments(project).map((id) => {
    const src = project.sources.find((s) => s.id === id)
    const supports: string[] = []
    const soleSupport: string[] = []
    const lastOfTwo: string[] = []
    let citations = 0
    for (const f of findings) {
      const by = sourcesByStance(f)
      citations += f.evidence.filter((e) => e.excerptId.split('-')[0] === id).length
      if (!by.supports.includes(id)) continue
      supports.push(f.id)
      if (by.supports.length === 1) soleSupport.push(f.id)
      if (by.supports.length === 2) lastOfTwo.push(f.id)
    }
    const contradictions = project.contradictions.filter((c) => [c.claimA.excerptId, c.claimB.excerptId].some((x) => x.split('-')[0] === id)).length
    return { id, title: src?.title ?? id, supports, soleSupport, lastOfTwo, citations, contradictions }
  })
}

export function tally(rows: FindingStress[], key: 'before' | 'after') {
  const out: Record<Resilience, number> = { multiple: 0, single: 0, none: 0, conflict: 0, nodata: 0 }
  rows.forEach((r) => out[r[key]]++)
  return out
}

/** Scenario exclusions travel in the URL (?exclude=D7,D9) so the Analysis and Brief views show the same scenario. */
export function parseExcluded(value: string | null, allowed: string[]): Set<string> {
  if (!value) return new Set()
  return new Set(value.split(',').map((s) => s.trim()).filter((s) => allowed.includes(s)))
}
