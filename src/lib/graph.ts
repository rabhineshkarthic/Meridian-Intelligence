// Builds the Intelligence Network from relationships that exist in the project data.
// Every edge maps to a traceable record: an evidence link, a classification,
// a company reference, an implication derivation, a cross-source connection or a contradiction.
import type { FindingCategory, Project, SourceType, Stance } from '@/data/types'
import { findingCompetitors } from './intel'

export type NodeKind = 'source' | 'finding' | 'theme' | 'competitor' | 'implication'
export type EdgeKind = 'evidence' | 'theme' | 'competitor' | 'implication' | 'connection' | 'contradiction'

export interface GNode {
  id: string
  kind: NodeKind | 'heading'
  ref: string
  label: string
  sub?: string
  x: number
  y: number
  w: number
  h: number
}

export interface GEdge {
  id: string
  kind: EdgeKind
  source: string
  target: string
  stance?: Stance
  /** Domain reference: excerpt id, connection id, contradiction id, or target id. */
  ref: string
  findingId?: string
}

export interface GraphFilters {
  show: Record<Exclude<NodeKind, 'finding'>, boolean>
  competitor: string
  theme: FindingCategory | 'all'
  sourceType: SourceType | 'all'
}

export const defaultFilters: GraphFilters = {
  show: { source: true, theme: true, competitor: true, implication: true },
  competitor: 'all',
  theme: 'all',
  sourceType: 'all',
}

const SIZE = {
  source: { w: 216, h: 40 },
  finding: { w: 264, h: 58 },
  theme: { w: 176, h: 32 },
  competitor: { w: 176, h: 32 },
  implication: { w: 236, h: 58 },
  heading: { w: 176, h: 20 },
}
const GAP = 10
const COL = { source: 80, finding: 380, right: 730, implication: 990 }

export function buildGraph(project: Project, filters: GraphFilters) {
  const src = new Map(project.sources.map((s) => [s.id, s]))
  const sidOf = (excerptId: string) => excerptId.split('-')[0]

  // 1. Findings in scope
  const findings = project.findings
    .filter((f) => filters.theme === 'all' || f.category === filters.theme)
    .filter((f) => filters.competitor === 'all' || findingCompetitors(project, f).some((c) => c.id === filters.competitor))
    .filter((f) => filters.sourceType === 'all' || f.evidence.some((e) => src.get(sidOf(e.excerptId))?.type === filters.sourceType))
    .sort((a, b) => a.category.localeCompare(b.category) || a.id.localeCompare(b.id, undefined, { numeric: true }))

  const fIndex = new Map(findings.map((f, i) => [f.id, i]))
  const edges: GEdge[] = []
  const nodes: GNode[] = []

  // 2. Sources cited by findings in scope
  const sourceLinks = new Map<string, number[]>()
  if (filters.show.source)
    for (const f of findings)
      for (const e of f.evidence) {
        const sid = sidOf(e.excerptId)
        if (filters.sourceType !== 'all' && src.get(sid)?.type !== filters.sourceType) continue
        if (!sourceLinks.has(sid)) sourceLinks.set(sid, [])
        sourceLinks.get(sid)!.push(fIndex.get(f.id)!)
        edges.push({ id: `ev:${e.excerptId}:${f.id}`, kind: 'evidence', source: `s:${sid}`, target: `f:${f.id}`, stance: e.stance, ref: e.excerptId, findingId: f.id })
      }
  const bary = (xs: number[]) => xs.reduce((a, b) => a + b, 0) / xs.length
  const sourceIds = Array.from(sourceLinks.keys()).sort((a, b) => bary(sourceLinks.get(a)!) - bary(sourceLinks.get(b)!))

  // 3. Right-hand entities
  type Right = { id: string; kind: 'theme' | 'competitor' | 'implication'; ref: string; label: string; sub?: string; links: number[] }
  const themes = new Map<string, Right>()
  const comps = new Map<string, Right>()
  const imps = new Map<string, Right>()
  for (const f of findings) {
    const i = fIndex.get(f.id)!
    if (filters.show.theme) {
      const key = f.category
      if (!themes.has(key)) themes.set(key, { id: `t:${key}`, kind: 'theme', ref: key, label: key, links: [] })
      themes.get(key)!.links.push(i)
      edges.push({ id: `th:${f.id}`, kind: 'theme', source: `f:${f.id}`, target: `t:${key}`, ref: key, findingId: f.id })
    }
    if (filters.show.competitor)
      for (const c of findingCompetitors(project, f)) {
        if (filters.competitor !== 'all' && c.id !== filters.competitor) continue
        if (!comps.has(c.id)) comps.set(c.id, { id: `c:${c.id}`, kind: 'competitor', ref: c.id, label: c.name, sub: c.segment, links: [] })
        comps.get(c.id)!.links.push(i)
        edges.push({ id: `co:${f.id}:${c.id}`, kind: 'competitor', source: `f:${f.id}`, target: `c:${c.id}`, ref: c.id, findingId: f.id })
      }
    if (filters.show.implication)
      for (const im of project.implications.filter((x) => x.findingIds.includes(f.id))) {
        if (!imps.has(im.id)) imps.set(im.id, { id: `i:${im.id}`, kind: 'implication', ref: im.id, label: im.title, sub: im.label, links: [] })
        imps.get(im.id)!.links.push(i)
        edges.push({ id: `im:${f.id}:${im.id}`, kind: 'implication', source: `f:${f.id}`, target: `i:${im.id}`, ref: im.id, findingId: f.id })
      }
  }

  // 4. Source-to-source relationships among visible sources
  const visibleS = new Set(sourceIds)
  for (const k of project.connections)
    if (visibleS.has(k.from.sourceId) && visibleS.has(k.to.sourceId))
      edges.push({ id: `k:${k.id}`, kind: 'connection', source: `s:${k.from.sourceId}`, target: `s:${k.to.sourceId}`, ref: k.id })
  for (const c of project.contradictions) {
    const a = sidOf(c.claimA.excerptId)
    const b = sidOf(c.claimB.excerptId)
    if (visibleS.has(a) && visibleS.has(b)) edges.push({ id: `x:${c.id}`, kind: 'contradiction', source: `s:${a}`, target: `s:${b}`, ref: c.id })
  }

  // 5. Layout — three ordered columns, vertically centred.
  const stack = (items: { h: number }[]) => items.reduce((a, n) => a + n.h + GAP, 0) - GAP
  const fItems = findings.map(() => SIZE.finding)
  const sItems = sourceIds.map(() => SIZE.source)
  const order = (m: Map<string, Right>) => Array.from(m.values()).sort((a, b) => bary(a.links) - bary(b.links))
  const groups = [
    { key: 'theme', label: 'Market themes', items: order(themes) },
    { key: 'competitor', label: 'Competitors', items: order(comps) },
  ].filter((g) => g.items.length)
  const impItems = order(imps)
  const iItems = impItems.length ? [{ h: SIZE.heading.h }, ...impItems.map(() => SIZE.implication)] : []
  const rItems: { h: number }[] = []
  groups.forEach((g, gi) => {
    rItems.push({ h: SIZE.heading.h + (gi ? 14 : 0) })
    g.items.forEach((it) => rItems.push(SIZE[it.kind]))
  })
  const H = Math.max(stack(fItems), stack(sItems), stack(rItems), stack(iItems), 0)

  let y = (H - stack(sItems)) / 2
  for (const sid of sourceIds) {
    const s = src.get(sid)!
    // Uploaded documents are told apart by title; the demo's publishers are distinctive.
    nodes.push({ id: `s:${sid}`, kind: 'source', ref: sid, label: project.mode === 'live' ? s.title : s.publisher, sub: project.mode === 'live' ? `${sid} · ${s.type}` : s.type, x: COL.source, y, ...SIZE.source })
    y += SIZE.source.h + GAP
  }
  y = (H - stack(fItems)) / 2
  for (const f of findings) {
    nodes.push({ id: `f:${f.id}`, kind: 'finding', ref: f.id, label: f.title, sub: f.category, x: COL.finding, y, ...SIZE.finding })
    y += SIZE.finding.h + GAP
  }
  y = (H - stack(rItems)) / 2
  groups.forEach((g, gi) => {
    if (gi) y += 14
    nodes.push({ id: `g:${g.key}`, kind: 'heading', ref: g.key, label: g.label, x: COL.right, y, ...SIZE.heading })
    y += SIZE.heading.h + GAP
    for (const it of g.items) {
      nodes.push({ id: it.id, kind: it.kind, ref: it.ref, label: it.label, sub: it.sub, x: COL.right, y, ...SIZE[it.kind] })
      y += SIZE[it.kind].h + GAP
    }
  })
  if (impItems.length) {
    y = (H - stack(iItems)) / 2
    nodes.push({ id: 'g:implication', kind: 'heading', ref: 'implication', label: 'Strategic implications', x: COL.implication, y, ...SIZE.heading, w: SIZE.implication.w })
    y += SIZE.heading.h + GAP
    for (const it of impItems) {
      nodes.push({ id: it.id, kind: 'implication', ref: it.ref, label: it.label, sub: it.sub, x: COL.implication, y, ...SIZE.implication })
      y += SIZE.implication.h + GAP
    }
  }

  // Invisible anchor so fit-to-view includes the bracket edges drawn left of the sources.
  if (edges.some((e) => e.kind === 'connection' || e.kind === 'contradiction')) nodes.push({ id: 'g:pad', kind: 'heading', ref: 'pad', label: '', x: 0, y: H / 2, w: 1, h: 1 })
  return { nodes, edges, findingCount: findings.length }
}
