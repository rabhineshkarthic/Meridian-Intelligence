import { AlertTriangle, ArrowRight, Check, FileStack, FlaskConical, GitCompareArrows, Library, Loader2, Minus, ScrollText } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, Navigate, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import type { Project, RunInfo } from '@/data/types'
import { api, ApiError } from '@/lib/api'
import { documentTerms, rankTerms, type Keyword } from '@/lib/keywords'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button } from '@/components/ui/primitives'
import { WorkflowProgress, WorkflowRecovery } from '@/components/visual/workflow'

// The processing screen follows the run record the backend writes as it works (status + stage), polled with
// read-only requests. It never starts, repeats or retries an analysis: a reload or a return visit only reads.

type StepKey = 'prepare' | 'organise' | 'count' | 'analyse' | 'verify' | 'save'
type StepState = 'done' | 'active' | 'upcoming' | 'skipped' | 'failed'

/** Where the backend says the run is. Its stages always run in this order. */
function position(run: RunInfo | null): StepKey {
  if (!run || run.status === 'queued') return 'prepare'
  if (run.status === 'completed') return 'save'
  const s = (run.stage ?? '').replace(/^Failed: /, '')
  if (s.startsWith('Queued')) return 'prepare'
  if (s.startsWith('Counting')) return 'count'
  if (s.startsWith('Synthesising')) return 'analyse'
  // Staged analysis: "Stage 2 of 3: counting tokens (…)" then "Stage 2 of 3: Competitor benchmarking with …".
  if (/^Stage \d of \d: counting/.test(s)) return 'count'
  if (/^Stage \d of \d/.test(s)) return 'analyse'
  if (s.startsWith('Verifying')) return 'verify'
  // Modular workflow: "Task 3 of 13: Pricing and value positioning"; "Resuming" while a resume is being prepared.
  if (/^Task \d+ of \d+/.test(s)) return 'analyse'
  if (s.startsWith('Resuming')) return 'prepare'
  return 'organise'
}

const ORDER: StepKey[] = ['prepare', 'organise', 'count', 'analyse', 'verify', 'save']

/** The step a failed run stopped in, as the backend recorded it ("Failed: Counting tokens"). Older runs only say "Failed". */
function stoppedAt(run: RunInfo): StepKey | null {
  return run.status === 'failed' && run.stage?.startsWith('Failed: ') ? position(run) : null
}

function steps(run: RunInfo | null, mock: boolean, model: string) {
  const focused = run?.coverage?.mode === 'focused'
  return [
    {
      key: 'prepare' as const,
      title: 'Preparing selected documents',
      text: focused
        ? 'Choosing the passages most relevant to the question, checking the spending limits and reserving the amount you approved.'
        : 'Collecting the selected documents, checking the spending limits and reserving the amount you approved.',
    },
    { key: 'organise' as const, title: 'Organising the source evidence', text: 'Arranging the selected passages with their document IDs and page references, so every quotation can be traced.' },
    mock
      ? { key: 'count' as const, title: 'Confirming the exact cost', text: 'Not needed: mock run, no AI model is called.', skip: true }
      : { key: 'count' as const, title: 'Confirming the exact cost', text: 'Anthropic counts the prompt (free of charge). Meridian Intelligence stops here if the exact maximum is above the amount you approved.' },
    mock
      ? { key: 'analyse' as const, title: 'Cross-source analysis', text: 'Not applicable: the mock provider writes placeholder output for software testing.', skip: true }
      : {
          key: 'analyse' as const,
          title: `Cross-source analysis by ${model}`,
          text: run?.analysisMode === 'workflow'
            ? `Small, bounded tasks, one module at a time: market performance, competitors, consumers, pricing, regulation, then cross-source checks, strategy and the executive summary. Each task is counted and checked against your approval before it is sent, and saved as soon as it finishes.${/^Task \d+/.test(run.stage ?? '') ? ` Now: ${run.stage.replace(/^Failed: /, '')}.` : ''}`
            : run?.promptVersion?.startsWith('staged')
            ? `Three focused requests: evidence-backed findings, competitor benchmarking, then trends, implications and recommendations. Each is counted and checked against your approved amount before it is sent.${/^Stage \d of \d/.test(run.stage ?? '') ? ` Now: ${run.stage.replace(/^Failed: /, '')}.` : ''}`
            : 'Identifying research themes, comparing evidence across documents and flagging possible contradictions. This is a single request, so its internal steps are not reported separately.',
        },
    { key: 'verify' as const, title: 'Validating citations', text: 'Checking every quotation against the extracted source text. Quotations that cannot be found are discarded.' },
    { key: 'save' as const, title: 'Saving the completed analysis', text: 'Findings and verified citations are saved together; the brief is prepared from them when you open it.' },
  ] as { key: StepKey; title: string; text: string; skip?: boolean }[]
}

function useElapsed(fromMs: number | null, toMs: number | null) {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    if (fromMs === null || toMs !== null) return
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [fromMs, toMs])
  if (fromMs === null) return null
  const s = Math.max(0, Math.round(((toMs ?? now) - fromMs) / 1000))
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, '0')}s`
}

export default function AnalysisRun() {
  const { runId } = useParams()
  const { launch, activeRun, loading, project } = useWorkspace()
  // Remounts when this run becomes active again (a resume) and when it finishes, so the screen follows it without a reload.
  if (runId) return <RunView key={`${runId}:${activeRun?.id === runId ? 'active' : 'idle'}`} runId={runId} />
  // Request sent, server still preparing the documents (or it refused).
  if (launch) return <LaunchView />
  // After a reload during preparation the run exists by now: follow it.
  if (activeRun) return <Navigate to={`/run/${activeRun.id}`} replace />
  if (loading) return <Centered><Loader2 className="mr-2 size-4 animate-spin" /> Loading…</Centered>
  const latest = project.analysis?.latestRun
  return (
    <Frame title="No analysis is running" eyebrow={project.name}>
      <p className="text-sm text-ink-600">Nothing is being processed for this project right now.</p>
      <div className="mt-5 flex flex-wrap gap-2">
        {latest && (
          <Link to={`/run/${latest.id}`}>
            <Button>Status of {latest.label}</Button>
          </Link>
        )}
        <Link to="/sources">
          <Button variant="primary">
            <FileStack /> Source Integration
          </Button>
        </Link>
      </div>
    </Frame>
  )
}

/** Why the server refused to start, by status code. All of these are decided before anything is sent to Anthropic. */
const REFUSAL: Record<number, string> = {
  402: 'Not enough budget left.',
  422: 'Outside the approved limits.',
  428: 'Cost approval needed.',
  429: 'No analyses left in your allowance.',
  409: 'Another analysis is already running for this project.',
  503: 'Spending check unavailable.',
  401: 'Not signed in.',
  403: 'Not permitted.',
}

function LaunchView() {
  const { launch, project, backend } = useWorkspace()
  const elapsed = useElapsed(launch?.at ?? null, launch?.error ? launch.at : null)
  if (!launch) return null
  const model = backend.config?.models.find((m) => m.id === (launch.model || backend.config?.defaultModel))?.label ?? 'Claude'
  if (launch.error)
    return (
      <Frame eyebrow={project.name} title="The analysis did not start" tone="error">
        <ErrorBox>
          <span className="font-semibold" data-refusal={launch.error.status ?? 'network'}>
            {REFUSAL[launch.error.status ?? 0] ?? (launch.error.status === null ? 'The server could not be reached.' : 'Refused by Meridian Intelligence.')}
          </span>{' '}
          {launch.error.message}
          <p className="mt-2 text-ink-600">
            {launch.error.status !== null
              ? 'Meridian Intelligence refused the request before anything was sent to the AI, so nothing was charged.'
              : 'Meridian Intelligence could not confirm whether the request reached the server. Check the Intelligence Library before starting again; nothing is retried automatically.'}
          </p>
        </ErrorBox>
        <Recovery />
      </Frame>
    )
  return (
    <Processing
      title={launch.question}
      eyebrow={project.name}
      sourceCount={launch.sourceIds.length}
      status="Sending the request"
      elapsed={elapsed}
      list={steps(null, launch.provider === 'mock', model).map((s) => ({ ...s, state: s.key === 'prepare' ? 'active' : s.skip ? 'skipped' : 'upcoming' }))}
      keywords={<PreliminaryKeywords projectId={launch.projectId} sourceIds={launch.sourceIds} />}
    />
  )
}

function RunView({ runId }: { runId: string }) {
  const [run, setRun] = useState<RunInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Stage last seen while watching, so a failure can be placed on the step it happened in.
  const seen = useRef<StepKey | null>(null)

  useEffect(() => {
    let stop = false
    let timer = 0
    const tick = async () => {
      try {
        const r = await api.getRun(runId)
        if (stop) return
        if (r.status === 'queued' || r.status === 'running') {
          seen.current = position(r)
          timer = window.setTimeout(tick, 1500)
        }
        setRun(r)
        setError(null)
      } catch (e) {
        if (stop) return
        if (e instanceof ApiError && e.status === 404) setError('This analysis does not exist or is not available to you.')
        else {
          setError(`Status unavailable: ${e instanceof Error ? e.message : String(e)}. Retrying the status check…`)
          timer = window.setTimeout(tick, 4000) // re-reads the status only; never re-sends the analysis
        }
      }
    }
    tick()
    return () => {
      stop = true
      window.clearTimeout(timer)
    }
  }, [runId])

  const started = run ? new Date(run.startedAt).getTime() : null
  const finished = run?.completedAt ? new Date(run.completedAt).getTime() : null
  const elapsed = useElapsed(started, run && run.status !== 'queued' && run.status !== 'running' ? (finished ?? started) : null)

  if (!run)
    return error ? (
      <Frame title="Analysis not found" tone="error">
        <ErrorBox>{error}</ErrorBox>
        <Recovery />
      </Frame>
    ) : (
      <Centered>
        <Loader2 className="mr-2 size-4 animate-spin" /> Reading the analysis status…
      </Centered>
    )
  if (run.status === 'completed') return <Ready run={run} />

  const at = position(run)
  const list = steps(run, run.isMock, run.modelLabel).map((s) => {
    const i = ORDER.indexOf(s.key)
    let state: StepState
    if (s.skip) state = 'skipped'
    else if (run.status === 'failed') {
      const stop = stoppedAt(run) ?? seen.current
      state = stop ? (i < ORDER.indexOf(stop) ? 'done' : i === ORDER.indexOf(stop) ? 'failed' : 'upcoming') : 'upcoming'
    }
    else state = i < ORDER.indexOf(at) ? 'done' : i === ORDER.indexOf(at) ? 'active' : 'upcoming'
    return { ...s, state }
  })

  if (run.status === 'failed') return run.analysisMode === 'workflow' ? <WorkflowFailed run={run} /> : <Failed run={run} list={list} elapsed={elapsed} />
  return (
    <Processing
      title={run.question}
      eyebrow={`${run.label} · ${run.isMock ? 'Mock provider' : run.modelLabel}`}
      sourceCount={run.sourceIds.length}
      status={run.status === 'queued' ? 'Queued' : run.stage}
      elapsed={elapsed}
      list={list}
      note={error}
      keywords={<PreliminaryKeywords projectId={run.projectId} sourceIds={run.sourceIds} />}
      extra={run.analysisMode === 'workflow' ? <WorkflowProgress runId={run.id} /> : null}
    />
  )
}

/* ------------------------------------------------------------ Layout pieces */

function Centered({ children }: { children: ReactNode }) {
  return <div className="flex h-[60vh] items-center justify-center text-sm text-ink-500">{children}</div>
}

function Frame({ eyebrow, title, tone, children }: { eyebrow?: string; title: string; tone?: 'error'; children: ReactNode }) {
  return (
    <div className="min-h-full bg-canvas px-4 py-10 sm:px-6 sm:py-14">
      <div className="mx-auto max-w-[760px] rounded-xl border border-line bg-white p-6 shadow-panel sm:p-8" data-run-screen={tone ?? 'info'}>
        {eyebrow && <div className="eyebrow mb-2 truncate">{eyebrow}</div>}
        <h1 className={cn('text-xl font-semibold tracking-[-0.01em]', tone === 'error' ? 'text-[#9C3A5E]' : 'text-ink-900')}>{title}</h1>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  )
}

function ErrorBox({ children }: { children: ReactNode }) {
  return (
    <div className="flex gap-2.5 rounded-md border border-[#F2D3DF] bg-[#FBEEF3] p-3.5 text-sm leading-relaxed text-[#9C3A5E]" role="alert">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <div>{children}</div>
    </div>
  )
}

function Recovery() {
  return (
    <div className="mt-5 flex flex-wrap gap-2">
      <Link to="/sources">
        <Button variant="primary">
          <FileStack /> Back to Source Integration
        </Button>
      </Link>
      <Link to="/library">
        <Button>
          <Library /> Intelligence Library
        </Button>
      </Link>
    </div>
  )
}

function StepList({ list }: { list: { key: StepKey; title: string; text: string; state: StepState }[] }) {
  return (
    <ol className="relative" aria-label="Analysis stages">
      {list.map((s, i) => (
        <li key={s.key} className="relative flex gap-3.5 pb-5 last:pb-0" data-step={s.key} data-state={s.state} aria-current={s.state === 'active' ? 'step' : undefined}>
          {i < list.length - 1 && <span className={cn('absolute left-[11px] top-7 h-[calc(100%-28px)] w-px', s.state === 'done' ? 'bg-accent-400' : 'bg-line')} aria-hidden />}
          <span
            className={cn(
              'relative z-[1] mt-0.5 inline-flex size-[23px] shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold transition-colors duration-300',
              s.state === 'done' && 'border-accent-500 bg-accent-500 text-white',
              s.state === 'active' && 'border-navy-900 bg-navy-900 text-accent-400',
              s.state === 'upcoming' && 'border-line-strong bg-white text-ink-400',
              s.state === 'skipped' && 'border-dashed border-line-strong bg-white text-ink-300',
              s.state === 'failed' && 'border-signal-rose bg-[#FBEEF3] text-[#9C3A5E]',
            )}
          >
            {s.state === 'done' ? <Check className="size-3" strokeWidth={3} /> : s.state === 'skipped' ? <Minus className="size-3" /> : s.state === 'failed' ? '!' : i + 1}
          </span>
          <div className="min-w-0 pt-0.5">
            <div className={cn('flex flex-wrap items-center gap-2 text-sm', s.state === 'upcoming' || s.state === 'skipped' ? 'text-ink-500' : 'font-medium text-ink-900')}>
              {s.title}
              {s.state === 'active' && <span className="text-[11px] font-normal text-accent-700">In progress</span>}
              {s.state === 'failed' && <span className="text-[11px] font-normal text-[#9C3A5E]">Stopped here</span>}
            </div>
            <p className={cn('mt-0.5 text-[12.5px] leading-relaxed', s.state === 'active' ? 'text-ink-600' : 'text-ink-500')}>{s.text}</p>
          </div>
        </li>
      ))}
    </ol>
  )
}

function Processing({
  title,
  eyebrow,
  sourceCount,
  status,
  elapsed,
  list,
  keywords,
  note,
  extra,
}: {
  title: string
  eyebrow: string
  sourceCount: number
  status: string
  elapsed: string | null
  list: { key: StepKey; title: string; text: string; state: StepState }[]
  keywords: ReactNode
  note?: string | null
  extra?: ReactNode
}) {
  return (
    <div className="min-h-full bg-canvas" data-run-screen="processing">
      <div className="bg-navy-900 text-white">
        <div className="mx-auto max-w-[1100px] px-4 pb-6 pt-8 sm:px-6">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-navy-300">
            <span className="text-accent-400">Analysis in progress</span>
            <span aria-hidden>·</span>
            <span className="truncate normal-case tracking-normal">{eyebrow}</span>
          </div>
          <h1 className="mt-3 line-clamp-3 max-w-[820px] font-serif text-[20px] leading-snug sm:text-[23px]" title={title}>
            {title}
          </h1>
          <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-[12.5px] text-navy-300">
            <span>
              <span className="tnum font-semibold text-white">{sourceCount}</span> document{sourceCount === 1 ? '' : 's'} selected
            </span>
            <span role="status" aria-live="polite" data-run-status>
              Status: <span className="font-medium text-white">{status}</span>
            </span>
            {elapsed && <span className="tnum">Elapsed {elapsed}</span>}
          </div>
        </div>
        <div className="relative h-[3px] overflow-hidden bg-white/10" aria-hidden>
          <span className="absolute inset-y-0 left-0 w-2/5 bg-accent-400 motion-safe:animate-indeterminate motion-reduce:w-full motion-reduce:opacity-40" />
        </div>
      </div>

      <div className="mx-auto grid max-w-[1100px] gap-5 px-4 py-6 sm:px-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <section className="rounded-lg border border-line bg-white p-5 shadow-panel sm:p-6">
          <h2 className="mb-4 text-sm font-semibold text-ink-900">What Meridian Intelligence is doing</h2>
          <StepList list={list} />
          <p className="mt-5 border-t border-line-soft pt-3 text-[12px] leading-relaxed text-ink-500">
            Steps are marked from the status the server records, without time estimates or percentages. You can leave this page: the analysis continues and its saved status is shown when you come back.
            Reloading only reads the status; it never sends the request again.
          </p>
          {note && <p className="mt-2 text-xs text-[#8A5D0A]">{note}</p>}
          {extra}
        </section>
        <aside>{keywords}</aside>
      </div>
    </div>
  )
}

/* ------------------------------------------------------------ Preliminary keywords */

const termCache = new Map<string, Map<string, number>>()

function PreliminaryKeywords({ projectId, sourceIds }: { projectId: string; sourceIds: string[] }) {
  const [terms, setTerms] = useState<Keyword[]>([])
  const [done, setDone] = useState(0)
  const [failed, setFailed] = useState(false)
  const ids = sourceIds.join(',')

  useEffect(() => {
    let stop = false
    const perDoc = new Map<string, Map<string, number>>()
    ;(async () => {
      for (const sid of ids.split(',').filter(Boolean)) {
        const key = `${projectId}/${sid}`
        try {
          let t = termCache.get(key)
          if (!t) {
            const detail = await api.getSource(projectId, sid)
            t = documentTerms(detail.passages.map((p) => p.text))
            termCache.set(key, t)
          }
          if (stop) return
          perDoc.set(sid, t)
          setTerms(rankTerms(perDoc))
          setDone(perDoc.size)
        } catch {
          if (!stop) setFailed(true)
        }
        await new Promise((r) => setTimeout(r, 0)) // keep the page responsive between documents
      }
    })()
    return () => {
      stop = true
    }
  }, [projectId, ids])

  const total = sourceIds.length
  return (
    <section className="rounded-lg border border-line bg-white p-5 shadow-panel" data-keywords>
      <h2 className="text-sm font-semibold text-ink-900">Preliminary source keywords</h2>
      <p className="mt-1 text-[12px] leading-relaxed text-ink-500">
        Two-word terms counted in your browser from the extracted text of the selected documents. Word frequency only: not findings, and not confirmed by the AI.
      </p>
      {terms.length > 0 ? (
        <ul className="mt-4 space-y-2">
          {terms.map((k) => (
            <li key={k.term} className="flex items-baseline justify-between gap-3 animate-rise-in" data-keyword={k.term}>
              <span className="text-[13.5px] font-medium capitalize text-ink-900">{k.term}</span>
              <span className="tnum shrink-0 text-[11.5px] text-ink-500" title={`${k.occurrences} occurrences in ${k.documents.join(', ')}`}>
                {k.documents.length} of {total} documents
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 text-[12.5px] text-ink-500">{done === total && total > 0 ? 'No term recurs across the selected documents.' : 'Reading the documents…'}</p>
      )}
      <p className="tnum mt-4 border-t border-line-soft pt-2.5 text-[11.5px] text-ink-400">
        {done < total ? `Counted ${done} of ${total} documents so far.` : `Counted across all ${total} selected documents, including passages not sent to the AI.`}
        {failed && ' Some documents could not be read for this list.'}
      </p>
    </section>
  )
}

/* ------------------------------------------------------------ Outcomes */

/** How each failure is explained. Kinds come from the backend (error_kind); none of them is guessed from the message text. */
const FAILURE: Record<string, { title: string; text: string; provider?: boolean }> = {
  overloaded: { title: 'Anthropic is temporarily overloaded', text: 'The AI provider was too busy to process the request (HTTP 529). This is a provider capacity problem, not a budget problem.', provider: true },
  timeout: { title: 'The AI provider did not respond in time', text: 'Anthropic did not answer within the time limit, so Meridian Intelligence stopped waiting.', provider: true },
  connection: { title: 'Meridian Intelligence could not reach the AI provider', text: 'The connection to Anthropic failed or dropped during the request.', provider: true },
  api: { title: 'The AI provider returned an error', text: 'Anthropic reported a server-side error for this request.', provider: true },
  rate_limit: { title: 'The AI provider is limiting requests', text: 'Anthropic declined the request because too many were sent recently (HTTP 429). Nothing was generated.', provider: true },
  budget: { title: 'Stopped by a spending safeguard', text: 'Anthropic counted the prompt exactly, and its maximum cost or size was above what you approved or Meridian Intelligence allows. The paid request was not sent.' },
  too_large: { title: 'Too much text for one request', text: 'Anthropic rejected the request as too large. Select fewer or shorter documents.' },
  truncated: { title: 'The AI response was cut off', text: 'The analysis reached the output limit before it was complete, so it was not saved. Select fewer documents.' },
  invalid_output: { title: 'The AI response could not be used', text: 'The response did not match the analysis format, so nothing was saved.' },
  refusal: { title: 'The AI declined to analyse these documents', text: 'The model returned a safety refusal.' },
  count_failed: { title: 'The exact cost could not be confirmed', text: 'Anthropic\'s token count was unavailable, so the paid request was not sent.', provider: true },
  interrupted: { title: 'The analysis was interrupted', text: 'The server restarted while the analysis was running. It was stopped and will not resume or retry by itself.' },
  auth: { title: 'The AI provider rejected the API key', text: 'The request was refused before processing.' },
  permission: { title: 'The API key cannot use this model', text: 'The request was refused before processing.' },
  model: { title: 'The model is not available', text: 'The request was refused before processing.' },
  bad_request: { title: 'The AI provider rejected the request', text: 'The request was refused before processing.' },
  not_configured: { title: 'Live AI analysis is not configured', text: 'No paid request could be sent.' },
}

const usd = (n: number) => `$${n.toFixed(4)}`

/** What this run cost, from its own ledger entry only. */
function chargeText(run: RunInfo): { tone: 'none' | 'known' | 'unknown'; text: string } {
  if (run.isMock) return { tone: 'none', text: 'No charge: mock run, no AI model was called.' }
  const b = run.billing
  if (!b) return { tone: 'unknown', text: 'No billing record was found for this run. Check API usage on the Evaluation page before relying on any amount.' }
  if (b.status === 'released') return { tone: 'none', text: `Not charged. The request was not processed, so the ${usd(b.reservedUsd)} held for it was returned to the budget.` }
  if (b.status === 'recorded')
    return {
      tone: 'known',
      text: `Anthropic reported usage for this request (${b.inputTokens.toLocaleString()} input and ${b.outputTokens.toLocaleString()} output tokens). Meridian Intelligence recorded ≈ ${usd(b.amountUsd)}, calculated at list prices; Anthropic's invoice is authoritative.`,
    }
  if (b.status === 'unverified')
    return {
      tone: 'unknown',
      text: `Charge unconfirmed. Anthropic returned no usage data, so Meridian Intelligence cannot tell whether anything was billed. Until it is checked, the approved maximum of ${usd(b.reservedUsd)} is counted against the team and overall budgets as a precaution; this is not a confirmed charge.`,
    }
  return { tone: 'unknown', text: `The approved maximum of ${usd(b.reservedUsd)} is still reserved while Meridian Intelligence settles this run.` }
}

/** A workflow run in which no task produced a verified result. Its task record is kept, so it is recoverable here. */
function WorkflowFailed({ run }: { run: RunInfo }) {
  return (
    <Frame eyebrow={`${run.label} · ${run.modelLabel} · modular workflow`} title="No verified result yet: this analysis can be resumed" tone="error">
      <ErrorBox>
        <span data-failure-kind={run.errorKind ?? 'unknown'}>No task produced a verified finding, so there is nothing to show in the dossier yet.</span>
        <p className="mt-1.5 text-[12.5px] text-ink-600">Details: {run.error ?? 'no message was recorded.'}</p>
      </ErrorBox>
      <dl className="mt-4 grid gap-3 text-[13px] sm:grid-cols-[150px_minmax(0,1fr)]">
        <dt className="font-medium text-ink-900">Cost</dt>
        <dd className="text-ink-700" data-charge={run.billing?.status ?? 'none'}>
          {run.billing
            ? <>Recorded ≈ <span className="tnum font-semibold">${run.billing.amountUsd.toFixed(4)}</span> for this analysis so far: requests Anthropic rejected before processing cost nothing; a request whose billing is uncertain (timeout or dropped connection) is counted at its maximum. Calculated at list prices; Anthropic&rsquo;s invoice is authoritative.</>
            : 'No spending was recorded.'}
        </dd>
        <dt className="font-medium text-ink-900">Your work</dt>
        <dd className="text-ink-700">Every task&rsquo;s status is saved below. Resume re-sends only unfinished tasks under a new approval; nothing is retried automatically.</dd>
      </dl>
      <div className="mt-5">
        <WorkflowRecovery runId={run.id} />
      </div>
      <Recovery />
    </Frame>
  )
}

function Failed({ run, list, elapsed }: { run: RunInfo; list: { key: StepKey; title: string; text: string; state: StepState }[]; elapsed: string | null }) {
  const { openDossier } = useWorkspace()
  const navigate = useNavigate()
  const f = FAILURE[run.errorKind ?? ''] ?? { title: 'The analysis did not complete', text: 'The analysis stopped before it was saved.' }
  const charge = chargeText(run)
  const stop = stoppedAt(run)
  const stopTitle = stop ? list.find((s) => s.key === stop)?.title : null
  // The project's latest completed analysis, offered when the provider is unavailable.
  const [latest, setLatest] = useState<RunInfo | null>(null)
  useEffect(() => {
    let stop = false
    api
      .getProject(run.projectId)
      .then((p) => !stop && setLatest(p.analysis?.run ?? null))
      .catch(() => undefined)
    return () => {
      stop = true
    }
  }, [run.projectId])

  return (
    <Frame eyebrow={`${run.label} · ${run.isMock ? 'Mock provider' : run.modelLabel}`} title={f.title} tone="error">
      <ErrorBox>
        <span data-failure-kind={run.errorKind ?? 'unknown'}>{f.text}</span>
        <p className="mt-1.5 text-[12.5px] text-ink-600">Details: {run.error ?? 'no message was recorded.'}</p>
      </ErrorBox>
      <dl className="mt-4 grid gap-3 text-[13px] sm:grid-cols-[150px_minmax(0,1fr)]">
        <dt className="font-medium text-ink-900">Stopped at</dt>
        <dd className="text-ink-700" data-stopped-at={stop ?? ''}>
          {stopTitle ?? 'Not recorded for this run'}
          {elapsed && elapsed !== '0s' && <span className="text-ink-500"> · after {elapsed}</span>}
        </dd>
        <dt className="font-medium text-ink-900">Cost</dt>
        <dd className={cn(charge.tone === 'unknown' ? 'text-[#8A5D0A]' : 'text-ink-700')} data-charge={run.billing?.status ?? (run.isMock ? 'mock' : 'none')}>
          {charge.text}
        </dd>
        <dt className="font-medium text-ink-900">Your work</dt>
        <dd className="text-ink-700">
          This run produced no saved analysis. Earlier analyses and analyst reviews are unchanged. Nothing is retried automatically; a new attempt needs a new cost approval.
        </dd>
      </dl>
      <div className="mt-5">
        <StepList list={list} />
      </div>
      <div className="mt-5 flex flex-wrap gap-2">
        {latest && (
          <Button
            variant="primary"
            data-reopen-latest
            onClick={() => {
              openDossier(run.projectId, null)
              navigate('/analysis')
            }}
          >
            <GitCompareArrows /> Reopen {latest.label}, the latest completed analysis
          </Button>
        )}
        <Link to="/library">
          <Button variant={latest ? 'secondary' : 'primary'}>
            <Library /> Intelligence Library
          </Button>
        </Link>
        <Link to="/sources">
          <Button>
            <FileStack /> Back to Source Integration
          </Button>
        </Link>
      </div>
      {f.provider && <p className="mt-3 text-xs text-ink-500">The AI provider may be busy for a few minutes. Completed analyses can be opened and presented without it.</p>}
    </Frame>
  )
}

function Ready({ run }: { run: RunInfo }) {
  const { openDossier } = useWorkspace()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const reused = params.get('reused') === '1'
  const [p, setP] = useState<Project | null>(null)
  const [latestId, setLatestId] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stop = false
    ;(async () => {
      try {
        const latest = await api.getProject(run.projectId)
        const isLatest = latest.analysis?.run?.id === run.id
        const proj = isLatest ? latest : await api.getProject(run.projectId, run.id)
        if (stop) return
        setLatestId(latest.analysis?.run?.id ?? null)
        setP(proj)
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : String(e))
      }
    })()
    return () => {
      stop = true
    }
  }, [run.projectId, run.id])

  const go = (to: string) => {
    if (!p) return // until loaded it is unknown whether this run is the latest (editable) or an earlier one (read-only)
    openDossier(run.projectId, latestId === run.id ? null : run.id)
    navigate(to)
  }
  const cov = run.coverage
  const themes = p ? Array.from(p.findings.reduce((m, f) => m.set(f.category, (m.get(f.category) ?? 0) + 1), new Map<string, number>())) : []
  const facts: [string, ReactNode, string?][] = p
    ? [
        ['Documents analysed', <><span className="tnum">{run.sourceIds.length}</span> <span className="text-base font-normal text-ink-500">of {p.sources.length} uploaded</span></>, run.sourceIds.join(', ')],
        ['Findings', <span className="tnum">{p.findings.length}</span>, 'Drafts until an analyst verifies them'],
        ['Verified citations', <span className="tnum">{run.citations?.valid ?? 0}</span>, run.citations?.rejected ? `${run.citations.rejected} unmatched quotation${run.citations.rejected === 1 ? '' : 's'} discarded` : 'Every quotation matched the source text'],
        ['Contradictions', <span className="tnum">{p.contradictions.length}</span>, p.contradictions.length ? 'Recorded conflicts, for analyst review' : 'None recorded in this analysis'],
        [
          'AI processing cost',
          run.isMock ? <span className="text-base">None</span> : reused ? <span className="text-base">No new cost</span> : <span className="tnum">${(run.billing?.status === 'recorded' ? run.billing.amountUsd : (run.usage.costUsd ?? 0)).toFixed(4)}</span>,
          run.isMock ? 'Mock run: no AI model was called' : reused ? `Identical inputs: the saved ${run.label} was reused` : 'Recorded from Anthropic-reported tokens at list prices',
        ],
      ]
    : []

  return (
    <div className="min-h-full bg-canvas" data-run-screen="ready">
      <div className="bg-navy-900 text-white">
        <div className="mx-auto max-w-[1100px] px-4 pb-8 pt-9 sm:px-6">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] font-semibold uppercase tracking-[0.16em] text-navy-300">
            <span className="inline-flex items-center gap-1.5 text-accent-400">
              <Check className="size-3.5" strokeWidth={3} /> {run.label} saved
            </span>
            <span aria-hidden>·</span>
            <span className="normal-case tracking-normal">
              {run.isMock ? 'Mock provider' : run.modelLabel} · {new Date(run.completedAt ?? run.startedAt).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}
            </span>
          </div>
          <h1 className="mt-4 font-serif text-[30px] font-semibold leading-tight tracking-[-0.01em] sm:text-[36px]">{run.outcome === 'incomplete' ? 'Your analysis is saved, but incomplete.' : 'Your analysis is ready for analyst review.'}</h1>
          <p className="mt-2 max-w-[640px] text-[15px] leading-relaxed text-navy-300" data-ready-outcome={run.outcome ?? 'n/a'}>
            {run.outcome === 'incomplete'
              ? `${run.stage.replace(/^Incomplete: /, 'Not completed: ')}. Every verified result is saved; resume the unfinished tasks from the Command Center.`
              : 'Your source evidence has been analyzed and your intelligence brief is ready to review.'}
          </p>
          {run.isMock && <p className="mt-3 inline-block rounded border border-[#F0DDB4]/40 px-2 py-1 text-xs text-[#F0DDB4]">Mock run: placeholder output for software testing, not AI analysis.</p>}
        </div>
        <div className="h-[3px] bg-accent-400" aria-hidden />
      </div>

      <div className="mx-auto max-w-[1100px] space-y-5 px-4 py-6 sm:px-6">
        {error && <ErrorBox>The analysis is saved, but its details could not be loaded: {error}</ErrorBox>}
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border border-line bg-line shadow-panel md:grid-cols-5" data-ready-facts>
          {(p ? facts : Array.from({ length: 5 }, () => ['', '', ''] as [string, ReactNode, string])).map(([k, v, sub], i) => (
            <div key={k || i} className={cn('bg-white px-4 py-4', i === 0 && 'col-span-2 md:col-span-1')} data-fact={k}>
              <dt className="text-[11.5px] text-ink-500">{k || <span className="inline-block h-3 w-20 animate-pulse rounded bg-canvas" />}</dt>
              <dd className="mt-1.5 text-[26px] font-semibold leading-none text-ink-900">{v}</dd>
              {sub && <div className="mt-1.5 text-[11.5px] leading-snug text-ink-500">{sub}</div>}
            </div>
          ))}
        </dl>

        {run.outcome === 'incomplete' && (
          <section className="rounded-lg border border-[#F0DDB4] bg-white px-5 py-4 shadow-panel" data-ready-recovery>
            <h2 className="text-sm font-semibold text-ink-900">Unfinished modules</h2>
            <p className="mb-3 mt-0.5 text-[12px] text-ink-500">Verified results are saved. Resume re-sends only the unfinished tasks; completed tasks are not charged again.</p>
            <WorkflowRecovery runId={run.id} />
          </section>
        )}

        {cov?.mode === 'focused' && (
          <p className="rounded-lg border border-line border-l-[3px] border-l-accent-500 bg-white px-4 py-3 text-[13px] leading-relaxed text-ink-700 shadow-panel" data-ready-focused>
            <span className="font-semibold text-ink-900">Focused Intelligence. </span>
            The AI read {cov.passagesSelected.toLocaleString()} of {cov.passagesTotal.toLocaleString()} extracted passages ({cov.percentWords}% of {cov.wordsTotal.toLocaleString()} words) from {cov.documentsRepresented} of{' '}
            {cov.documents} selected documents: the passages most relevant to the question, not the entire collection.
          </p>
        )}

        <div className="grid gap-3 md:grid-cols-3">
          <Action icon={GitCompareArrows} title="Explore Cross-Source Analysis" text="Agreements, contradictions, patterns and evidence gaps, each linked to its passages." disabled={!p} onClick={() => go('/analysis')} primary />
          <Action icon={ScrollText} title="View Intelligence Brief" text="The analysis as a deliverable, with every finding's review status." disabled={!p} onClick={() => go('/brief')} />
          <Action icon={FlaskConical} title="Run Evidence Stress Test" text="See which findings keep their recorded support when documents are set aside." disabled={!p} onClick={() => go('/analysis/stress-test')} />
        </div>

        {themes.length > 0 && (
          <section className="rounded-lg border border-line bg-white px-5 py-4 shadow-panel">
            <h2 className="text-sm font-semibold text-ink-900">Research themes in the saved analysis</h2>
            <p className="mt-0.5 text-[12px] text-ink-500">Categories of the findings the AI produced, with the number of findings in each. Review them before relying on them.</p>
            <ul className="mt-3 flex flex-wrap gap-2">
              {themes.map(([t, n]) => (
                <li key={t} className="rounded-full border border-line px-3 py-1 text-[12.5px] text-ink-800">
                  {t} <span className="tnum text-ink-400">· {n}</span>
                </li>
              ))}
            </ul>
          </section>
        )}
        <p className="text-xs text-ink-500">
          All saved analyses stay available in the{' '}
          <Link to="/library" className="font-medium text-accent-700 hover:underline">
            Intelligence Library
          </Link>
          .
        </p>
      </div>
    </div>
  )
}

function Action({ icon: Icon, title, text, onClick, primary, disabled }: { icon: typeof Check; title: string; text: string; onClick: () => void; primary?: boolean; disabled?: boolean }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      data-ready-action={title}
      className={cn(
        'group flex flex-col rounded-lg border p-4 text-left shadow-panel transition-colors disabled:cursor-wait disabled:opacity-70',
        primary ? 'border-navy-900 bg-navy-900 text-white hover:bg-navy-800' : 'border-line bg-white hover:border-accent-400',
      )}
    >
      <Icon className={cn('size-5', primary ? 'text-accent-400' : 'text-accent-600')} />
      <span className="mt-3 flex items-center gap-1.5 text-[14.5px] font-semibold">
        {title} <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
      </span>
      <span className={cn('mt-1 text-[12.5px] leading-relaxed', primary ? 'text-navy-300' : 'text-ink-500')}>{text}</span>
    </button>
  )
}
