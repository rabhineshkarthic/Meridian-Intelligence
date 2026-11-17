import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '@/components/layout/AuthGate'
import { projects as demoProjects } from '@/data'
import type { Contradiction, Project, ResearchQuestion, RunInfo, Source, VerificationStatus } from '@/data/types'
import { api, ApiError, type AnalysisRequest, type ApiConfig, type NewProject, type ProjectSummary, type ReviewRecord, type SynthesisOptions } from '@/lib/api'

export interface VerificationRecord {
  status: VerificationStatus
  note: string
  updatedAt: string
  by: string
  /** Live projects: run label a decision was carried over from (unchanged statement and evidence). */
  carriedFrom?: string | null
}

/** Entry in the project switcher: synthetic demos and live (API-backed) projects. */
export interface ProjectEntry {
  id: string
  name: string
  shortName: string
  code: string
  status: Project['status']
  mode: 'synthetic' | 'live'
  dueDate: string
  sourceCount: number
  findingCount: number | null
  detail: string
  /** Team workspace: who created the project. */
  createdBy?: string
  /** Live projects: ISO creation time and completed analyses, shown to tell apart projects that share a name. */
  createdAt?: string
  analyses?: number
}

export interface Launch {
  projectId: string
  question: string
  sourceIds: string[]
  provider: 'anthropic' | 'mock'
  model?: string
  at: number
  /** The server refused the request (status set: nothing was sent to the AI) or could not be reached (status null). */
  error: { message: string; status: number | null } | null
}

export interface Notice {
  tone: 'info' | 'success' | 'error'
  text: string
}

type VerificationMap = Record<string, Record<string, VerificationRecord>>

interface WorkspaceState {
  projects: ProjectEntry[]
  project: Project
  isLive: boolean
  /** An earlier saved analysis is open (Intelligence Library): it can be read but not changed. */
  readOnly: boolean
  loading: boolean
  backend: { online: boolean | null; config: ApiConfig | null }
  analyst: string
  setProjectId: (id: string) => void
  /** Opens a saved dossier: a project's latest analysis (runId null) or one of its earlier completed runs. */
  openDossier: (projectId: string, runId: string | null) => void
  verification: (findingId: string) => VerificationRecord
  setVerification: (findingId: string, status: VerificationStatus, note?: string) => void
  resetVerification: () => void
  /** Live projects: saves an analyst decision on a potential contradiction. Resolves true when saved. */
  setContradictionReview: (contradictionId: string, status: Contradiction['resolution'], note: string) => Promise<boolean>
  addQuestion: (question: string) => Promise<void>
  editQuestion: (qid: string, question: string) => Promise<void>
  deleteQuestion: (qid: string) => Promise<void>
  createProject: (body: NewProject) => Promise<string>
  /** Opens an existing live project for a new analysis (its latest state, writable) and returns the ID of the research
   *  question, reusing an identical question already in the project. */
  openForAnalysis: (projectId: string, question: string) => Promise<string>
  updateProject: (patch: Partial<NewProject> & { status?: Project['status'] }) => Promise<void>
  /** Deletes a project (default: the open one) with its documents, analyses and reviews; the spending ledger is kept. */
  deleteProject: (id?: string) => Promise<void>
  uploadSources: (files: File[], projectId?: string) => Promise<{ accepted: Source[]; rejected: { filename: string; error: string }[] }>
  removeSource: (sourceId: string) => Promise<void>
  updateSource: (sourceId: string, patch: Parameters<typeof api.updateSource>[2]) => Promise<void>
  runAnalysis: (req: AnalysisRequest) => Promise<{ cached: boolean; run: RunInfo } | null>
  runSynthesis: (body: SynthesisOptions & { runIds: string[]; model?: string; confirmedMaxCostUsd: number; idempotencyKey: string; repair: boolean }) => Promise<RunInfo>
  /** Resume the failed, skipped or unfinished tasks of a workflow run under a new approval. Completed tasks are not sent again. */
  resumeWorkflow: (runId: string, body: { includeUncertain: boolean; refresh: boolean; confirmedMaxCostUsd: number; idempotencyKey: string }) => Promise<RunInfo>
  activeRun: RunInfo | null
  /** An analysis request sent but not yet answered by the server (documents being prepared), or its refusal. */
  launch: Launch | null
  refresh: () => Promise<void>
  refreshProjects: () => Promise<void>
  notice: Notice | null
  setNotice: (n: Notice | null) => void
}

const Ctx = createContext<WorkspaceState | null>(null)
const STORAGE_KEY = 'meridian.workspace.v1'
const LOCAL_ANALYST = 'A. Karthic'

function readStorage<T>(fallback: T): T {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback
  } catch {
    return fallback
  }
}

function nowLabel() {
  return new Date().toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

function isoLabel(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

/** "17 Nov 2026": the creation date shown beside a project name. */
export function shortDate(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso.slice(0, 10) : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
}

interface Persisted {
  projectId: string
  /** Earlier run being viewed for projectId; null = the latest analysis. */
  runId: string | null
  verification: VerificationMap
  /** The person has picked a project themselves (otherwise the latest research project opens). */
  chosen?: boolean
}

const demoIds = new Set(demoProjects.map((p) => p.id))

/** Placeholder shown while a live project loads, so every screen has a valid shape to render. */
function emptyLive(s: ProjectSummary | undefined, id: string): Project {
  return {
    id, mode: 'live', code: s?.code ?? '—', name: s?.name ?? 'Loading project…', shortName: s?.shortName ?? 'Loading…', client: '—',
    objective: s?.objective ?? '', status: s?.status ?? 'Draft', updated: s?.updated ?? '', owner: s?.createdBy || LOCAL_ANALYST, team: [], scope: [],
    dueDate: '—', synthesisRun: { id: '—', completed: '', duration: '', model: '', coverage: 0 }, researchQuestions: [], sources: [],
    findings: [], trends: [], connections: [], contradictions: [], implications: [], openQuestions: [], competitors: [], themes: [],
    matrix: {}, takeaway: '', landscapeInsights: [], executiveSummary: '', recommendations: [],
    analysis: { state: 'none', run: null, latestRun: null, question: '', stale: [], validation: null },
  }
}

const message = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : String(e))

class ReadOnlyError extends Error {}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  // Team workspace: decisions and questions are credited to the signed-in member (the server does the same).
  const { auth } = useAuth()
  const [ANALYST] = useState(() => (auth.mode === 'friends' && auth.user ? auth.user.name || auth.user.email : LOCAL_ANALYST))
  const initial = readStorage<Persisted>({ projectId: demoProjects[0].id, runId: null, verification: {} })
  const navigate = useNavigate()
  const [projectId, setProjectIdState] = useState(initial.projectId)
  // Earlier run being viewed, tied to its project so switching projects always lands on that project's latest analysis.
  const [viewing, setViewing] = useState<{ projectId: string; runId: string } | null>(initial.runId ? { projectId: initial.projectId, runId: initial.runId } : null)
  const viewRunId = viewing?.projectId === projectId ? viewing.runId : null
  // Read synchronously by the write guard, so a callback from an earlier render never acts on a stale view.
  const viewingRef = useRef(viewing)
  viewingRef.current = viewing
  const view = useCallback((v: { projectId: string; runId: string } | null) => {
    viewingRef.current = v
    setViewing(v)
  }, [])
  const [verificationMap, setVerificationMap] = useState<VerificationMap>(initial.verification)
  const [chosen, setChosen] = useState(!!initial.chosen)
  const [extraQuestions, setExtraQuestions] = useState<Record<string, ResearchQuestion[]>>({})

  const [online, setOnline] = useState<boolean | null>(null)
  const [config, setConfig] = useState<ApiConfig | null>(null)
  const [summaries, setSummaries] = useState<ProjectSummary[]>([])
  const [live, setLive] = useState<Record<string, Project>>({})
  const [liveReviews, setLiveReviews] = useState<Record<string, { runId: string | null; reviews: Record<string, ReviewRecord> }>>({})
  const [loading, setLoading] = useState(false)
  const [activeRun, setActiveRun] = useState<RunInfo | null>(null)
  const [launch, setLaunch] = useState<Launch | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const isLive = !demoIds.has(projectId)

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ projectId, runId: viewRunId, verification: verificationMap, chosen }))
    } catch {
      /* storage unavailable — state remains in memory */
    }
  }, [projectId, viewRunId, verificationMap, chosen])

  // Until someone picks a project themselves, open the most recently updated research project rather than the demonstration.
  useEffect(() => {
    if (chosen || !summaries.length || !demoIds.has(projectId)) return
    setProjectIdState(summaries[0].id)
  }, [summaries, projectId, chosen])

  const refreshProjects = useCallback(async () => {
    try {
      const [cfg, list] = await Promise.all([api.config(), api.listProjects()])
      setConfig(cfg)
      setSummaries(list)
      setOnline(true)
    } catch {
      setOnline(false)
    }
  }, [])

  useEffect(() => {
    refreshProjects()
  }, [refreshProjects])

  const loadLive = useCallback(async (id: string, runId: string | null = null) => {
    const [p, r] = await Promise.all([api.getProject(id, runId), api.reviews(id, runId)])
    setLive((m) => ({ ...m, [id]: p }))
    setLiveReviews((m) => ({ ...m, [id]: r }))
    return p
  }, [])

  useEffect(() => {
    if (online === false && isLive) {
      setProjectIdState(demoProjects[0].id)
      setNotice({ tone: 'error', text: 'The Meridian Intelligence backend is not reachable, so live projects are unavailable. Showing the demonstration project.' })
    }
  }, [online, isLive])

  // Load the active live project (and resume polling if an analysis is in flight).
  useEffect(() => {
    if (!isLive || online === false) return
    let cancelled = false
    setLoading(true)
    loadLive(projectId, viewRunId)
      .then((p) => {
        if (cancelled) return
        const lr = p.analysis?.latestRun
        setActiveRun(lr && (lr.status === 'queued' || lr.status === 'running') ? lr : null)
      })
      .catch((e) => {
        if (cancelled) return
        if (e instanceof ApiError && e.status === 404 && viewRunId) {
          view(null)
          setNotice({ tone: 'error', text: 'That saved analysis is no longer available. Showing the latest analysis of this project.' })
        } else if (e instanceof ApiError && e.status === 404) {
          setProjectIdState(demoProjects[0].id)
          setNotice({ tone: 'error', text: 'That project no longer exists. Showing the demonstration project.' })
        } else setNotice({ tone: 'error', text: message(e) })
      })
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [projectId, viewRunId, isLive, online, loadLive])

  // Poll a running analysis until it finishes.
  const pollRef = useRef<number>()
  useEffect(() => {
    if (!activeRun || (activeRun.status !== 'queued' && activeRun.status !== 'running')) return
    pollRef.current = window.setTimeout(async () => {
      try {
        const r = await api.getRun(activeRun.id)
        if (r.status === 'completed' || r.status === 'failed') {
          setActiveRun(null)
          view(null)
          await loadLive(r.projectId)
          refreshProjects()
          // The progress screen shows the outcome itself; elsewhere a notice says what happened.
          if (window.location.pathname === `/run/${r.id}`) return
          setNotice(
            r.status === 'completed' && r.outcome === 'incomplete'
              ? { tone: 'info', text: `${r.label} finished but is incomplete (${r.stage.replace(/^Incomplete: /, '')}). Verified results are saved; open the Command Center to resume the unfinished tasks.` }
              : r.status === 'completed'
              ? {
                  tone: 'success',
                  text: `${r.label} completed with ${r.modelLabel}${r.isMock ? ' (mock, no AI model called)' : ` · ${(r.usage.inputTokens + r.usage.cacheReadTokens + r.usage.cacheWriteTokens).toLocaleString()} input / ${r.usage.outputTokens.toLocaleString()} output tokens · ≈ $${r.usage.costUsd.toFixed(4)} (estimate from reported tokens)`}. Findings are unreviewed until an analyst verifies them.`,
                }
              : { tone: 'error', text: `${r.label} failed: ${r.error}` },
          )
        } else setActiveRun(r)
      } catch (e) {
        setNotice({ tone: 'error', text: message(e) })
        setActiveRun(null)
      }
    }, 1500)
    return () => window.clearTimeout(pollRef.current)
  }, [activeRun, loadLive, refreshProjects])

  const demoBase = demoProjects.find((p) => p.id === projectId) ?? demoProjects[0]
  const summary = summaries.find((s) => s.id === projectId)

  const project = useMemo<Project>(() => {
    if (isLive) return live[projectId] ?? emptyLive(summary, projectId)
    const qs = extraQuestions[demoBase.id]
    const base = { ...demoBase, mode: 'synthetic' as const }
    return qs ? { ...base, researchQuestions: [...base.researchQuestions, ...qs] } : base
  }, [isLive, live, projectId, summary, demoBase, extraQuestions])

  const projects = useMemo<ProjectEntry[]>(
    () => [
      ...summaries.map<ProjectEntry>((s) => ({
        id: s.id, name: s.name, shortName: s.shortName, code: s.code, status: s.status, mode: 'live', dueDate: '', sourceCount: s.sourceCount,
        findingCount: null, createdBy: s.createdBy, createdAt: s.createdAt, analyses: s.analyses,
        detail: `${s.code} · ${s.createdAt ? `created ${shortDate(s.createdAt)} · ` : ''}${s.sourceCount} sources · ${s.analyses != null ? `${s.analyses} ${s.analyses === 1 ? 'analysis' : 'analyses'}` : s.lastRun ? s.lastRun.label : 'not analysed'}`,
      })),
      ...demoProjects.map<ProjectEntry>((p) => ({
        id: p.id, name: p.name, shortName: p.shortName, code: p.code, status: p.status, mode: 'synthetic', dueDate: p.dueDate,
        sourceCount: p.sources.length, findingCount: p.findings.length, detail: `${p.sources.length} sources · ${p.findings.length} findings · synthetic`,
      })),
    ],
    [summaries],
  )

  const setProjectId = useCallback((id: string) => {
    setChosen(true)
    setActiveRun(null)
    view(null)
    setProjectIdState(id)
  }, [])

  const openDossier = useCallback(
    (id: string, runId: string | null) => {
      setChosen(true)
      setActiveRun(null)
      view(runId ? { projectId: id, runId } : null)
      setProjectIdState(id)
      // Always read the saved analysis afresh: a run that has just completed may not be loaded yet.
      if (!demoIds.has(id)) loadLive(id, runId).catch(() => undefined)
    },
    [loadLive],
  )

  const readOnly = isLive && !!viewRunId

  /** Every change goes to a project's latest analysis, so none is allowed while an earlier one of that project is open. */
  const writable = useCallback((pid: string) => {
    if (demoIds.has(pid) || viewingRef.current?.projectId !== pid) return
    setNotice({ tone: 'info', text: 'This is a saved earlier analysis and is read-only. Open the latest analysis of this project to make changes.' })
    throw new ReadOnlyError('read-only')
  }, [])

  const verification = useCallback(
    (findingId: string): VerificationRecord => {
      if (isLive) {
        const r = liveReviews[projectId]?.reviews[findingId]
        return r
          ? { status: r.status, note: r.note, by: r.by, updatedAt: isoLabel(r.updatedAt), carriedFrom: r.carriedFrom }
          : { status: 'pending', note: '', updatedAt: '', by: '' }
      }
      const rec = verificationMap[demoBase.id]?.[findingId]
      if (rec) return rec
      const f = demoBase.findings.find((x) => x.id === findingId)
      const status = f?.initialStatus ?? 'pending'
      return { status, note: '', updatedAt: status === 'pending' ? '' : '24 Oct, 15:20', by: status === 'pending' ? '' : 'L. Moreau' }
    },
    [isLive, liveReviews, projectId, verificationMap, demoBase],
  )

  const setVerification = useCallback(
    (findingId: string, status: VerificationStatus, note?: string) => {
      try {
        writable(projectId)
      } catch {
        return
      }
      if (isLive) {
        const pid = projectId
        const runId = liveReviews[pid]?.runId ?? undefined
        const prev = liveReviews[pid]?.reviews[findingId]
        const optimistic: ReviewRecord = { status, note: note ?? prev?.note ?? '', by: ANALYST, updatedAt: new Date().toISOString(), carriedFrom: null }
        setLiveReviews((m) => ({ ...m, [pid]: { runId: m[pid]?.runId ?? null, reviews: { ...m[pid]?.reviews, [findingId]: optimistic } } }))
        api.setReview(pid, findingId, { status, note, by: ANALYST, runId }).catch((e) => {
          setLiveReviews((m) => {
            const reviews = { ...m[pid]?.reviews }
            if (prev) reviews[findingId] = prev
            else delete reviews[findingId]
            return { ...m, [pid]: { runId: m[pid]?.runId ?? null, reviews } }
          })
          setNotice({ tone: 'error', text: `Review not saved: ${message(e)}` })
        })
        return
      }
      setVerificationMap((m) => {
        const prev = m[demoBase.id]?.[findingId]
        return {
          ...m,
          [demoBase.id]: { ...m[demoBase.id], [findingId]: { status, note: note ?? prev?.note ?? '', updatedAt: nowLabel(), by: ANALYST } },
        }
      })
    },
    [isLive, projectId, liveReviews, demoBase.id, writable],
  )

  const resetVerification = useCallback(() => {
    try {
      writable(projectId)
    } catch {
      return
    }
    if (isLive) {
      const pid = projectId
      api.resetReviews(pid).then(() => setLiveReviews((m) => ({ ...m, [pid]: { runId: m[pid]?.runId ?? null, reviews: {} } }))).catch((e) => setNotice({ tone: 'error', text: message(e) }))
      return
    }
    setVerificationMap((m) => ({ ...m, [demoBase.id]: {} }))
  }, [isLive, projectId, demoBase.id, writable])

  const applyLive = useCallback((p: Project) => setLive((m) => ({ ...m, [p.id]: p })), [])

  const guard = useCallback(
    async <T,>(fn: () => Promise<T>): Promise<T> => {
      try {
        return await fn()
      } catch (e) {
        setNotice({ tone: 'error', text: message(e) })
        throw e
      }
    },
    [],
  )
  const write = useCallback(
    async <T,>(pid: string, fn: () => Promise<T>): Promise<T> => {
      writable(pid)
      return guard(fn)
    },
    [writable, guard],
  )

  const addQuestion = useCallback(
    async (question: string) => {
      if (isLive) {
        applyLive(await write(projectId, () => api.addQuestion(projectId, question, ANALYST)))
        return
      }
      setExtraQuestions((m) => {
        const list = m[demoBase.id] ?? []
        const id = `RQ${demoBase.researchQuestions.length + list.length + 1}`
        return { ...m, [demoBase.id]: [...list, { id, question, owner: ANALYST, status: 'Open', findingIds: [] }] }
      })
    },
    [isLive, projectId, demoBase, applyLive, write],
  )

  const editQuestion = useCallback(async (qid: string, q: string) => applyLive(await write(projectId, () => api.editQuestion(projectId, qid, q))), [projectId, applyLive, write])
  const deleteQuestion = useCallback(async (qid: string) => applyLive(await write(projectId, () => api.deleteQuestion(projectId, qid))), [projectId, applyLive, write])

  const createProject = useCallback(
    async (body: NewProject) => {
      view(null) // a new project is never a read-only view
      const p = await guard(() => api.createProject({ owner: ANALYST, ...body }))
      applyLive(p)
      await refreshProjects()
      setActiveRun(null)
      setProjectIdState(p.id)
      return p.id
    },
    [applyLive, guard, refreshProjects],
  )

  const openForAnalysis = useCallback(
    async (id: string, question: string) => {
      setChosen(true)
      setActiveRun(null)
      view(null)
      setProjectIdState(id)
      const same = (q: { question: string }) => q.question.trim().toLowerCase() === question.trim().toLowerCase()
      const current = await guard(() => loadLive(id))
      const have = current.researchQuestions.find(same)
      if (have) return have.id
      const p = await guard(() => api.addQuestion(id, question, ANALYST))
      applyLive(p)
      return (p.researchQuestions.find(same) ?? p.researchQuestions[p.researchQuestions.length - 1]).id
    },
    [guard, loadLive, applyLive],
  )

  const updateProject = useCallback(
    async (patch: Partial<NewProject> & { status?: Project['status'] }) => {
      applyLive(await write(projectId, () => api.updateProject(projectId, patch)))
      refreshProjects()
    },
    [projectId, applyLive, write, refreshProjects],
  )

  const deleteProject = useCallback(async (id?: string) => {
    const target = id ?? projectId
    await write(target, () => api.deleteProject(target))
    if (target === projectId) setProjectIdState(demoProjects[0].id)
    await refreshProjects()
  }, [projectId, write, refreshProjects])

  const refresh = useCallback(async () => {
    if (isLive) await guard(() => loadLive(projectId, viewRunId))
  }, [isLive, projectId, viewRunId, loadLive, guard])

  const uploadSources = useCallback(
    async (files: File[], id: string = projectId) => {
      const res = await write(id, () => api.uploadSources(id, files))
      await loadLive(id)
      refreshProjects()
      return res
    },
    [projectId, write, loadLive, refreshProjects],
  )

  const removeSource = useCallback(
    async (sid: string) => {
      await write(projectId, () => api.deleteSource(projectId, sid))
      await loadLive(projectId)
      refreshProjects()
    },
    [projectId, write, loadLive, refreshProjects],
  )

  const updateSource = useCallback(
    async (sid: string, patch: Parameters<typeof api.updateSource>[2]) => {
      await write(projectId, () => api.updateSource(projectId, sid, patch))
      await loadLive(projectId)
    },
    [projectId, write, loadLive],
  )

  const setContradictionReview = useCallback(
    async (contradictionId: string, status: Contradiction['resolution'], note: string) => {
      try {
        writable(projectId)
      } catch {
        return false
      }
      try {
        await api.setContradictionReview(projectId, contradictionId, { status, note, by: ANALYST, runId: live[projectId]?.analysis?.run?.id })
        await loadLive(projectId)
        return true
      } catch (e) {
        setNotice({ tone: 'error', text: `Decision not saved: ${message(e)}` })
        return false
      }
    },
    [projectId, live, loadLive, writable],
  )

  const runAnalysis = useCallback(
    async (req: AnalysisRequest) => {
      writable(projectId)
      // A confirmed (or mock) start opens the processing screen at once; the server prepares the documents before it answers.
      // Other requests (re-use of an identical saved analysis, or a refusal asking for cost approval) are answered straight away.
      const watch = req.provider === 'mock' || req.confirmedMaxCostUsd !== undefined
      if (watch) {
        setLaunch({ projectId, question: req.question, sourceIds: req.sourceIds, provider: req.provider ?? 'anthropic', model: req.model, at: Date.now(), error: null })
        navigate('/run')
      }
      let res: { run: RunInfo; cached: boolean }
      const send = async () => {
        if (!req.workflow) return api.startAnalysis(projectId, req)
        // Modular workflow: a duplicate (same approval key) returns the run already started, never a second paid run.
        const r = await api.startWorkflow(projectId, {
          question: req.question, questionId: req.questionId ?? undefined, sourceIds: req.sourceIds, model: req.model, modules: req.workflow.modules,
          focus: req.workflow.focus, repair: req.workflow.repair,
          confirmedMaxCostUsd: req.confirmedMaxCostUsd ?? 0, idempotencyKey: req.workflow.idempotencyKey,
        })
        return { run: r.run, cached: false }
      }
      try {
        res = await (watch ? send() : guard(send))
      } catch (e) {
        if (watch) {
          setLaunch((l) => l && { ...l, error: { message: message(e), status: e instanceof ApiError ? e.status : null } })
          if (window.location.pathname !== '/run') setNotice({ tone: 'error', text: message(e) })
        }
        throw e
      }
      setLaunch(null)
      if (!res.cached) setActiveRun(res.run)
      const watching = window.location.pathname === '/run'
      if (res.cached && !watching) {
        setNotice({
          tone: 'info',
          text: `Nothing changed since ${res.run.label} (same question, sources and model). Showing the saved analysis from ${isoLabel(res.run.completedAt ?? res.run.startedAt)}; no new AI call was made.`,
        })
        if (!watch) navigate('/analysis')
      } else if (watching || !watch) navigate(`/run/${res.run.id}${res.cached ? '?reused=1' : ''}`, { replace: watching })
      await loadLive(projectId)
      return res
    },
    [projectId, writable, guard, loadLive, navigate],
  )

  const runSynthesis = useCallback(
    async (body: SynthesisOptions & { runIds: string[]; model?: string; confirmedMaxCostUsd: number; idempotencyKey: string; repair: boolean }) => {
      writable(projectId)
      // Grand Synthesis: one approval; the same key makes a repeated request return the run already started.
      const r = await api.startSynthesis(projectId, body)
      setActiveRun(r.run)
      navigate(`/run/${r.run.id}`)
      return r.run
    },
    [projectId, writable, navigate],
  )

  const resumeWorkflow = useCallback(
    async (runId: string, body: { includeUncertain: boolean; refresh: boolean; confirmedMaxCostUsd: number; idempotencyKey: string }) => {
      // A resume acts on the run itself (any project); the backend checks that it is resumable and within the cap.
      const r = await api.resumeWorkflow(runId, body)
      setActiveRun(r.run)
      navigate(`/run/${r.run.id}`)
      return r.run
    },
    [navigate],
  )

  const value: WorkspaceState = {
    projects,
    project,
    isLive,
    readOnly,
    loading,
    backend: { online, config },
    analyst: ANALYST,
    setProjectId,
    openDossier,
    verification,
    setVerification,
    resetVerification,
    setContradictionReview,
    addQuestion,
    editQuestion,
    deleteQuestion,
    createProject,
    openForAnalysis,
    updateProject,
    deleteProject,
    uploadSources,
    removeSource,
    updateSource,
    runAnalysis,
    runSynthesis,
    resumeWorkflow,
    activeRun,
    launch,
    refresh,
    refreshProjects,
    notice,
    setNotice,
  }

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useWorkspace() {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('useWorkspace must be used inside WorkspaceProvider')
  return ctx
}
