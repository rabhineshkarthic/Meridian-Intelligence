// Thin client for the Meridian Intelligence FastAPI backend. All AI calls happen server-side;
// the browser never sees the Anthropic API key.
import type { AnalysisScope, Project, RunInfo, Source, SynthesisInfo, VerificationStatus } from '@/data/types'

export class ApiError extends Error {
  constructor(public status: number, message: string, public accessExpired = false) {
    super(message)
  }
}

// Shared via a protected Cloudflare tunnel, the tunnel's own email check sits in front of Meridian Intelligence. When its session
// (at most 4 hours, reset whenever the tunnel restarts) is missing, GETs are redirected to Cloudflare's sign-in and other
// requests get a bare 401 that never reaches Meridian Intelligence. The app shows a guided screen for this instead of an error.
const ACCESS_EXPIRED = 'Your secure email check has timed out. Confirm your email again to continue.'
const accessExpired = () => {
  window.dispatchEvent(new Event('meridian:access-expired'))
  return new ApiError(401, ACCESS_EXPIRED, true)
}

/** True when the tunnel's email check (not Meridian Intelligence) is answering: an /api GET is redirected instead of served. */
async function behindExpiredAccessCheck(): Promise<boolean> {
  try {
    return (await fetch('/api/health', { redirect: 'manual', credentials: 'same-origin' })).type === 'opaqueredirect'
  } catch {
    return false
  }
}

// Friends mode: CSRF token for state-changing requests, held in memory only (the session itself is an HttpOnly cookie).
let csrfToken: string | null = null
export const setCsrfToken = (token: string | null) => {
  csrfToken = token
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  const method = (init?.method ?? 'GET').toUpperCase()
  const headers = new Headers(init?.headers)
  if (csrfToken && method !== 'GET' && method !== 'HEAD') headers.set('X-CSRF-Token', csrfToken)
  try {
    res = await fetch(`/api${path}`, { ...init, headers, credentials: 'same-origin' })
  } catch {
    // A GET redirected cross-site to the tunnel's sign-in page fails like a network error; tell the two apart.
    if (await behindExpiredAccessCheck()) throw accessExpired()
    throw new ApiError(0, 'Cannot reach the Meridian Intelligence backend. Start it with: cd backend && .venv/bin/uvicorn app.main:app --port 8000')
  }
  if (res.type === 'opaqueredirect') throw accessExpired() // only requested with redirect: 'manual'
  if (res.status === 204) return undefined as T
  const text = await res.text()
  let body: unknown = undefined
  try {
    body = text ? JSON.parse(text) : undefined
  } catch {
    /* non-JSON error page */
  }
  if (!res.ok) {
    if (res.status === 401 && body === undefined) throw accessExpired() // Meridian Intelligence's own 401s always carry JSON
    if (res.status === 401 && (body as { auth?: string } | undefined)?.auth === 'required') window.dispatchEvent(new Event('meridian:signed-out'))
    const detail = (body as { detail?: unknown } | undefined)?.detail
    const msg =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string; loc?: unknown[] }) => `${(d.loc ?? []).slice(1).join('.')}: ${d.msg}`).join('; ')
          : res.status === 502 || res.status === 504
            ? 'The Meridian Intelligence backend is not running.'
            : res.status === 530
              ? 'Meridian Intelligence is offline right now. The person who invited you may have stopped sharing it.'
              : `Request failed (${res.status})`
    throw new ApiError(res.status, msg)
  }
  return body as T
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
})

export interface ApiConfig {
  aiConfigured: boolean
  mockAllowed: boolean
  /** Shared, invite-only demo: fictional data, live AI analysis and uploads disabled by the backend. */
  demoMode?: boolean
  /** Invite-only friends mode: signed-in users, own projects, a per-user AI analysis allowance. */
  friendsMode?: boolean
  /** One shared team workspace: every member sees and works on every project. */
  teamWorkspace?: boolean
  /** Local development sandbox: offline mock provider only, never a paid request. */
  sandbox?: boolean
  defaultModel: string
  effort: string
  models: {
    id: string
    label: string
    inputPerMTok: number
    outputPerMTok: number
    note: string
    longContextThreshold: number | null
    longInputPerMTok: number | null
    longOutputPerMTok: number | null
  }[]
  budget: { budgetUsd: number; overallBudgetUsd?: number; maxCostPerAnalysisUsd: number; maxInputTokens: number; maxOutputTokens: number; retries: number; promptCache: boolean }
  limits: { maxFileMb: number; maxSources: number; maxAnalysisChars: number; maxProjectWords?: number; accept: string[] }
  promptVersion: string
  /** single = one request; staged = three; workflow = planned modular tasks with checkpoints and resume. */
  analysisMode?: 'single' | 'staged' | 'workflow'
}

/** The workflow plan shown before approval. Built locally by the backend: nothing is sent to Anthropic. */
export interface WorkflowPlan {
  question: string
  modules: {
    key: string
    label: string
    paid: boolean
    status: 'planned' | 'insufficient' | 'not_applicable' | 'excluded' | 'not_selected'
    /** Focused analyses: a disclosed supporting task (not one of the selected areas), and the area a module belongs to. */
    supporting?: boolean
    focusArea?: string | null
    reasons: string[]
    coverage: { passages?: number; documents: number; independentSources: number; documentIds?: string[]; sourceGroups?: { label: string; sourceIds: string[] }[] } | null
    tasks: string[]
  }[]
  tasks: { key: string; module: string; kind: string; label: string; estPromptTokens: number; maxOutputTokens: number; estMaxCostUsd: number; dynamic: string; params: { documentIds?: string[] } }[]
  requests: number
  maxCostUsd: number
  perAnalysisCapUsd: number
  remainingBudgetUsd: number
  withinCap: boolean
  withinBudget: boolean
  warnings: string[]
  documents: number
  independentSources: number
  modelLabel: string
  method: string
  sourceIds?: string[]
  /** Focused analyses: the selected areas and those not assessed, and what the analysis delivers. */
  focus?: AnalysisScope | null
  deliverables?: string[] | null
  /** Optional repair (opt-in): the maximum if each task that falls short may be sent once more within the approval. */
  repairMaxCostUsd?: number
  repairAvailable?: boolean
  repairNote?: string
  /** Grand Synthesis plans only. */
  synthesis?: SynthesisInfo
  importedFindings?: number
  runIds?: string[]
}

/** Grand Synthesis options: the overall research question and an exact number of prioritised recommendations. */
export interface SynthesisOptions {
  question?: string
  recommendations?: number
}

/** Projects whose name matches (the analyst can open them), with their analyses, and existing consolidated workspaces. */
export interface MatchingProjects {
  name: string
  subject: string
  projects: { projectId: string; name: string; code: string; createdAt: string; createdBy: string; analyses: SynthesisCandidate[] }[]
  workspaces: { projectId: string; name: string; code: string; createdAt: string }[]
}

/** Free compatibility, document and citation check before a consolidated workspace is created. */
export interface WorkspacePreview {
  analyses: { runId: string; label: string; projectId: string; projectCode: string; projectName: string; question: string; focus: string[]; completedAt: string | null; citations: number }[]
  documents: { title: string; filename: string; sha256: string; from: { projectId: string; code: string; documentId: string }[] }[]
  documentReferences: number
  duplicateDocuments: number
  citations: number
  focusCovered: string[]
  subject: string
  blockers: string[]
  warnings: string[]
  ready: boolean
}

/** Grand Synthesis: the project's analyses and whether each can be combined. */
export interface SynthesisCandidate {
  runId: string
  label: string
  question: string
  completedAt: string | null
  status: string
  outcome: string | null
  kind: 'workflow' | 'single-pass' | 'synthesis'
  focus: string[]
  legacy: boolean
  findings: number
  competitors: number
  incompleteModules: string[]
  aiLimitations: string
  eligible: boolean
  reason: string
  selectedByDefault: boolean
  note: string
  /** The project the analysis is saved in; linked = an analysis of another project linked to this consolidated workspace. */
  projectId?: string
  projectCode?: string
  projectName?: string
  linked?: boolean
}

export interface WorkflowTask {
  key: string
  module: string
  kind: string
  label: string
  status: 'queued' | 'counting' | 'sending' | 'completed' | 'partial' | 'failed' | 'uncertain' | 'skipped' | 'budget' | 'insufficient' | 'not_applicable' | 'planned'
  note: string
  attempts: number
  estimatedMaxUsd: number
  maxCostUsd: number | null
  costUsd: number
  countedAtMax: boolean
  promptTokens: number | null
  inputTokens: number
  outputTokens: number
  problems: string[]
  counts: Record<string, number>
  dynamic: string
  documents: string[]
  companies: string[]
}

export interface WorkflowDetail {
  runId: string
  status: string
  stage: string
  outcome: 'complete' | 'incomplete' | null
  modules: import('@/data/types').WorkflowModule[]
  tasks: WorkflowTask[]
  approvals: { id: string; kind: 'start' | 'resume'; approved_usd: number; status: string; settled_usd: number | null; created_at: string }[]
  runSpentUsd: number
  perAnalysisCapUsd: number
  costUsd: number
}

export interface ResumePlan {
  runId: string
  tasks: { key: string; label: string; module: string; status: string; reason: string; maxCostUsd: number }[]
  requests: number
  maxCostUsd: number
  runSpentUsd: number
  perAnalysisCapUsd: number
  capRoomUsd: number
  remainingBudgetUsd: number
  withinCap: boolean
  uncertainTasks: string[]
  uncertainLabels?: string[]
  /** Tasks not offered because they need a task whose billing is uncertain (and not included). */
  waiting?: { key: string; label: string; reason: string }[]
  includeUncertain: boolean
  refresh: boolean
  note: string
}

export interface ProjectSummary {
  id: string
  name: string
  shortName: string
  code: string
  status: Project['status']
  objective: string
  updated: string
  sourceCount: number
  lastRun: RunInfo | null
  /** Team workspace: the member who created the project. */
  createdBy?: string
  /** ISO creation time: tells apart projects that share a name. */
  createdAt?: string
  /** Completed analyses saved in the project (Grand Synthesis runs included). */
  analyses?: number
}

export interface ReviewRecord {
  status: VerificationStatus
  note: string
  by: string
  updatedAt: string
  carriedFrom: string | null
}

export interface SourceDetail extends Source {
  passages: { id: string; seq: number; page: number | null; section: string | null; location: string; text: string }[]
}

export interface NewProject {
  name: string
  shortName?: string
  client?: string
  objective?: string
  owner?: string
  scope?: string[]
  dueDate?: string
  question?: string
  /** Set only after the analyst confirms that a separate project with an existing name is intended (else 409). */
  allowDuplicateName?: boolean
}

export interface AnalysisRequest {
  question: string
  questionId?: string | null
  sourceIds: string[]
  model?: string
  provider?: 'anthropic' | 'mock'
  force?: boolean
  /** The maximum cost the analyst confirmed. Required for live runs. */
  confirmedMaxCostUsd?: number
  allowLongContext?: boolean
  /** Modular workflow: the modules the analyst approved and a key that makes a repeated request harmless. */
  workflow?: { modules?: string[]; focus?: string[]; repair?: boolean; idempotencyKey: string }
}

/** Conservative local estimate from the backend. Nothing is sent to Anthropic to produce it. */
export interface CostEstimate {
  model: string
  modelLabel: string
  method: string
  methodNote: string
  promptTokens: number
  maxOutputTokens: number
  longContext: boolean
  inputRate: number
  outputRate: number
  attempts: number
  inputCostUsd: number
  maxCostUsd: number
  longContextThreshold: number | null
  maxInputTokens: number
  exceedsInputLimit: boolean
  perAnalysisCapUsd: number
  withinPerAnalysisCap: boolean
  remainingBudgetUsd: number
  withinBudget: boolean
  cached: boolean
  duplicatePassages: number
  perSource: { id: string; title: string; chars: number; tokensEstimate: number }[]
  warnings: string[]
  reduction: string[]
  promptCache: boolean
  retries: number
  /** complete = every passage is sent; focused = a disclosed, relevance-selected part of a large collection. */
  mode?: 'complete' | 'focused'
  coverage?: Coverage | null
  teamRemainingUsd?: number | null
  overallRemainingUsd?: number | null
  rates?: { inputPerMTok: number; outputPerMTok: number; longContextThreshold: number | null }
  /** Staged analysis: one request per stage, each with its own maximum. */
  analysisMode?: 'single' | 'staged'
  stages?: { key: string; label: string; promptTokens: number; maxOutputTokens: number; maxCostUsd: number; longContext: boolean }[]
}

/** What the model read versus what the selected documents contain. */
export interface Coverage {
  mode: 'complete' | 'focused'
  documents: number
  documentsRepresented: number
  passagesTotal: number
  passagesSelected: number
  wordsTotal: number
  wordsSelected: number
  charsTotal: number
  percentWords: number
  perDocument: { id: string; title: string; passagesTotal: number; passagesSelected: number; wordsTotal: number; wordsSelected: number; charsTotal: number; matchingPassages: number | null }[]
}

export interface UsageEntry {
  id: string
  runId: string | null
  projectId: string | null
  model: string
  status: 'reserved' | 'recorded' | 'unverified' | 'released'
  reservedUsd: number
  amountUsd: number
  inputTokens: number
  outputTokens: number
  longContext: boolean
  note: string
  at: string
}

export interface UsageSummary {
  model: string
  modelLabel: string
  budgetUsd: number
  recordedUsd: number
  reservedUsd: number
  unverifiedUsd: number
  remainingUsd: number
  maxCostPerAnalysisUsd: number
  completedLiveAnalyses: number
  billedRequests: number
  tokens: { input: number; output: number; cacheRead: number; cacheWrite: number }
  latest: { runId: string; costUsd: number; inputTokens: number; outputTokens: number; at: string; longContext: boolean } | null
  entries: UsageEntry[]
  basis: string
  safeguard: string
}

export interface EvaluationRecord {
  id: string
  runId: string | null
  label: string
  createdAt: string
  manualBaselineMin: number | null
  setupMin: number | null
  aiProcessingS: number | null
  verificationMin: number | null
  correctionMin: number | null
  citationsChecked: number | null
  citationsIncorrect: number | null
  notes: string
  assistedTotalMin: number | null
  reductionPct: number | null
  complete: boolean
}

export interface EvaluationState {
  hypothesisPct: number
  records: EvaluationRecord[]
  measured: {
    runId: string | null
    runLabel?: string
    provider?: string
    model?: string
    aiProcessingS?: number
    verificationS?: number
    correctionS?: number
    setupS?: number
    costUsd?: number
    inputTokens?: number
    outputTokens?: number
    findings?: number
    reviews?: { verified: number; flagged: number; rejected: number }
    citations?: RunInfo['citations']
  }
}

export interface AuthState {
  mode: 'local' | 'demo' | 'friends'
  authenticated: boolean
  user: { email: string; name: string; isAdmin?: boolean; team?: boolean } | null
  csrf?: string
  /** Friends mode with email sign-in: a personal link starts a sign-in that a 6-digit emailed code completes. */
  signIn?: 'email'
  pending?: PendingSignIn | null
}

/** A sign-in started from a personal link in this browser. The address is masked; the code is never sent to the page. */
export interface PendingSignIn {
  email: string
  codeSent: boolean
  codeExpiresAt: string | null
  attemptsLeft: number
  resendInSeconds: number
}

/** Friends mode: the signed-in person's analysis allowance and spending (estimates from Anthropic-reported tokens). */
export interface Allowance {
  /** null: no limit on the number of analyses (spending limits still apply). */
  limit: number | null
  unlimited?: boolean
  consumed: number
  inProgress: number
  refunded: number
  remaining: number | null
  spentUsd: number
  sharedBudgetUsd: number
  sharedRemainingUsd: number
  maxCostPerAnalysisUsd: number
  model: string
  history: { runId: string; label: string | null; project: string | null; status: 'reserved' | 'consumed' | 'refunded'; note: string; costUsd: number | null; inputTokens: number; outputTokens: number; at: string }[]
}

export const api = {
  authMe: () => request<AuthState>('/auth/me', { redirect: 'manual' }),
  redeem: (code: string) => request<AuthState>('/auth/redeem', json('POST', { code })),
  sendCode: () => request<{ pending: PendingSignIn }>('/auth/send-code', { method: 'POST' }),
  verifyCode: (code: string) => request<AuthState>('/auth/verify', json('POST', { code })),
  logout: () => request<unknown>('/auth/logout', { method: 'POST' }),
  allowance: () => request<Allowance>('/me/allowance'),
  config: () => request<ApiConfig>('/config'),
  checkAi: () => request<{ ok: boolean; models: Record<string, boolean> }>('/ai/check', { method: 'POST' }),
  listProjects: () => request<ProjectSummary[]>('/projects'),
  /** runId opens an earlier completed analysis of the project (read-only history); omitted = the latest. */
  getProject: (id: string, runId?: string | null) => request<Project>(`/projects/${id}${runId ? `?run=${encodeURIComponent(runId)}` : ''}`),
  createProject: (body: NewProject) => request<Project>('/projects', json('POST', body)),
  updateProject: (id: string, body: Partial<NewProject> & { status?: Project['status'] }) => request<Project>(`/projects/${id}`, json('PATCH', body)),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: 'DELETE' }),
  addQuestion: (id: string, question: string, owner: string) => request<Project>(`/projects/${id}/questions`, json('POST', { question, owner })),
  editQuestion: (id: string, qid: string, question: string) => request<Project>(`/projects/${id}/questions/${qid}`, json('PATCH', { question })),
  deleteQuestion: (id: string, qid: string) => request<Project>(`/projects/${id}/questions/${qid}`, { method: 'DELETE' }),
  /** One file per request: large research reports stay within the tunnel's per-request size and time limits. */
  uploadSources: async (id: string, files: File[]) => {
    const out: { accepted: Source[]; rejected: { filename: string; error: string }[] } = { accepted: [], rejected: [] }
    for (const f of files) {
      const fd = new FormData()
      fd.append('files', f, f.name)
      try {
        const r = await request<typeof out>(`/projects/${id}/sources`, { method: 'POST', body: fd })
        out.accepted.push(...r.accepted)
        out.rejected.push(...r.rejected)
      } catch (e) {
        if (e instanceof ApiError && (e.accessExpired || e.status === 401 || e.status === 403)) throw e
        out.rejected.push({ filename: f.name, error: e instanceof Error ? e.message : String(e) })
      }
    }
    return out
  },
  getSource: (id: string, sid: string) => request<SourceDetail>(`/projects/${id}/sources/${sid}`),
  updateSource: (id: string, sid: string, body: Partial<Pick<Source, 'title' | 'publisher' | 'type' | 'reliability' | 'region' | 'origin'>> & { date?: string }) =>
    request<Source>(`/projects/${id}/sources/${sid}`, json('PATCH', body)),
  deleteSource: (id: string, sid: string) => request<void>(`/projects/${id}/sources/${sid}`, { method: 'DELETE' }),
  startAnalysis: (id: string, body: AnalysisRequest) => request<{ run: RunInfo; cached: boolean }>(`/projects/${id}/analysis`, json('POST', body)),
  estimate: (id: string, body: { question: string; sourceIds: string[]; model?: string }) =>
    request<CostEstimate>(`/projects/${id}/analysis/estimate`, json('POST', body)),
  usage: () => request<UsageSummary>('/usage'),
  synthesisCandidates: (id: string) =>
    request<{ analyses: SynthesisCandidate[]; focusAreas: { key: string; label: string }[]; workspace?: boolean }>(`/projects/${id}/synthesis/candidates`),
  synthesisPlan: (id: string, body: SynthesisOptions & { runIds: string[]; model?: string }) => request<WorkflowPlan>(`/projects/${id}/synthesis/plan`, json('POST', body)),
  synthesisMatching: (id: string) => request<MatchingProjects>(`/projects/${id}/synthesis/matching`),
  workspacePreview: (id: string, body: { runIds: string[]; confirmSubject: boolean }) =>
    request<WorkspacePreview>(`/projects/${id}/synthesis/workspace/preview`, json('POST', body)),
  createWorkspace: (id: string, body: { runIds: string[]; confirmSubject: boolean }) =>
    request<{ projectId: string; name: string; documents: number; analyses: string[]; citations: number; warnings: string[] }>(`/projects/${id}/synthesis/workspace`, json('POST', body)),
  startSynthesis: (id: string, body: SynthesisOptions & { runIds: string[]; model?: string; confirmedMaxCostUsd: number; idempotencyKey: string; repair: boolean }) =>
    request<{ run: RunInfo; duplicate: boolean }>(`/projects/${id}/synthesis`, json('POST', body)),
  workflowPlan: (id: string, body: { question: string; sourceIds: string[]; model?: string; modules?: string[]; focus?: string[] }) =>
    request<WorkflowPlan>(`/projects/${id}/workflow/plan`, json('POST', body)),
  startWorkflow: (id: string, body: { question: string; questionId?: string; sourceIds: string[]; model?: string; modules?: string[]; focus?: string[]; repair?: boolean; confirmedMaxCostUsd: number; idempotencyKey: string }) =>
    request<{ run: RunInfo; duplicate: boolean }>(`/projects/${id}/workflow`, json('POST', body)),
  workflow: (runId: string) => request<WorkflowDetail>(`/runs/${runId}/workflow`),
  resumePlan: (runId: string, body: { includeUncertain: boolean; refresh: boolean }) => request<ResumePlan>(`/runs/${runId}/workflow/resume-plan`, json('POST', body)),
  resumeWorkflow: (runId: string, body: { includeUncertain: boolean; refresh: boolean; confirmedMaxCostUsd: number; idempotencyKey: string }) =>
    request<{ run: RunInfo; duplicate: boolean }>(`/runs/${runId}/workflow/resume`, json('POST', body)),
  getRun: (runId: string) => request<RunInfo>(`/runs/${runId}`),
  listRuns: (id: string) => request<RunInfo[]>(`/projects/${id}/runs`),
  reviews: (id: string, runId?: string | null) =>
    request<{ runId: string | null; reviews: Record<string, ReviewRecord> }>(`/projects/${id}/reviews${runId ? `?run=${encodeURIComponent(runId)}` : ''}`),
  setReview: (id: string, findingId: string, body: { status: VerificationStatus; note?: string; by: string; runId?: string }) =>
    request<ReviewRecord & { runId: string }>(`/projects/${id}/reviews/${findingId}`, json('PUT', body)),
  setContradictionReview: (id: string, contradictionId: string, body: { status: string; note: string; by: string; runId?: string }) =>
    request<{ runId: string; status: string; note: string; by: string; updatedAt: string }>(`/projects/${id}/contradiction-reviews/${contradictionId}`, json('PUT', body)),
  resetReviews: (id: string) => request<unknown>(`/projects/${id}/reviews`, { method: 'DELETE' }),
  recordTiming: (id: string, phase: 'setup' | 'verification' | 'correction', seconds: number) =>
    request<unknown>(`/projects/${id}/timings`, { ...json('POST', { phase, seconds }), keepalive: true }),
  evaluation: (id: string) => request<EvaluationState>(`/projects/${id}/evaluation`),
  addEvaluation: (id: string, body: Partial<EvaluationRecord>) => request<EvaluationRecord>(`/projects/${id}/evaluation`, json('POST', body)),
  deleteEvaluation: (id: string, evalId: string) => request<void>(`/projects/${id}/evaluation/${evalId}`, { method: 'DELETE' }),
}
