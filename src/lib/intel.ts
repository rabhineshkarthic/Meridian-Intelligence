import type { Competitor, Finding, MatrixCell, Project, Source } from '@/data/types'

const firstWord = (s: string) => s.split(/\s+/)[0].toLowerCase()

/** Resolve a company mention (e.g. "Voltaris") to a competitor in the project. */
export function competitorFor(project: Project, name: string): Competitor | undefined {
  const w = firstWord(name)
  return project.competitors.find((c) => firstWord(c.name) === w)
}

export function findingCompetitors(project: Project, f: Finding): Competitor[] {
  const out: Competitor[] = []
  for (const n of f.companies) {
    const c = competitorFor(project, n)
    if (c && !out.includes(c)) out.push(c)
  }
  return out
}

export function findingsForCompetitor(project: Project, c: Competitor): Finding[] {
  return project.findings.filter((f) => findingCompetitors(project, f).includes(c))
}

/** Sources whose extracted entities mention the competitor. */
export function sourcesMentioning(project: Project, c: Competitor): Source[] {
  const w = firstWord(c.name)
  return project.sources.filter((s) => s.entities.some((e) => firstWord(e) === w))
}

export function findingSourceIds(f: Finding): string[] {
  return Array.from(new Set(f.evidence.map((e) => e.excerptId.split('-')[0])))
}

export type Position = 'Advantage' | 'Parity' | 'Gap'

/** Qualitative relative position derived from the analyst-coded cell. */
export function positionOf(cell: MatrixCell): Position {
  return cell.score >= 4 ? 'Advantage' : cell.score === 3 ? 'Parity' : 'Gap'
}

export const positionStyle: Record<Position, { dot: string; cell: string; text: string; label: string }> = {
  Advantage: { dot: 'bg-accent-500', cell: 'bg-accent-50 ring-accent-200', text: 'text-accent-700', label: 'Higher than the peers shown' },
  Parity: { dot: 'bg-navy-400', cell: 'bg-[#F3F5F8] ring-line-strong', text: 'text-ink-700', label: 'Similar to the peers shown' },
  Gap: { dot: 'bg-signal-amber', cell: 'bg-[#FBF3E3] ring-[#F0DDB4]', text: 'text-[#8A5D0A]', label: 'Lower than the peers shown' },
}

export function toTime(d: string): number {
  const t = Date.parse(d)
  return Number.isNaN(t) ? NaN : t
}

export function shortDate(t: number) {
  return new Date(t).toLocaleDateString('en-GB', { day: '2-digit', month: 'short' })
}
