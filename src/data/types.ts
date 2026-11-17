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
  /** Live projects: one of Meridian Intelligence's bundled synthetic sample documents. */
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
  /** Live: geographic scope from the analyst-set region (US, Global, Company-wide, Other country); null when not determinable. */
  scope?: Scope | null
  /** Underlying organisation or dataset, when it differs from the publisher (analyst-set). */
  origin?: string
  /** The organisation this document's evidence comes from, for counting independent sources. */
  independenceGroup?: string | null
}

export type Scope = 'US' | 'Global' | 'Company-wide' | 'Other country'

/** Where a finding's verified supporting evidence comes from (computed from its documents' scope, never stored). */
export interface EvidenceScope {
  scope: 'US' | 'Non-US' | 'Mixed' | null
  label: string
}

export type FindingCategory =
  | 'Market'
  | 'Pricing'
  | 'Technology'
  | 'Regulation'
  | 'Supply chain'
  | 'Consumer'
  | 'Business model'
  | 'Risk'
  | 'Product'
  | 'Strategy'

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
  /** Live: scope of the verified supporting documents. */
  evidenceScope?: EvidenceScope
  /** Live, staged analysis: the geography the model stated for the finding. */
  declaredScope?: string | null
  /** Live: figures in the statement that none of the finding's own cited passages contain. */
  unsupportedFigures?: string[]
  /** Live: documents cited only as context that are not US-specific. */
  nonUsContext?: string[]
  /** Live: supporting documents versus the independent organisations behind them. */
  independence?: Independence
  /** Workflow runs: the module that produced the finding, its period, deterministic checks and related claims. */
  module?: string
  /** Grand Synthesis: the earlier analyses (A1, A2…) and their finding IDs this finding comes from. */
  origins?: { alias: string; runId: string; runLabel: string; findingId: string }[]
  period?: string
  checks?: { kind: string; text: string }[]
  relatedTo?: string[]
  /** Quotation matching only: how many cited quotations were found in the source text (not proof the claim is true). */
  citationCheck?: { total: number; exact: number; supporting: number }
  /** Workflow runs: whether the claim reports a historical figure, a forecast or an estimate, and what is counted. */
  nature?: string
  definition?: string
}

export interface Independence {
  documents: number
  independent: number
  groups: { label: string; sourceIds: string[] }[]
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
  comparability?: 'comparable' | 'unclear' | 'not_comparable'
  /** Workflow runs: what kind of disagreement this is (a genuine contradiction, a revision of an earlier figure, or a
   *  difference of definition, period or geography that is not a contradiction). */
  category?: 'contradiction' | 'revision' | 'definition' | 'period' | 'geography'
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
  /** Workflow runs: the company's role (direct competitor, supplier...) and how it was determined. */
  role?: string
  roleLabel?: string
  roleBasis?: string
  /** Workflow runs: verified profile statements (products, pricing position, strategy, strengths, weaknesses...). */
  profile?: CompetitorProfileItem[]
}

export interface CompetitorProfileItem {
  dimension: string
  text: string
  evidence: string[]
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
  /** Staged analysis: recommendations with the verified findings they rest on. */
  recommendationDetails?: RecommendationDetail[]
  analysis?: AnalysisInfo
  /** Workflow runs only: like-for-like benchmark, module checklist, evidence gaps and the synthesis subset. */
  benchmark?: Benchmark | null
  insightDetails?: { title: string; text: string; cells: string[]; group: string }[]
  evidenceGaps?: { module: string; text: string }[]
  aiLimitations?: string
  priorityFindings?: string[]
  workflow?: WorkflowSummary | null
  synthesisThemes?: SynthesisTheme[] | null
  systemNotes?: { at: string; text: string; changes: string[]; state?: 'current' | 'resolved' }[]
  /** Workflow runs: revised figures and differences of definition, period or geography (not contradictions). */
  sourceDifferences?: Contradiction[]
  /** Corrections shown beside the statements they correct; the saved AI output is never edited. */
  corrections?: Correction[]
  /** Documents uploaded, indexed, selected, sent to the AI and cited by verified evidence. */
  documentCoverage?: DocumentCoverage | null
  /** How analyst decisions on this run were recorded (count, time span, notes); flags approvals made in rapid succession. */
  reviewPace?: { decisions: number; approved: number; withNotes: number; spanSeconds: number; medianGapSeconds: number | null; rapid: boolean; note: string } | null
}

export interface Correction {
  id: string
  kind: 'system' | 'analyst'
  target: string
  targetId?: string | null
  status: 'active' | 'resolved'
  statement: string
  text: string
  author: string
  at: string | null
  resolvedAt?: string | null
  resolution?: string
}

export interface DocumentCoverage {
  uploaded: number
  indexed: number
  selected: number
  sentToAi: number
  cited: number
  passagesIndexed: number
  passagesSent: number
  notSent: { sourceId: string; title: string }[]
  sentNotCited: { sourceId: string; title: string; passagesSent: number }[]
  unusedRelevant: { sourceId: string; title: string; module?: string; reason?: string }[]
  perSource: Record<string, { sent: number; cited: number; indexed: number }>
}

export type ModuleStatus = 'verified' | 'limited' | 'incomplete' | 'insufficient' | 'failed' | 'not_started' | 'not_applicable' | 'not_selected'

export interface WorkflowModule {
  key: string
  label: string
  status: ModuleStatus
  statusLabel: string
  notes: string[]
  counts: Record<string, number>
  tasks: string[]
  resumable: boolean
}

export interface WorkflowSummary {
  modules: WorkflowModule[]
  outcome: 'complete' | 'incomplete'
  incompleteModules: string[]
  /** The focus areas this analysis assessed and those it did not (null: made before focus areas existed). */
  scope?: AnalysisScope | null
  /** Grand Synthesis only: the earlier analyses it combined. */
  synthesis?: SynthesisInfo | null
}

export interface AnalysisScope {
  selected: { key: string; label: string; purpose: string }[]
  notSelected: { key: string; label: string }[]
}

export interface SynthesisSource {
  alias: string
  runId: string
  runLabel: string
  question: string
  completedAt: string
  focus: string[]
  outcome: string | null
  limitations: string
  findings: number
}

export interface SynthesisInfo {
  sources: SynthesisSource[]
  duplicatesMerged: number
  importedFindings: number
  coveredFocus: string[]
  warnings: string[]
}

/** Grand Synthesis: a connection between findings of different perspectives or earlier analyses (AI interpretation). */
export interface SynthesisTheme {
  id: string
  title: string
  text: string
  detail: string
  type: string
  strength: string
  findingIds: string[]
  modules: string[]
  analyses: string[]
}

export interface BenchmarkCell {
  id: string
  competitorId: string
  company: string
  value: number | null
  values: number[]
  conflict: boolean
  display: string
  text: string
  basis: string
  evidence: string[]
  sourceIds: string[]
  position: 'advantage' | 'parity' | 'gap' | null
  /** Display fields computed by Meridian Intelligence from the compared cells (neutral rank, market context, small base). */
  rank?: number
  rankOf?: number
  rankLabel?: string
  vsMarket?: 'above' | 'below' | 'equal'
  smallBase?: boolean
  tableRow?: string
  tableHeader?: string
}

export interface BenchmarkGroup {
  id: string
  metric: string
  unit: string
  period: string
  geography: string
  direction: 'higher' | 'lower' | 'neither'
  label: string
  cells: BenchmarkCell[]
  basisDiffers: boolean
  notes: string[]
  marketContext?: { label: string; display: string; value: number; sourceId: string; note: string }
  smallBaseNote?: string
  level?: string
}

export interface Benchmark {
  metrics: { name: string; unit: string; direction: string }[]
  groups: BenchmarkGroup[]
  facts: { id: string; company: string; metric: string; period: string; geography: string; issues: string[] }[]
  notComparable: { factId: string; competitorId: string; company: string; metric: string; period: string; geography: string; display: string; reason: string; evidence: string[] }[]
  missing: { company: string; metric: string; reason: string }[]
  /** Companies identified as suppliers: listed, never compared with direct competitors. */
  suppliers?: { name: string; basis: string }[]
  /** Important companies the documents name but give too little evidence on to assess. */
  notAssessed?: { company: string; reason: string }[]
}

export interface RecommendationDetail {
  id: string
  title: string
  text: string
  priority: string
  horizon: string
  findingIds: string[]
  /** Workflow runs: structured recommendation fields (absent on earlier runs). */
  owner?: string
  implementation?: string
  risks?: string
  validate?: string
  cellIds?: string[]
  checks?: { kind: string; text: string }[]
}

export interface CompletenessCategory {
  key: string
  label: string
  requested: { min: number; max: number | null; required: boolean }
  /** What the model returned before verification; null when the saved response cannot be read. */
  returned: number | null
  kept: number
  dropped: number
  status: 'ok' | 'missing' | 'none' | 'dropped' | 'below' | 'above' | 'unknown' | ModuleStatus
  note: string
  /** Workflow runs: verified outputs per kind, and whether failed or skipped tasks can be resumed. */
  counts?: Record<string, number>
  resumable?: boolean
}

export interface Completeness {
  categories: CompletenessCategory[]
  stages: { key: string; label: string; status: string; promptTokens?: number | null; outputTokens?: number | null; costUsd?: number | null; error?: string | null; countedAtMaximum?: boolean }[]
  missing: string[]
  summary: string
  /** Workflow runs: one row per analytical module; outcome = complete only when no relevant module failed or did not start. */
  workflow?: boolean
  outcome?: 'complete' | 'incomplete'
}

export interface RunUsage {
  inputTokens: number
  outputTokens: number
  cacheReadTokens: number
  cacheWriteTokens: number
  /** Calculated by Meridian Intelligence from Anthropic-reported token counts at list prices; an estimate, not an invoice. */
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
  /** Workflow runs with several approvals (first run and resumes): number of ledger entries summed here. */
  approvals?: number
}

export interface RunInfo {
  id: string
  /** Focus areas assessed (null: made before focus areas existed). */
  focus?: string[] | null
  /** Grand Synthesis: the earlier analyses it combined. */
  synthesisOf?: { alias: string; runId: string; runLabel: string }[] | null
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
  analysisMode?: 'single' | 'staged' | 'workflow'
  /** Workflow runs: complete, or incomplete (some relevant module failed or did not start; resumable). */
  outcome?: 'complete' | 'incomplete' | null
}

export interface AnalysisInfo {
  state: 'none' | 'queued' | 'running' | 'failed' | 'complete'
  run: RunInfo | null
  /** True when `run` is an earlier completed run opened from the Intelligence Library (read-only). */
  historical?: boolean
  latestRun: RunInfo | null
  question: string
  stale: string[]
  /** Requested versus returned analytical categories, from the saved response (read-only check). */
  completeness?: Completeness | null
  /** IDs of sources that are Meridian Intelligence's bundled synthetic sample documents. */
  syntheticSources?: string[]
  validation: {
    citations: RunInfo['citations']
    rejected: { ownerKind: string; ownerId: string; passageId: string; quote: string; reason: string }[]
    dropped: { kind: string; title: string; reason: string }[]
    insufficientFindings: string[]
  } | null
}
