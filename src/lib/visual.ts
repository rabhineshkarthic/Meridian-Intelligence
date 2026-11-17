// Counts behind Meridian Intelligence's visual views. Every value is a count of saved records of the viewed analysis
// (findings, verified quotations, cited passages, extracted words, analyst decisions); nothing is estimated or scored.
// Each metric keeps its own unit: findings, distinct documents, quotations, distinct passages and words are never mixed.
import type { Finding, FindingCategory, Project, Source, Stance, VerificationStatus } from '@/data/types'
import { agreementOf, sourcesByStance, type Agreement } from '@/components/shared/research'
import { coverageRows } from '@/components/charts/evidence'

/** Document id of a cited quotation ("D3-E12" → "D3"). */
export const docOf = (excerptId: string) => excerptId.split('-')[0]

const impactRank = { High: 0, Medium: 1, Low: 2 } as const
const agreementRank: Record<Agreement, number> = { corroborated: 0, contested: 1, single: 2, unsupported: 3 }

/** Highest impact first, then the best-corroborated: the order the Intelligence Brief has always used. */
export function byPriority(findings: Finding[]): Finding[] {
  return [...findings].sort(
    (a, b) => impactRank[a.impact] - impactRank[b.impact] || agreementRank[agreementOf(a)] - agreementRank[agreementOf(b)] || a.id.localeCompare(b.id, undefined, { numeric: true }),
  )
}

/** Three to five priority findings: at most five, and fewer only when the analysis has fewer. */
export const priorityFindings = (findings: Finding[]) => byPriority(findings).slice(0, 5)

export interface ThemeCount {
  theme: FindingCategory
  findings: Finding[]
}

/** Saved findings per research theme (finding category). Counts findings, not documents or citations. */
export function findingsByTheme(findings: Finding[]): ThemeCount[] {
  const m = new Map<FindingCategory, Finding[]>()
  for (const f of findings) m.set(f.category, [...(m.get(f.category) ?? []), f])
  return [...m.entries()].map(([theme, fs]) => ({ theme, findings: fs })).sort((a, b) => b.findings.length - a.findings.length || a.theme.localeCompare(b.theme))
}

export const REVIEW_ORDER: VerificationStatus[] = ['verified', 'flagged', 'rejected', 'pending']
export const reviewLabel: Record<VerificationStatus, string> = { verified: 'Verified', flagged: 'Flagged', rejected: 'Rejected', pending: 'Not reviewed' }

export function reviewTally(findings: Finding[], status: (id: string) => VerificationStatus): Record<VerificationStatus, number> {
  const out: Record<VerificationStatus, number> = { verified: 0, flagged: 0, rejected: 0, pending: 0 }
  findings.forEach((f) => out[status(f.id)]++)
  return out
}

export const AGREEMENT_ORDER: Agreement[] = ['corroborated', 'single', 'contested', 'unsupported']
export const agreementShort: Record<Agreement, string> = {
  corroborated: 'Two or more documents',
  single: 'One document',
  contested: 'Conflicting quotation',
  unsupported: 'No verified support',
}

export function agreementTally(findings: Finding[]): Record<Agreement, Finding[]> {
  const out: Record<Agreement, Finding[]> = { corroborated: [], single: [], contested: [], unsupported: [] }
  findings.forEach((f) => out[agreementOf(f)].push(f))
  return out
}

/** The documents the viewed analysis read (all project documents for the demonstration datasets). */
export function analysedIds(project: Project): string[] {
  return project.analysis?.run?.sourceIds ?? project.sources.map((s) => s.id)
}

export interface SourceContribution {
  source: Source
  inRun: boolean
  /** Verified quotations from this document cited by findings (any stance). */
  quotations: number
  /** Distinct source passages behind those quotations. */
  passages: number
  /** Findings with at least one supporting quotation from this document. */
  supports: string[]
  /** Findings with a verified contradicting quotation from this document. */
  contradicts: string[]
  /** Findings this document is the only supporting document for. */
  soleSupport: string[]
  words: number | null
  indexed: number
  selected: number | null
  pctWords: number | null
}

/** Per document: what the findings cite from it, next to how much of it exists and how much the AI read. */
export function sourceContribution(project: Project, findings: Finding[]): SourceContribution[] {
  const { excerptById } = indexExcerpts(project)
  const cov = new Map(coverageRows(project).map((r) => [r.source.id, r]))
  const analysed = new Set(analysedIds(project))
  return project.sources.map((s) => {
    const links = findings.flatMap((f) => f.evidence.filter((e) => docOf(e.excerptId) === s.id).map((e) => ({ f, e })))
    const passages = new Set(links.map(({ e }) => excerptById.get(e.excerptId)?.passageId ?? e.excerptId))
    const supports = Array.from(new Set(links.filter(({ e }) => e.stance === 'supports').map(({ f }) => f.id)))
    const contradicts = Array.from(new Set(links.filter(({ e }) => e.stance === 'contradicts').map(({ f }) => f.id)))
    const soleSupport = supports.filter((id) => {
      const f = findings.find((x) => x.id === id)
      return f ? sourcesByStance(f).supports.length === 1 : false
    })
    const c = cov.get(s.id)
    return {
      source: s,
      inRun: analysed.has(s.id),
      quotations: links.length,
      passages: passages.size,
      supports,
      contradicts,
      soleSupport,
      words: s.wordCount ?? null,
      indexed: c?.indexed ?? 0,
      selected: c?.selected ?? null,
      pctWords: c?.pctWords ?? null,
    }
  })
}

function indexExcerpts(project: Project) {
  const excerptById = new Map(project.sources.flatMap((s) => s.excerpts.map((e) => [e.id, e] as const)))
  return { excerptById }
}

export interface GapSummary {
  single: Finding[]
  unsupported: Finding[]
  contested: Finding[]
  awaitingReview: Finding[]
  /** Analysed documents whose text was only partly extracted (or not at all). */
  incomplete: Source[]
  /** Analysed documents that no finding cites. */
  uncited: string[]
  /** Project documents the viewed analysis did not include. */
  notIncluded: string[]
  focused: boolean
}

export function evidenceGaps(project: Project, findings: Finding[], status: (id: string) => VerificationStatus): GapSummary {
  const analysed = analysedIds(project)
  const cited = new Set(findings.flatMap((f) => f.evidence.map((e) => docOf(e.excerptId))))
  const t = agreementTally(findings)
  return {
    single: t.single,
    unsupported: t.unsupported,
    contested: t.contested,
    awaitingReview: findings.filter((f) => status(f.id) === 'pending'),
    incomplete: project.sources.filter((s) => analysed.includes(s.id) && (s.status === 'Partial' || s.status === 'Unreadable')),
    uncited: analysed.filter((id) => !cited.has(id) && project.sources.some((s) => s.id === id)),
    notIncluded: project.analysis?.run ? project.sources.filter((s) => !analysed.includes(s.id)).map((s) => s.id) : [],
    focused: project.analysis?.run?.coverage?.mode === 'focused',
  }
}

/* ---------------------------------------------------------------- evidence relationship network */

export type NodeKind = 'finding' | 'document' | 'theme'
export interface NetNode {
  id: string
  kind: NodeKind
  /** Finding id, document id or theme name. */
  ref: string
  label: string
}
export interface NetEdge {
  id: string
  from: string
  to: string
  kind: Stance | 'theme'
  /** Verified quotations behind a document–finding link. */
  excerptIds: string[]
  findingId: string
  docId?: string
}

/** Only recorded relationships: a document's verified quotation for a finding, and a finding's theme. */
export function evidenceNetwork(project: Project, findings: Finding[]) {
  const analysed = analysedIds(project)
  const titles = new Map(project.sources.map((s) => [s.id, s.title]))
  const docs: NetNode[] = analysed.filter((id) => titles.has(id)).map((id) => ({ id: `d:${id}`, kind: 'document', ref: id, label: titles.get(id)! }))
  const fNodes: NetNode[] = findings.map((f) => ({ id: `f:${f.id}`, kind: 'finding', ref: f.id, label: f.title }))
  const themes: NetNode[] = Array.from(new Set(findings.map((f) => f.category))).map((t) => ({ id: `t:${t}`, kind: 'theme', ref: t, label: t }))
  const edges: NetEdge[] = []
  for (const f of findings) {
    edges.push({ id: `t:${f.id}`, from: `f:${f.id}`, to: `t:${f.category}`, kind: 'theme', excerptIds: [], findingId: f.id })
    const groups = new Map<string, string[]>()
    for (const e of f.evidence) {
      const d = docOf(e.excerptId)
      if (!analysed.includes(d)) continue
      const k = `${d}|${e.stance}`
      groups.set(k, [...(groups.get(k) ?? []), e.excerptId])
    }
    for (const [k, ex] of groups) {
      const [d, stance] = k.split('|') as [string, Stance]
      edges.push({ id: `${f.id}:${d}:${stance}`, from: `d:${d}`, to: `f:${f.id}`, kind: stance, excerptIds: ex, findingId: f.id, docId: d })
    }
  }
  return { docs, findings: fNodes, themes, edges }
}

/** Neighbourhood of a selected node: the node, its links and the nodes at their other end. */
export function neighbourhood(edges: NetEdge[], nodeId: string) {
  const nodes = new Set([nodeId])
  const links = new Set<string>()
  // A theme or document highlights its findings and, through them, nothing further; a finding highlights both sides.
  for (const e of edges)
    if (e.from === nodeId || e.to === nodeId) {
      links.add(e.id)
      nodes.add(e.from)
      nodes.add(e.to)
    }
  return { nodes, links }
}
