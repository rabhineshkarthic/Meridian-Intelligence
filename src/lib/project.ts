import type { Excerpt, Project, Source } from '@/data/types'

export interface ProjectIndex {
  sourceById: Map<string, Source>
  excerptById: Map<string, Excerpt>
}

const cache = new WeakMap<Project, ProjectIndex>()

export function indexProject(project: Project): ProjectIndex {
  const hit = cache.get(project)
  if (hit) return hit
  const sourceById = new Map<string, Source>()
  const excerptById = new Map<string, Excerpt>()
  for (const s of project.sources) {
    sourceById.set(s.id, s)
    for (const e of s.excerpts) excerptById.set(e.id, e)
  }
  const idx = { sourceById, excerptById }
  cache.set(project, idx)
  return idx
}

/** Distinct source ids that back a finding's evidence links. */
export function findingSourceIds(project: Project, findingId: string): string[] {
  const f = project.findings.find((x) => x.id === findingId)
  if (!f) return []
  return Array.from(new Set(f.evidence.map((e) => e.excerptId.split('-')[0])))
}
