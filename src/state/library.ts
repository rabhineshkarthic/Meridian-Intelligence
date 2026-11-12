import { useEffect, useMemo, useState } from 'react'
import { projects as demoProjects } from '@/data'
import type { RunInfo } from '@/data/types'
import { api } from '@/lib/api'
import { useWorkspace } from '@/state/workspace'

/** One saved analysis in the Intelligence Library: a run of a live project, or a synthetic demonstration dossier. */
export interface Dossier {
  key: string
  projectId: string
  projectName: string
  projectCode: string
  mode: 'live' | 'synthetic'
  run: RunInfo | null
  label: string
  title: string
  /** ISO time for live runs; a display label for synthetic dossiers. */
  date: string
  status: RunInfo['status'] | 'sample'
  /** The project's newest completed run: opens the editable analysis. Earlier runs open read-only. */
  isLatest: boolean
  sourceCount: number
  findingCount: number | null
  citations: number | null
  /** Team workspace: who launched the run (or created the project). */
  by: string | null
  coverage: RunInfo['coverage'] | null
}

// Saved runs never change once completed, so their findings counts are fetched once per page load.
const findingCounts = new Map<string, number>()

/** Every saved analysis the signed-in user can open. Read-only: lists runs and reads saved dossiers, never starts one. */
export function useLibrary() {
  const { projects, backend } = useWorkspace()
  const live = useMemo(() => projects.filter((p) => p.mode === 'live'), [projects])
  const liveKey = live.map((p) => `${p.id}:${p.detail}`).join('|')
  const [runs, setRuns] = useState<Record<string, RunInfo[]>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [, setCountsVersion] = useState(0)

  useEffect(() => {
    if (backend.online === false) {
      setLoading(false)
      return
    }
    if (backend.online === null) return
    let cancelled = false
    setLoading(true)
    Promise.all(live.map((p) => api.listRuns(p.id).then((r) => [p.id, r] as const)))
      .then((pairs) => !cancelled && (setRuns(Object.fromEntries(pairs)), setError(null)))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : String(e)))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [liveKey, backend.online])

  // Findings per completed run, read from the saved dossier (no AI involved), a couple at a time.
  useEffect(() => {
    const todo = Object.values(runs)
      .flat()
      .filter((r) => r.status === 'completed' && !findingCounts.has(r.id))
    if (!todo.length) return
    let cancelled = false
    ;(async () => {
      for (let i = 0; i < todo.length && !cancelled; i += 2) {
        await Promise.all(
          todo.slice(i, i + 2).map((r) =>
            api
              .getProject(r.projectId, r.id)
              .then((p) => findingCounts.set(r.id, p.findings.length))
              .catch(() => undefined),
          ),
        )
        if (!cancelled) setCountsVersion((v) => v + 1)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [runs])

  const dossiers: Dossier[] = []
  for (const p of live) {
    const list = runs[p.id] ?? []
    const newest = list.find((r) => r.status === 'completed')
    for (const r of list) {
      dossiers.push({
        key: `${p.id}:${r.id}`, projectId: p.id, projectName: p.name, projectCode: p.code, mode: 'live', run: r, label: r.label,
        title: r.question, date: r.completedAt ?? r.startedAt, status: r.status, isLatest: r.id === newest?.id,
        sourceCount: r.sourceIds.length, findingCount: findingCounts.get(r.id) ?? null, citations: r.citations?.valid ?? null,
        by: r.startedBy || p.createdBy || null, coverage: r.coverage ?? null,
      })
    }
  }
  dossiers.sort((a, b) => b.date.localeCompare(a.date))
  const projectsWithoutRuns = loading ? [] : live.filter((p) => !(runs[p.id] ?? []).length)

  const samples: Dossier[] = demoProjects.map((p) => ({
    key: p.id, projectId: p.id, projectName: p.name, projectCode: p.code, mode: 'synthetic', run: null, label: p.synthesisRun.id,
    title: p.researchQuestions[0]?.question ?? p.objective, date: p.synthesisRun.completed, status: 'sample', isLatest: true,
    sourceCount: p.sources.length, findingCount: p.findings.length, citations: null, by: null, coverage: null,
  }))

  return { dossiers, samples, projectsWithoutRuns, loading, error }
}
