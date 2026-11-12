// Domain model for the intelligence platform.
// The FastAPI backend (backend/app/view.py) returns live projects in this same shape.

export type Level = 'High' | 'Medium' | 'Low'
/** Uploaded sources start unrated until the analyst assesses them. */
export type Reliability = Level | 'Unrated'

export type SourceType =
  | 'Document'
  | 'Analyst report'
  | 'News'
  | 'Earnings call'
  | 'Regulatory'
  | 'Patent digest'
  | 'Press release'
  | 'Interview'
  | 'Dataset'
  | 'Investor deck'

export type SourceStatus = 'Processed' | 'Processing' | 'Queued' | 'Partial' | 'Unreadable'

export interface Excerpt {
  id: string
  sourceId: string
  location: string
  text: string
  /** Substring of `text` that the synthesis engine anchored to. */
  highlight?: string
  /** Live analysis: extracted passage the quotation was verified against. */
  passageId?: string
  /** Live analysis: how the quotation matched the source text. */
  match?: 'exact' | 'normalised' | 'relocated'
}

export interface Source {
  id: string
  /** Live projects: one of MarketRadar's bundled synthetic sample documents. */
  synthetic?: boolean
  title: string
  publisher: string
  type: SourceType
  date: string
  added: string
  reliability: Reliability
  region: string
  pages: number
  status: SourceStatus
  entities: string[]
  summary: string
  excerpts: Excerpt[]
  // Uploaded documents only
  filename?: string
  kind?: 'pdf' | 'docx' | 'txt' | 'md'
  warnings?: string[]
  passageCount?: number
  charCount?: number
  /** Extracted words (whitespace-separated) across the source's citable passages. */
  wordCount?: number | null
  rawDate?: string
}

export type FindingCategory =
  | 'Market'
  | 'Pricing'
  | 'Technology'
  | 'Regulation'
  | 'Supply chain'
  | 'Consumer'
  | 'Business model'

export type Stance = 'supports' | 'contradicts' | 'context'

export type VerificationStatus = 'pending' | 'verified' | 'flagged' | 'rejected'

export interface EvidenceLink {
  excerptId: string
  stance: Stance
}

export interface Finding {
  id: string
  title: string
  statement: string
  category: FindingCategory
  confidence: Level
  /** Synthetic demo only. Live findings carry no numeric score. */
  confidenceScore?: number
  impact: Level
  companies: string[]
  evidence: EvidenceLink[]
  rationale: string
  initialStatus: VerificationStatus
  isNew?: boolean
  /** Live analysis: result of checking citations against source text. */
  evidenceStatus?: EvidenceStatus
  rejectedCitations?: number
}

export type EvidenceStatus = 'validated' | 'partial' | 'insufficient'

export type TrendDirection = 'Accelerating' | 'Emerging' | 'Stabilising' | 'Fading'

export interface Trend {
  id: string
  title: string
  description: string
  direction: TrendDirection
  sourceIds: string[]
  horizon: string
  evidence?: string[]
}

export interface Connection {
  id: string
  title: string
  from: { label: string; sourceId: string; excerptId?: string }
  to: { label: string; sourceId: string; excerptId?: string }
  relation: string
  description: string
  strength: Level
}

export interface Contradiction {
  id: string
  title: string
  claimA: { text: string; excerptId: string }
  claimB: { text: string; excerptId: string }
  severity: Level
  assessment: string
  /** Live analysis: date, geography and definition of each claim. */
  scopeCheck?: string
  /** Live analysis: "unclear" = comparability could not be established; shown for analyst review. */
  comparability?: 'comparable' | 'unclear'
  resolution: 'Unresolved' | 'Under review' | 'Explained'
  /** Live projects: the analyst's saved decision (separate from the AI assessment). */
  review?: ContradictionReview | null
}

export interface ContradictionReview {
  status: Contradiction['resolution']
  note: string
  by: string
  updatedAt: string
  /** Run label the decision was carried from, when the same two quotations recur in a later run. */
  carriedFrom: string | null
}

export interface Implication {
  id: string
  title: string
  description: string
  horizon: 'Near term' | 'Mid term' | 'Long term'
  /** Business label, e.g. "Product strategy". */
  label: string
  findingIds: string[]
}

export interface OpenQuestion {
  id: string
  question: string
  why: string
  suggestedSources: string
  priority: Level
}

export interface Competitor {
  id: string
  name: string
  hq: string
  segment: string
  summary: string
  momentum?: 'up' | 'flat' | 'down'
  /** Analyst-coded qualitative placement (0–100) on the positioning map. Synthetic demo only. */
  x?: number
  y?: number
  evidence?: string[]
}

export interface MatrixCell {
  /** Analyst-coded relative position: 4–5 advantage, 3 parity, 1–2 gap. Displayed qualitatively only. */
  score: 1 | 2 | 3 | 4 | 5
  label: string
  signal: string
  sourceIds: string[]
  trend?: 'up' | 'flat' | 'down'
  evidence?: string[]
}

export interface ResearchQuestion {
  id: string
  question: string
  owner: string
  status: 'Open' | 'In synthesis' | 'Answered'
  findingIds: string[]
}

export interface Project {
  id: string
  /** 'live' = backed by the API; absent = synthetic demonstration dataset. */
  mode?: 'synthetic' | 'live'
  code: string
  name: string
  shortName: string
  client: string
  objective: string
  status: 'Active' | 'In review' | 'Draft'
  updated: string
  owner: string
  team: string[]
  scope: string[]
  dueDate: string
  synthesisRun: { id: string; completed: string; duration: string; model: string; coverage: number }
  researchQuestions: ResearchQuestion[]
  sources: Source[]
  findings: Finding[]
  trends: Trend[]
  connections: Connection[]
  contradictions: Contradiction[]
  implications: Implication[]
  openQuestions: OpenQuestion[]
  competitors: Competitor[]
  themes: string[]
  matrix: Record<string, Record<string, MatrixCell>>
  axes?: { x: string; y: string }
  /** One-sentence AI-generated executive takeaway for the Command Center. */
  takeaway: string
  /** Short AI-generated comparative insights for the landscape. */
  landscapeInsights: string[]
  executiveSummary: string
  recommendations: string[]
  analysis?: AnalysisInfo
}

export interface RunUsage {
  inputTokens: number
  outputTokens: number
  cacheReadTokens: number
  cacheWriteTokens: number
  /** Calculated by MarketRadar from Anthropic-reported token counts at list prices; an estimate, not an invoice. */
  costUsd: number
  servedBy: string | null
  /** Maximum possible cost reserved against the local budget before the request. */
  maxCostUsd?: number | null
  estimatedInputTokens?: number | null
  /** Exact prompt size from Anthropic's token-counting endpoint. */
  countedInputTokens?: number | null
  longContext?: boolean
  costBasis?: string
}

export interface RunBilling {
  /** reserved: approved maximum held while running · recorded: from Anthropic-reported tokens · unverified: no usage returned, counted at the reserved maximum · released: not billed */
  status: 'reserved' | 'recorded' | 'unverified' | 'released'
  reservedUsd: number
  amountUsd: number
  inputTokens: number
  outputTokens: number
  note: string
}

export interface RunInfo {
  id: string
  rawSaved?: boolean
  promptVersion?: string
  schemaHash?: string | null
  /** Label of the run whose saved response this run re-checked locally (no AI call). */
  revalidatedFrom?: string | null
  label: string
  projectId: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  stage: string
  provider: 'anthropic' | 'mock'
  isMock: boolean
  model: string
  modelLabel: string
  effort: string
  question: string
  questionId: string | null
  sourceIds: string[]
  startedAt: string
  completedAt: string | null
  durationMs: number | null
  usage: RunUsage
  error: string | null
  errorKind: string | null
  /** valid = matched citation occurrences; uniquePassages = distinct source passages those citations quote. */
  citations: { total: number; valid: number; rejected: number; exact: number; normalised: number; relocated: number; uniquePassages?: number; uniqueQuotations?: number } | null
  /** Share of the selected documents the model read (focused runs send a relevance-selected part). Older runs: null. */
  coverage?: import('@/lib/api').Coverage | null
  /** This run's spending-ledger entry (single-run reads only). The only source for what a run was charged. */
  billing?: RunBilling | null
  /** Team workspace: the member who launched this paid run. */
  startedBy?: string | null
}

export interface AnalysisInfo {
  state: 'none' | 'queued' | 'running' | 'failed' | 'complete'
  run: RunInfo | null
  /** True when `run` is an earlier completed run opened from the Intelligence Library (read-only). */
  historical?: boolean
  latestRun: RunInfo | null
  question: string
  stale: string[]
  /** IDs of sources that are MarketRadar's bundled synthetic sample documents. */
  syntheticSources?: string[]
  validation: {
    citations: RunInfo['citations']
    rejected: { ownerKind: string; ownerId: string; passageId: string; quote: string; reason: string }[]
    dropped: { kind: string; title: string; reason: string }[]
    insufficientFindings: string[]
  } | null
}
