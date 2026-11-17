// Components for live (API-backed) projects: analysis state gates, run controls,
// notices and time measurement for the evaluation module.
import { AlertTriangle, CheckCircle2, FileStack, Info, Loader2, Play, X, XCircle } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { api, type Allowance, type CostEstimate, type Coverage, type UsageEntry, type UsageSummary } from '@/lib/api'
import { useAuth } from '@/components/layout/AuthGate'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Panel } from '@/components/ui/primitives'
import { WorkflowPlanner } from '@/components/visual/workflow'
import { ALL_FOCUS, FOCUS_AREAS, orderFocus } from '@/lib/focus'

/* ------------------------------------------------------------ Notices */

export function NoticeToast() {
  const { notice, setNotice } = useWorkspace()
  useEffect(() => {
    if (!notice || notice.tone === 'error') return
    const t = window.setTimeout(() => setNotice(null), 9000)
    return () => window.clearTimeout(t)
  }, [notice, setNotice])
  if (!notice) return null
  const Icon = notice.tone === 'error' ? XCircle : notice.tone === 'success' ? CheckCircle2 : Info
  return (
    <div role="status" className="no-print fixed bottom-5 right-5 z-[60] flex max-w-[440px] items-start gap-2.5 rounded-lg border border-line bg-white p-3 pr-2 shadow-pop animate-rise-in">
      <Icon className={cn('mt-0.5 size-4 shrink-0', notice.tone === 'error' ? 'text-signal-rose' : notice.tone === 'success' ? 'text-accent-600' : 'text-signal-indigo')} />
      <p className="flex-1 text-sm leading-snug text-ink-700">{notice.text}</p>
      <button onClick={() => setNotice(null)} className="rounded p-0.5 text-ink-400 hover:bg-canvas hover:text-ink-700" aria-label="Dismiss">
        <X className="size-3.5" />
      </button>
    </div>
  )
}

/* ------------------------------------------------------------ Analysis gate */

function Step({ n, done, title, children }: { n: number; done: boolean; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className={cn('mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full text-2xs font-semibold', done ? 'bg-accent-500 text-white' : 'bg-ink-900/[0.06] text-ink-600')}>
        {done ? <CheckCircle2 className="size-3" /> : n}
      </span>
      <div>
        <div className="text-sm font-medium text-ink-900">{title}</div>
        <div className="mt-0.5 text-xs text-ink-500">{children}</div>
      </div>
    </li>
  )
}

export function RunProgress() {
  const { activeRun } = useWorkspace()
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    if (!activeRun) return
    const start = new Date(activeRun.startedAt).getTime()
    const tick = () => setElapsed(Math.max(0, Math.round((Date.now() - start) / 1000)))
    tick()
    const t = window.setInterval(tick, 1000)
    return () => window.clearInterval(t)
  }, [activeRun])
  if (!activeRun) return null
  return (
    <div className="flex items-center gap-3 rounded-md border border-[#D6DAF7] bg-[#EEF0FC] px-3 py-2 text-sm text-[#3B46B0]">
      <Loader2 className="size-4 animate-spin" />
      <span className="font-medium">{activeRun.label}</span>
      <span>{activeRun.stage || 'Queued'}…</span>
      <span className="tnum ml-auto text-xs">{elapsed}s</span>
      <Link to={`/run/${activeRun.id}`} className="text-xs font-medium underline-offset-2 hover:underline">
        View progress
      </Link>
    </div>
  )
}

/**
 * Wraps intelligence screens. Synthetic projects render as before; live projects render
 * only once a completed analysis exists, and say plainly what state they are in otherwise.
 */
export function AnalysisGate({ children, page, banner = true }: { children: ReactNode; page: string; banner?: boolean }) {
  const { project, isLive, loading, activeRun } = useWorkspace()
  if (!isLive) return <>{children}</>
  const a = project.analysis
  if (loading && !a?.run)
    return (
      <div className="flex h-[60vh] items-center justify-center text-sm text-ink-500">
        <Loader2 className="mr-2 size-4 animate-spin" /> Loading project…
      </div>
    )
  if (a?.run)
    return (
      <>
        {banner && <LiveBanner />}
        {children}
      </>
    )
  const failed = a?.latestRun?.status === 'failed' ? a.latestRun : null
  const processed = project.sources.filter((s) => s.status === 'Processed' || s.status === 'Partial').length
  return (
    <div className="mx-auto max-w-[760px] px-6 py-14">
      <Panel className="p-6">
        <div className="eyebrow mb-2">{project.name}</div>
        <h2 className="text-lg font-semibold text-ink-900">{activeRun ? 'Analysis in progress' : `No analysis yet for ${page}`}</h2>
        <p className="mt-1 text-sm text-ink-500">
          This project contains only your uploaded documents. {page} appears once Claude has analysed them and every citation has been checked against the source text.
        </p>
        {activeRun && (
          <div className="mt-4">
            <RunProgress />
          </div>
        )}
        {failed && !activeRun && (
          <div className="mt-4 flex gap-2 rounded-md border border-[#F2D3DF] bg-[#FBEEF3] p-3 text-sm text-[#9C3A5E]">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" />
            <div>
              <div className="font-medium">{failed.label} failed</div>
              <div className="mt-0.5">{failed.error}</div>
            </div>
          </div>
        )}
        <ol className="mt-5 space-y-3.5">
          <Step n={1} done={processed > 0} title="Upload source documents">
            {processed > 0 ? `${processed} readable source${processed === 1 ? '' : 's'} uploaded.` : 'PDF, DOCX, TXT or Markdown.'}
          </Step>
          <Step n={2} done={project.researchQuestions.length > 0} title="Define the strategic question">
            {project.researchQuestions[0]?.question ?? 'What should the analysis answer?'}
          </Step>
          <Step n={3} done={false} title="Run the cross-source analysis">
            Select the documents and confirm the cost on the Sources page.
          </Step>
        </ol>
        <div className="mt-6 flex gap-2">
          <Link to="/sources">
            <Button variant="primary">
              <FileStack /> Go to Sources
            </Button>
          </Link>
        </div>
      </Panel>
    </div>
  )
}

/** States where the visible analysis came from, and whether it is out of date. */
export function LiveBanner() {
  const { project, activeRun } = useWorkspace()
  const a = project.analysis
  const run = a?.run
  if (!run) return null
  const v = a?.validation
  return (
    <div className="no-print border-b border-line bg-white">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center gap-x-4 gap-y-1 px-6 py-2 text-xs text-ink-600">
        {run.isMock ? (
          <span className="inline-flex items-center gap-1 font-semibold text-[#8A5D0A]">
            <AlertTriangle className="size-3" /> Mock analysis: no AI model was called. For pipeline testing only.
          </span>
        ) : (
          <span>
            <span className="font-semibold text-ink-800">Saved AI analysis {run.label}</span> · {run.modelLabel} ·{' '}
            {new Date(run.completedAt ?? run.startedAt).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}
            {run.revalidatedFrom && <> · re-checked locally from {run.revalidatedFrom}&apos;s saved response (no new AI call)</>}
          </span>
        )}
        {!run.isMock && (a!.syntheticSources?.length ?? 0) > 0 && (
          <span className="inline-flex items-center gap-1 font-medium text-[#8A5D0A]">
            <AlertTriangle className="size-3" /> Real AI analysis of synthetic test documents (fictional companies)
          </span>
        )}
        {v?.citations && (
          <span>
            {v.citations.valid} citations matched in source text
            {v.citations.uniquePassages !== undefined && <> · {v.citations.uniquePassages} unique passages</>}
            {v.citations.rejected > 0 && <span className="text-[#9C3A5E]"> · {v.citations.rejected} rejected</span>}
          </span>
        )}
        {run.coverage && <CoverageLine c={run.coverage} />}
        {(v?.insufficientFindings.length ?? 0) > 0 && (
          <span className="text-[#9C3A5E]">{v!.insufficientFindings.length} finding(s) without verified evidence</span>
        )}
        <span className="text-ink-500">Findings are AI-generated until an analyst verifies them.</span>
        {a!.stale.map((s) => (
          <span key={s} className="inline-flex items-center gap-1 text-[#8A5D0A]">
            <AlertTriangle className="size-3" /> {s}
          </span>
        ))}
        {activeRun && (
          <span className="inline-flex items-center gap-1 text-[#3B46B0]">
            <Loader2 className="size-3 animate-spin" /> {activeRun.label}: {activeRun.stage}
          </span>
        )}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------ Run panel */

const fmtUsd = (v: number) => (v < 0.01 ? `<$0.01` : `$${v.toFixed(2)}`)
/** Precise dollar figure for small API amounts. */
export const usd4 = (v: number) => `$${v.toFixed(4)}`
const usd = (v: number) => `$${v.toFixed(2)}`

/** Debounced server-side cost estimate (local calculation on the backend; nothing is sent to Anthropic). */
function useEstimate(projectId: string, question: string | undefined, sourceIds: string[], model: string, enabled: boolean) {
  const [estimate, setEstimate] = useState<CostEstimate | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const key = `${projectId}|${question}|${sourceIds.join(',')}|${model}`
  const [nonce, setNonce] = useState(0)
  useEffect(() => {
    setEstimate(null)
    setError(null)
    if (!enabled || !question || sourceIds.length === 0 || !model) return
    let live = true
    setLoading(true)
    const t = window.setTimeout(() => {
      api
        .estimate(projectId, { question, sourceIds, model })
        .then((e) => live && setEstimate(e))
        .catch((e) => live && setError(e.message))
        .finally(() => live && setLoading(false))
    }, 250)
    return () => {
      live = false
      window.clearTimeout(t)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled, nonce])
  return { estimate, error, loading, refresh: () => setNonce((n) => n + 1) }
}

/** Shared demo: shown across the top of every screen. */
export function DemoBanner() {
  const { backend } = useWorkspace()
  if (!backend.config?.demoMode) return null
  return (
    <div className="no-print flex shrink-0 items-center gap-2 border-b border-[#F0DDB4] bg-[#FBF3E3] px-6 py-1.5 text-xs text-[#8A5D0A]">
      <Info className="size-3.5 shrink-0" />
      <span>
        <span className="font-semibold">Demo mode</span> · All documents and companies in this workspace are fictional. Live AI analysis is disabled; you are exploring
        results generated earlier. Your review decisions are saved in this demo only.
      </span>
    </div>
  )
}

function DemoAnalysisNotice() {
  return (
    <div className="flex gap-2 rounded-md border border-[#F0DDB4] bg-[#FBF3E3] p-3 text-xs leading-relaxed text-[#8A5D0A]">
      <Info className="mt-0.5 size-3.5 shrink-0" />
      <div>
        Live AI analysis is disabled for invited visitors of this demo, so no new analysis can be run here. The findings, trends, connections, contradictions and
        competitor comparisons shown were generated earlier from the fictional sample documents. You can still review the evidence and export the Executive Brief.
      </div>
    </div>
  )
}

/** Friends mode: the signed-in person's allowance, refreshed whenever an analysis starts or finishes. */
function useAllowance(enabled: boolean, key: string) {
  const [a, setA] = useState<Allowance | null>(null)
  useEffect(() => {
    if (!enabled) return
    api.allowance().then(setA).catch(() => setA(null))
  }, [enabled, key])
  return a
}

function AllowanceLine({ a }: { a: Allowance }) {
  const out = a.remaining === 0
  return (
    <div className={cn('rounded-md border p-3 text-xs leading-relaxed', !out ? 'border-line bg-canvas text-ink-700' : 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]')}>
      <div className="text-sm font-semibold text-ink-900" data-testid="allowance">
        {a.limit == null ? (
          <>Team AI budget left: {usd4(a.sharedRemainingUsd)} of {usd(a.sharedBudgetUsd)}</>
        ) : (
          <>AI analyses remaining: {a.remaining} of {a.limit}</>
        )}
      </div>
      <div className="mt-0.5">
        {a.limit == null && 'No limit on the number of analyses · '}
        {a.inProgress > 0 && `${a.inProgress} running · `}Your recorded usage {usd4(a.spentUsd)} · max {usd(a.maxCostPerAnalysisUsd)} per analysis · {a.model}
      </div>
      {out && <div className="mt-1">You have used all your analyses. Opening and reviewing your existing analyses stays free.</div>}
      {a.sharedRemainingUsd < a.maxCostPerAnalysisUsd && !out && <div className="mt-1">The shared team budget is nearly used up, so new paid analyses may be refused. Opening and reviewing saved analyses stays free.</div>}
    </div>
  )
}

/** Sources chosen for the next analysis: every readable source by default (or `initial`); new uploads join, removed ones
 *  drop out. */
export function useSourceSelection(initial?: string[]) {
  const { project } = useWorkspace()
  const readable = project.sources.filter((s) => s.status === 'Processed' || s.status === 'Partial')
  const [selected, setSelected] = useState<string[]>(() => readable.filter((s) => !initial || initial.includes(s.id)).map((s) => s.id))
  const known = useRef(new Set(readable.map((s) => s.id)))
  useEffect(() => {
    const fresh = readable.filter((s) => !known.current.has(s.id)).map((s) => s.id)
    fresh.forEach((id) => known.current.add(id))
    setSelected((sel) => [...sel.filter((id) => readable.some((s) => s.id === id)), ...fresh])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.sources])
  return { readable, selected, setSelected }
}

/** Runs an analysis. Pass `selection` (from useSourceSelection) when the page shows its own source picker. */
export function AnalysisPanel({
  selection,
  initialFocus,
  initialQuestionId,
  initialSources,
}: { selection?: ReturnType<typeof useSourceSelection>; initialFocus?: string[]; initialQuestionId?: string; initialSources?: string[] } = {}) {
  const { project, backend, runAnalysis, activeRun } = useWorkspace()
  const { auth } = useAuth()
  const friends = auth.mode === 'friends'
  const allowance = useAllowance(friends, activeRun?.id ?? 'idle')
  const cfg = backend.config
  const own = useSourceSelection(initialSources)
  const { readable, selected, setSelected } = selection ?? own
  const [questionId, setQuestionId] = useState<string>(initialQuestionId ?? project.researchQuestions[0]?.id ?? '')
  const [model, setModel] = useState<string>(cfg?.defaultModel ?? '')
  const [provider, setProvider] = useState<'anthropic' | 'mock'>(cfg?.aiConfigured || !cfg?.mockAllowed ? 'anthropic' : 'mock')
  const [force, setForce] = useState(false)
  const [busy, setBusy] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [longOk, setLongOk] = useState(false)
  // The focus areas of the next analysis: they decide which tasks run (one, several or all seven).
  const [focus, setFocus] = useState<string[]>(() => orderFocus(initialFocus?.length ? initialFocus : ALL_FOCUS))

  useEffect(() => {
    if (!project.researchQuestions.some((q) => q.id === questionId)) setQuestionId(project.researchQuestions[0]?.id ?? '')
  }, [project.researchQuestions, questionId])
  useEffect(() => {
    if (cfg && !model) setModel(cfg.defaultModel)
  }, [cfg, model])

  const question = project.researchQuestions.find((q) => q.id === questionId)
  const sortedSel = useMemo(() => [...selected].sort(), [selected])
  const live = provider === 'anthropic'
  // Modular workflow: the plan, with its modules, coverage and maximum cost, replaces the single estimate. The original
  // single-pass analysis stays available as a fallback.
  const [singlePass, setSinglePass] = useState(false)
  const workflowMode = live && cfg?.analysisMode === 'workflow' && !singlePass
  const { estimate: est, error: estError, loading: estLoading, refresh } = useEstimate(project.id, question?.question, sortedSel, model, live && !!cfg && !cfg.demoMode && !workflowMode)
  // Any change to the inputs withdraws a pending confirmation.
  useEffect(() => {
    setConfirming(false)
    setLongOk(false)
  }, [questionId, sortedSel.join(','), model, provider, force])

  const reuse = live && !!est?.cached && !force
  const refused = live && !!est && !reuse && (est.exceedsInputLimit || !est.withinPerAnalysisCap || !est.withinBudget)
  const noAllowance = friends && !reuse && (!allowance || allowance.remaining === 0)  // remaining is null when the count is unlimited
  const blocked =
    !question || selected.length === 0 || !!activeRun || busy || noAllowance || (live && (!cfg?.aiConfigured || !est || refused || estLoading))

  const start = async (confirmed?: CostEstimate) => {
    if (!question) return
    setBusy(true)
    try {
      await runAnalysis({
        question: question.question,
        questionId: question.id,
        sourceIds: selected,
        model,
        provider,
        force,
        ...(confirmed ? { confirmedMaxCostUsd: confirmed.maxCostUsd, allowLongContext: confirmed.longContext && longOk } : {}),
      })
      setConfirming(false)
    } catch {
      /* surfaced as a notice */
    } finally {
      setBusy(false)
      refresh()
    }
  }
  const onRun = () => {
    if (!live || reuse) return start()
    setConfirming(true)
  }

  if (cfg?.demoMode) return <DemoAnalysisNotice />

  return (
    <div className="space-y-4">
      {friends && allowance && <AllowanceLine a={allowance} />}
      <div className="rounded-md border border-line bg-canvas px-2.5 py-1.5 text-xs text-ink-600" data-analysis-project={project.id}>
        Saved in project <span className="font-semibold text-ink-900">{project.name}</span> <span className="font-mono">· {project.code}</span>
      </div>
      {!cfg?.aiConfigured && (
        <div className="flex gap-2 rounded-md border border-[#F0DDB4] bg-[#FBF3E3] p-3 text-xs leading-relaxed text-[#8A5D0A]">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
          <div>
            No Anthropic API key is configured on the backend. Add <code className="font-mono">ANTHROPIC_API_KEY</code> to <code className="font-mono">backend/.env</code> and restart it to run live analysis.
            {cfg?.mockAllowed && ' The offline mock provider is available for testing; its output is labelled as mock and is not AI analysis.'}
          </div>
        </div>
      )}
      <label className="block">
        <span className="eyebrow">Strategic question</span>
        <select value={questionId} onChange={(e) => setQuestionId(e.target.value)} className="mt-1.5 h-8 w-full rounded-md border border-line-strong bg-white px-2 text-sm text-ink-900">
          {project.researchQuestions.length === 0 && <option value="">Add a question above first</option>}
          {project.researchQuestions.map((q) => (
            <option key={q.id} value={q.id}>
              {q.id} · {q.question}
            </option>
          ))}
        </select>
      </label>
      {selection ? (
        <p className="text-xs text-ink-600">
          <span className="tnum font-semibold text-ink-900">{selected.length}</span> of {readable.length} readable documents selected in the table.
        </p>
      ) : (
      <div>
        <div className="flex items-baseline justify-between">
          <span className="eyebrow">Sources ({selected.length}/{readable.length})</span>
          {readable.length > 0 && (
            <button className="text-xs text-accent-700 hover:underline" onClick={() => setSelected(selected.length === readable.length ? [] : readable.map((s) => s.id))}>
              {selected.length === readable.length ? 'Clear' : 'Select all'}
            </button>
          )}
        </div>
        {readable.length === 0 ? (
          <p className="mt-1.5 text-xs text-ink-500">
            No readable sources yet. <Link to="/sources" className="text-accent-700 hover:underline">Upload documents</Link>.
          </p>
        ) : (
          <ul className="mt-1.5 max-h-[180px] space-y-0.5 overflow-y-auto rounded-md border border-line p-1">
            {readable.map((s) => {
              const tok = est?.perSource.find((x) => x.id === s.id)?.tokensEstimate
              return (
                <li key={s.id}>
                  <label className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-canvas">
                    <input type="checkbox" checked={selected.includes(s.id)} onChange={(e) => setSelected((sel) => (e.target.checked ? [...sel, s.id] : sel.filter((x) => x !== s.id)))} className="accent-[#14917F]" />
                    <span className="font-mono text-2xs text-ink-500">{s.id}</span>
                    <span className="truncate text-ink-800">{s.title}</span>
                    {tok !== undefined && <span className="tnum ml-auto shrink-0 text-2xs text-ink-400">~{(tok / 1000).toFixed(1)}K tok</span>}
                  </label>
                </li>
              )
            })}
          </ul>
        )}
      </div>
      )}
      <label className="block">
        <span className="eyebrow">Engine</span>
        <select
          value={provider === 'mock' ? 'mock' : model}
          onChange={(e) => {
            if (e.target.value === 'mock') setProvider('mock')
            else {
              setProvider('anthropic')
              setModel(e.target.value)
            }
          }}
          className="mt-1.5 h-8 w-full rounded-md border border-line-strong bg-white px-2 text-sm text-ink-900"
        >
          {cfg?.models.map((x) => (
            <option key={x.id} value={x.id} disabled={!cfg.aiConfigured}>
              {x.label} · real AI analysis (${x.inputPerMTok}/${x.outputPerMTok} per MTok)
            </option>
          ))}
          {cfg?.mockAllowed && <option value="mock">Mock provider (no AI, software testing only)</option>}
        </select>
      </label>

      {live && cfg?.analysisMode === 'workflow' && !activeRun && (
        <label className="flex items-center gap-2 text-xs text-ink-600" data-single-pass-fallback>
          <input type="checkbox" checked={singlePass} onChange={(e) => setSinglePass(e.target.checked)} className="accent-[#14917F]" />
          Use the original single-pass analysis instead (fallback; one request, no modules)
        </label>
      )}
      {workflowMode ? (
        activeRun ? (
          <RunProgress />
        ) : (
          <>
            <FocusPicker focus={focus} onChange={setFocus} />
            <WorkflowPlanner question={question?.question} questionId={question?.id} sourceIds={sortedSel} model={model} focus={focus}
              disabled={!question || selected.length === 0 || focus.length === 0 || busy || !cfg?.aiConfigured} />
          </>
        )
      ) : (
        <>
        <CostBox provider={provider} est={est} error={estError} loading={estLoading} reuse={reuse} />

        <label className="flex items-center gap-2 text-xs text-ink-600">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} className="accent-[#14917F]" />
          Force a fresh run even if an identical analysis is already saved{live && ' (this is charged again)'}
        </label>
        {activeRun ? (
          <RunProgress />
        ) : confirming && est ? (
          <div className="space-y-2.5 rounded-md border border-[#D6DAF7] bg-[#F5F6FD] p-3 text-xs leading-relaxed text-ink-700" role="dialog" aria-label="Confirm API cost">
            <div className="text-sm font-semibold text-ink-900">Confirm a paid request to {est.modelLabel}</div>
            <p>
              Maximum possible cost for the whole analysis <strong className="tnum">{usd4(est.maxCostUsd)}</strong> (conservative; cap {usd4(est.perAnalysisCapUsd)}).{' '}
              {est.teamRemainingUsd != null && est.overallRemainingUsd != null ? (
                <>
                  After reserving it: team budget <strong className="tnum">{usd4(est.teamRemainingUsd - est.maxCostUsd)}</strong> of ${cfg?.budget.budgetUsd.toFixed(2)} left, overall safeguard{' '}
                  <strong className="tnum">{usd4(est.overallRemainingUsd - est.maxCostUsd)}</strong> of ${cfg?.budget.overallBudgetUsd?.toFixed(2)} left.
                </>
              ) : (
                <>
                  Remaining Meridian Intelligence budget after reserving it: <strong className="tnum">{usd4(est.remainingBudgetUsd - est.maxCostUsd)}</strong> of ${cfg?.budget.budgetUsd.toFixed(2)}.
                </>
              )}{' '}
              The actual cost is recorded from the token counts Anthropic reports.
            </p>
            <p className="text-ink-500">
              {selected.length} documents will be sent to the Anthropic API. Confirm they are public, synthetic or authorised for an external AI provider.
            </p>
            {est.longContext && (
              <label className="flex items-start gap-2 rounded border border-[#F0DDB4] bg-[#FBF3E3] p-2 text-[#8A5D0A]">
                <input type="checkbox" checked={longOk} onChange={(e) => setLongOk(e.target.checked)} className="mt-0.5 accent-[#B7791F]" />
                <span>I accept long-context pricing: above {est.longContextThreshold?.toLocaleString()} prompt tokens the whole request is billed at five times the standard rate.</span>
              </label>
            )}
            <div className="flex gap-2">
              <Button variant="accent" size="sm" disabled={busy || (est.longContext && !longOk)} onClick={() => start(est)}>
                {busy ? <Loader2 className="animate-spin" /> : <Play />} Confirm and run · up to {usd4(est.maxCostUsd)}
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <Button variant="accent" size="md" className="w-full" disabled={blocked} onClick={onRun}>
            {busy ? <Loader2 className="animate-spin" /> : <Play />} {reuse ? 'Show saved analysis (no charge)' : live ? 'Review cost and run analysis' : 'Run mock analysis'}
          </Button>
        )}
        </>
      )}
      <p className="text-2xs leading-relaxed text-ink-400">
        Documents are sent to the Anthropic API from the backend. Use only public or synthetic documents unless you have authorisation to share them with an external AI provider.
      </p>
    </div>
  )
}

/** The focus areas of the next analysis. Changing them changes the plan (and its cost) before anything is approved. */
function FocusPicker({ focus, onChange }: { focus: string[]; onChange: (f: string[]) => void }) {
  return (
    <div data-focus-picker>
      <div className="flex items-baseline justify-between">
        <span className="eyebrow">Focus areas ({focus.length}/7)</span>
        <button className="text-xs text-accent-700 hover:underline" onClick={() => onChange(focus.length === ALL_FOCUS.length ? [] : ALL_FOCUS)}>
          {focus.length === ALL_FOCUS.length ? 'Clear' : 'Select all seven'}
        </button>
      </div>
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {FOCUS_AREAS.map((f) => {
          const on = focus.includes(f.id)
          return (
            <button
              key={f.id}
              type="button"
              aria-pressed={on}
              title={f.hint}
              data-focus-chip={f.id}
              onClick={() => onChange(orderFocus(on ? focus.filter((x) => x !== f.id) : [...focus, f.id]))}
              className={cn('inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] transition-colors',
                on ? 'border-accent-400 bg-accent-50 font-medium text-accent-800' : 'border-line bg-white text-ink-600 hover:border-line-strong')}
            >
              <f.icon className="size-3.5" aria-hidden /> {f.label}
            </button>
          )
        })}
      </div>
      {focus.length === 0 && <p className="mt-1.5 text-xs text-signal-rose">Select at least one focus area.</p>}
    </div>
  )
}

function CostBox({
  provider,
  est,
  error,
  loading,
  reuse,
}: {
  provider: 'anthropic' | 'mock'
  est: CostEstimate | null
  error: string | null
  loading: boolean
  reuse: boolean
}) {
  if (provider === 'mock') return <div className="rounded-md border border-line px-3 py-2 text-xs text-ink-500">Mock provider: no API request, no cost. Output is labelled as mock and is not AI analysis.</div>
  if (error) return <div className="rounded-md border border-[#F3C9C9] bg-[#FCEEEE] px-3 py-2 text-xs text-signal-rose">{error}</div>
  if (!est) return <div className="flex items-center gap-2 rounded-md border border-line px-3 py-2 text-xs text-ink-500">{loading && <Loader2 className="size-3 animate-spin" />} Cost estimate appears when a question and sources are selected.</div>
  const bad = est.exceedsInputLimit || !est.withinPerAnalysisCap || !est.withinBudget
  return (
    <div className={cn('space-y-2 rounded-md border px-3 py-2.5 text-xs', bad ? 'border-[#F3C9C9] bg-[#FCEEEE]' : est.longContext ? 'border-[#F0DDB4] bg-[#FBF3E3]' : 'border-line bg-canvas/60')}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="eyebrow">API cost estimate</span>
        {loading && <Loader2 className="size-3 animate-spin text-ink-400" />}
      </div>
      {reuse ? (
        <p className="text-ink-700">An identical analysis is already saved. Running shows it again at no cost; no request is sent.</p>
      ) : (
        <>
          <div className="tnum grid grid-cols-3 gap-2">
            <div>
              <div className="text-2xs text-ink-500">Prompt (est.)</div>
              <div className="font-semibold text-ink-900">~{(est.promptTokens / 1000).toFixed(1)}K tok</div>
            </div>
            <div>
              <div className="text-2xs text-ink-500">Max cost</div>
              <div className="font-semibold text-ink-900">{usd4(est.maxCostUsd)}</div>
            </div>
            <div>
              <div className="text-2xs text-ink-500">Budget left</div>
              <div className="font-semibold text-ink-900">{usd4(Math.max(0, est.remainingBudgetUsd))}</div>
            </div>
          </div>
          {est.stages && est.stages.length > 0 && (
            <div className="rounded-md border border-line bg-white px-3 py-2" data-estimate-stages>
              <div className="mb-1 text-2xs font-semibold uppercase tracking-wide text-ink-500">Staged analysis · {est.stages.length} requests</div>
              <ol className="space-y-0.5">
                {est.stages.map((s, i) => (
                  <li key={s.key} className="tnum flex items-baseline gap-2 text-[11.5px] text-ink-700">
                    <span className="text-ink-400">{i + 1}.</span>
                    <span className="min-w-0 flex-1 truncate">{s.label}</span>
                    <span className="text-ink-500">~{(s.promptTokens / 1000).toFixed(0)}K tok</span>
                    <span className="font-semibold text-ink-900">≤ {usd4(s.maxCostUsd)}</span>
                  </li>
                ))}
              </ol>
              <p className="mt-1 text-[11px] text-ink-500">Each stage is counted and sent only if the cost so far plus its exact maximum stays within the amount you confirm. No stage is retried.</p>
            </div>
          )}
          {est.coverage && <CoverageSummary c={est.coverage} />}
          <dl className="tnum grid grid-cols-2 gap-x-3 gap-y-1 text-2xs text-ink-600">
            <dt>Input tokens (est.)</dt>
            <dd className="text-right text-ink-800">~{est.promptTokens.toLocaleString()}</dd>
            <dt>Output tokens (max, thinking incl.)</dt>
            <dd className="text-right text-ink-800">{est.maxOutputTokens.toLocaleString()}</dd>
            <dt>{est.modelLabel} pricing</dt>
            <dd className="text-right text-ink-800">${est.inputRate.toFixed(2)} in / ${est.outputRate.toFixed(2)} out per MTok</dd>
            <dt>Cap per analysis</dt>
            <dd className="text-right text-ink-800">{usd4(est.perAnalysisCapUsd)}</dd>
            {est.teamRemainingUsd != null && (
              <>
                <dt>Team budget left</dt>
                <dd className="text-right text-ink-800">{usd4(est.teamRemainingUsd)}</dd>
              </>
            )}
            {est.overallRemainingUsd != null && (
              <>
                <dt>Overall safeguard left</dt>
                <dd className="text-right text-ink-800">{usd4(est.overallRemainingUsd)}</dd>
              </>
            )}
          </dl>
          <p className="text-2xs leading-relaxed text-ink-500">
            Maximum assumes the full prompt plus {est.maxOutputTokens.toLocaleString()} output tokens (thinking included) at ${est.inputRate.toFixed(2)} / ${est.outputRate.toFixed(2)} per MTok
            {est.attempts > 1 ? `, × ${est.attempts} attempts` : ''}. Typical runs cost less. {est.methodNote}
          </p>
        </>
      )}
      {!reuse && est.warnings.length > 0 && (
        <ul className="space-y-1">
          {est.warnings.map((w) => (
            <li key={w} className="flex gap-1.5 text-ink-700">
              <AlertTriangle className="mt-0.5 size-3 shrink-0 text-[#B7791F]" />
              {w}
            </li>
          ))}
        </ul>
      )}
      {!reuse && est.reduction.length > 0 && (
        <div>
          <div className="text-2xs font-semibold uppercase tracking-wide text-ink-500">Safe ways to reduce it</div>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-ink-700">
            {est.reduction.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

const words = (n: number) => (n >= 10_000 ? `${Math.round(n / 1000).toLocaleString()}K` : n.toLocaleString())

/** What the analysis reads: the whole selection, or a disclosed relevance-selected part of a large collection. */
function CoverageSummary({ c }: { c: Coverage }) {
  const focused = c.mode === 'focused'
  return (
    <div className={cn('rounded border px-2.5 py-2', focused ? 'border-accent-200 bg-accent-50/60' : 'border-line bg-white')} data-coverage={c.mode}>
      <div className="text-2xs font-semibold uppercase tracking-wide text-ink-600">{focused ? 'Focused Intelligence' : 'Complete reading'}</div>
      <p className="mt-0.5 text-ink-700">
        {c.documents} {c.documents === 1 ? 'document' : 'documents'} · {c.wordsTotal.toLocaleString()} words · {(c.charsTotal / 1000).toLocaleString(undefined, { maximumFractionDigits: 0 })}K characters indexed.{' '}
        {focused ? (
          <>
            The AI reads <strong>{c.passagesSelected.toLocaleString()} of {c.passagesTotal.toLocaleString()} passages</strong> ({c.percentWords}% of the words), chosen locally by relevance to your
            question, from <strong>{c.documentsRepresented} of {c.documents} documents</strong>. It does not read the rest.
          </>
        ) : (
          <>Every passage ({c.passagesTotal.toLocaleString()}) is sent to the AI.</>
        )}
      </p>
      {focused && (
        <details className="mt-1">
          <summary className="cursor-pointer text-2xs text-accent-700">Per document</summary>
          <ul className="tnum mt-1 space-y-0.5 text-2xs text-ink-600">
            {c.perDocument.map((d) => (
              <li key={d.id} className="flex justify-between gap-2">
                <span className="truncate">
                  <span className="font-mono text-ink-500">{d.id}</span> {d.title}
                </span>
                <span className={cn('shrink-0', d.passagesSelected === 0 && 'text-signal-rose')}>
                  {words(d.wordsSelected)} / {words(d.wordsTotal)} words
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  )
}

function CoverageLine({ c }: { c: Coverage }) {
  if (c.mode !== 'focused') return <span>Read in full: {c.documents} documents, {c.wordsTotal.toLocaleString()} words</span>
  return (
    <span className="font-medium text-accent-700" title="Passages were chosen locally by relevance before the AI request; the rest of each document was not read by the AI.">
      Focused Intelligence: AI read {c.passagesSelected.toLocaleString()} of {c.passagesTotal.toLocaleString()} passages ({c.percentWords}% of {c.wordsTotal.toLocaleString()} words) from {c.documentsRepresented} of {c.documents} documents
    </span>
  )
}

/* ------------------------------------------------------------ API usage */

const ENTRY_LABEL: Record<UsageEntry['status'], string> = {
  recorded: 'Recorded',
  reserved: 'In progress',
  unverified: 'Unverified',
  released: 'Not billed',
}

/** Compact budget and usage summary from the backend's local spending ledger. */
function AllowancePanel() {
  const a = useAllowance(true, 'evaluation')
  if (!a) return null
  return (
    <Panel>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink-900">Your AI usage</h2>
        <span className="text-xs text-ink-500">{a.model}</span>
        <span className="ml-auto text-2xs text-ink-400">Amounts are Meridian Intelligence estimates from Anthropic-reported tokens</span>
      </div>
      <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-4">
        {[
          a.limit == null
            ? ['Analyses', 'No limit', `${a.consumed} run so far · spending limits still apply`]
            : ['AI analyses remaining', `${a.remaining} of ${a.limit}`, a.refunded ? `${a.refunded} failed attempt${a.refunded === 1 ? '' : 's'} not counted` : 'Cached results are free'],
          ['Your recorded usage', usd4(a.spentUsd), 'Across all your analyses'],
          ['Per-analysis cap', usd(a.maxCostPerAnalysisUsd), 'Maximum cost of one run'],
          ['Shared team budget left', usd4(a.sharedRemainingUsd), `Of ${usd(a.sharedBudgetUsd)} for all invited people`],
        ].map(([label, value, hint]) => (
          <div key={label} className="bg-white px-4 py-3">
            <div className="eyebrow">{label}</div>
            <div className="tnum mt-1 text-lg font-semibold text-ink-900">{value}</div>
            <div className="text-2xs text-ink-500">{hint}</div>
          </div>
        ))}
      </div>
      {a.history.length > 0 && (
        <ul className="divide-y divide-line text-xs">
          {a.history.map((h) => (
            <li key={h.runId} className="flex flex-wrap items-center gap-x-3 px-4 py-2 text-ink-700">
              <span className="font-mono text-ink-500">{h.label ?? '—'}</span>
              <span className="min-w-0 flex-1 truncate">{h.project ?? 'Deleted project'}</span>
              <span>{h.status === 'refunded' ? 'not counted (not billed)' : h.status === 'reserved' ? 'running' : 'counted'}</span>
              <span className="tnum">{h.costUsd != null ? `${usd4(h.costUsd)} · ${h.inputTokens.toLocaleString()} in / ${h.outputTokens.toLocaleString()} out` : '—'}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  )
}

export function ApiUsagePanel() {
  const { auth } = useAuth()
  if (auth.mode === 'friends') return <AllowancePanel />
  return <OwnerUsagePanel />
}

function OwnerUsagePanel() {
  const { backend } = useWorkspace()
  const [u, setU] = useState<UsageSummary | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!backend.online) return
    api.usage().then(setU).catch((e) => setError(e.message))
  }, [backend.online])
  if (!backend.online) return null
  if (error) return <Panel className="px-4 py-3 text-sm text-signal-rose">{error}</Panel>
  if (!u) return null
  const used = u.recordedUsd + u.reservedUsd + u.unverifiedUsd
  const pct = u.budgetUsd > 0 ? Math.min(100, (used / u.budgetUsd) * 100) : 100
  return (
    <Panel>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink-900">API usage</h2>
        <span className="text-xs text-ink-500">{u.modelLabel} · <code className="font-mono">{u.model}</code></span>
        <span className="ml-auto text-2xs text-ink-400">All amounts are Meridian Intelligence estimates</span>
      </div>
      <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-4">
        {[
          ['Spending budget', `$${u.budgetUsd.toFixed(2)}`, 'Local safeguard (MERIDIAN_BUDGET_USD)'],
          ['Recorded spending', usd4(u.recordedUsd), 'From Anthropic-reported tokens'],
          ['Remaining (est.)', usd4(Math.max(0, u.remainingUsd)), u.unverifiedUsd > 0 ? `Includes ${usd4(u.unverifiedUsd)} held for unverified requests` : 'Budget − recorded − held'],
          ['Latest analysis', u.latest ? usd4(u.latest.costUsd) : '—', u.latest ? `${u.latest.inputTokens.toLocaleString()} in / ${u.latest.outputTokens.toLocaleString()} out tokens` : 'No paid request yet'],
          ['Completed live analyses', String(u.completedLiveAnalyses), `${u.billedRequests} billed request${u.billedRequests === 1 ? '' : 's'}`],
          ['Input tokens', u.tokens.input.toLocaleString(), u.tokens.cacheRead + u.tokens.cacheWrite > 0 ? `+ ${(u.tokens.cacheRead + u.tokens.cacheWrite).toLocaleString()} cache` : 'Reported by Anthropic'],
          ['Output tokens', u.tokens.output.toLocaleString(), 'Reported by Anthropic (incl. thinking)'],
          ['Per-analysis cap', `$${u.maxCostPerAnalysisUsd.toFixed(2)}`, 'Maximum cost of one run'],
        ].map(([label, value, hint]) => (
          <div key={label} className="bg-white px-4 py-3">
            <div className="text-2xs text-ink-500">{label}</div>
            <div className="tnum mt-0.5 text-lg font-semibold text-ink-900">{value}</div>
            <div className="text-2xs text-ink-400">{hint}</div>
          </div>
        ))}
      </div>
      <div className="space-y-2 px-4 py-3">
        <div className="h-1.5 overflow-hidden rounded-full bg-ink-900/[0.06]" role="meter" aria-valuemin={0} aria-valuemax={u.budgetUsd} aria-valuenow={used} aria-label="Budget used">
          <div className={cn('h-full rounded-full', pct > 80 ? 'bg-signal-rose' : 'bg-accent-500')} style={{ width: `${pct}%` }} />
        </div>
        <p className="text-2xs leading-relaxed text-ink-500">{u.basis}</p>
        <p className="flex gap-1.5 text-2xs leading-relaxed text-[#8A5D0A]">
          <AlertTriangle className="mt-px size-3 shrink-0" />
          {u.safeguard}
        </p>
        {u.entries.length > 0 && (
          <details className="text-xs">
            <summary className="cursor-pointer text-ink-600">Ledger ({u.entries.length} most recent)</summary>
            <ul className="mt-2 space-y-1">
              {u.entries.map((e) => (
                <li key={e.id} className="tnum flex flex-wrap gap-x-3 rounded border border-line px-2 py-1 text-2xs text-ink-600">
                  <span>{new Date(e.at).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
                  <span className="font-medium text-ink-800">{ENTRY_LABEL[e.status]}</span>
                  <span>{e.status === 'recorded' ? usd4(e.amountUsd) : e.status === 'released' ? '$0' : `${usd4(e.reservedUsd)} held`}</span>
                  {e.status === 'recorded' && <span>{e.inputTokens.toLocaleString()} in / {e.outputTokens.toLocaleString()} out</span>}
                  {e.longContext && <span className="text-[#8A5D0A]">long-context rate</span>}
                  {e.note && <span className="text-ink-400">{e.note}</span>}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </Panel>
  )
}

/* ------------------------------------------------------------ Time measurement */

/**
 * Records active time spent on a page for the evaluation module. Time counts only while
 * the tab is visible and the analyst has interacted within the last two minutes.
 */
export function usePhaseTimer(phase: 'setup' | 'verification' | 'correction', enabled: boolean) {
  const { project, readOnly } = useWorkspace()
  const pid = project.id
  const acc = useRef(0)
  const lastInput = useRef(Date.now())
  useEffect(() => {
    if (!enabled || readOnly) return // reading an earlier saved analysis is not work on the latest one
    const bump = () => (lastInput.current = Date.now())
    const events = ['keydown', 'pointerdown', 'scroll', 'mousemove'] as const
    events.forEach((e) => window.addEventListener(e, bump, { passive: true, capture: true }))
    const tick = window.setInterval(() => {
      if (document.visibilityState === 'visible' && Date.now() - lastInput.current < 120_000) acc.current += 1
    }, 1000)
    const flush = () => {
      if (acc.current >= 5) api.recordTiming(pid, phase, acc.current).catch(() => undefined)
      acc.current = 0
    }
    const periodic = window.setInterval(flush, 60_000)
    window.addEventListener('pagehide', flush)
    return () => {
      events.forEach((e) => window.removeEventListener(e, bump, { capture: true }))
      window.clearInterval(tick)
      window.clearInterval(periodic)
      window.removeEventListener('pagehide', flush)
      flush()
    }
  }, [enabled, readOnly, pid, phase])
}

export function useCostLabel() {
  const { project } = useWorkspace()
  return useMemo(() => {
    const u = project.analysis?.run?.usage
    if (!u) return ''
    return `${(u.inputTokens + u.cacheReadTokens + u.cacheWriteTokens).toLocaleString()} in / ${u.outputTokens.toLocaleString()} out tokens · ${fmtUsd(u.costUsd)}`
  }, [project.analysis?.run?.usage])
}
