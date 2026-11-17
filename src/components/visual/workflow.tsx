// Modular workflow views: the plan reviewed before approval, live task progress, the module checklist with resume, the
// like-for-like competitor benchmark, and per-finding evidence quality. Everything here reads what the backend saved;
// nothing completes, repairs or re-scores AI output. Paid work starts only from an explicit approval button.
import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, MinusCircle, Play, RotateCcw, ShieldAlert, XCircle } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import type { AnalysisScope, BenchmarkGroup, Finding, ModuleStatus, WorkflowModule } from '@/data/types'
import { api, type ResumePlan, type WorkflowDetail, type WorkflowPlan, type WorkflowTask } from '@/lib/api'
import { cn } from '@/lib/utils'
import { costLabel, correctionsFor, rankText } from '@/lib/trust'
import { useWorkspace } from '@/state/workspace'
import { Button } from '@/components/ui/primitives'
import { CorrectedText, CorrectionsPanel } from '@/components/shared/trust'
import type { Selection } from '@/components/inspector/Inspector'

const usd = (n: number | null | undefined, d = 4) => (n == null ? '—' : `$${n.toFixed(d)}`)
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)

export const moduleMeta: Record<ModuleStatus, { label: string; cls: string; icon: typeof CheckCircle2 }> = {
  verified: { label: 'Completed · citations matched', cls: 'text-accent-700', icon: CheckCircle2 },
  limited: { label: 'Completed with limitations', cls: 'text-[#8A5D0A]', icon: AlertTriangle },
  incomplete: { label: 'Incomplete · resumable', cls: 'text-[#9C3A5E]', icon: RotateCcw },
  insufficient: { label: 'Insufficient evidence', cls: 'text-ink-600', icon: MinusCircle },
  failed: { label: 'Failed', cls: 'text-[#9C3A5E]', icon: XCircle },
  not_started: { label: 'Not started', cls: 'text-[#9C3A5E]', icon: CircleDashed },
  not_applicable: { label: 'Not applicable', cls: 'text-ink-400', icon: MinusCircle },
  not_selected: { label: 'Not assessed (not selected)', cls: 'text-ink-400', icon: MinusCircle },
}

const planMeta: Record<string, { label: string; cls: string }> = {
  planned: { label: 'Planned', cls: 'border-accent-200 bg-accent-50 text-accent-700' },
  insufficient: { label: 'Insufficient evidence · not sent', cls: 'border-line bg-canvas text-ink-600' },
  not_applicable: { label: 'Not applicable', cls: 'border-line bg-canvas text-ink-400' },
  excluded: { label: 'Excluded by you', cls: 'border-line bg-canvas text-ink-400' },
  not_selected: { label: 'Not selected', cls: 'border-line bg-canvas text-ink-400' },
}

const taskMeta: Record<string, { label: string; cls: string }> = {
  queued: { label: 'Queued', cls: 'text-ink-500' },
  planned: { label: 'Not started', cls: 'text-ink-500' },
  counting: { label: 'Counting tokens', cls: 'text-accent-700' },
  sending: { label: 'In progress', cls: 'text-accent-700' },
  completed: { label: 'Completed', cls: 'text-accent-700' },
  partial: { label: 'Fell short: what was returned is kept', cls: 'text-[#8A5D0A]' },
  failed: { label: 'Failed', cls: 'text-[#9C3A5E]' },
  uncertain: { label: 'Billing uncertain', cls: 'text-[#9C3A5E]' },
  skipped: { label: 'Waiting for an earlier task', cls: 'text-[#8A5D0A]' },
  budget: { label: 'Not started (budget)', cls: 'text-[#8A5D0A]' },
  insufficient: { label: 'Insufficient evidence', cls: 'text-ink-600' },
  not_applicable: { label: 'Not needed', cls: 'text-ink-400' },
}

/* ------------------------------------------------------------ Plan review (before approval) */

export function WorkflowPlanner({ question, questionId, sourceIds, model, disabled, focus }: { question?: string; questionId?: string; sourceIds: string[]; model: string; disabled?: boolean; focus?: string[] }) {
  const { project, runAnalysis, activeRun } = useWorkspace()
  const [chosen, setChosen] = useState<string[] | null>(null)
  const [repair, setRepair] = useState(false)
  const focusKey = (focus ?? []).join(',')
  const [plan, setPlan] = useState<WorkflowPlan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [key, setKey] = useState(newKey)
  const ids = sourceIds.join(',')

  useEffect(() => {
    setChosen(null)
  }, [question, ids, focusKey])
  useEffect(() => {
    if (!question || !sourceIds.length || (focus && !focus.length)) return setPlan(null)
    let stop = false
    setLoading(true)
    const t = window.setTimeout(async () => {
      try {
        const p = await api.workflowPlan(project.id, { question, sourceIds, model, ...(focus ? { focus } : chosen ? { modules: chosen } : {}) })
        if (!stop) {
          setPlan(p)
          setError(null)
        }
      } catch (e) {
        if (!stop) setError(e instanceof Error ? e.message : String(e))
      } finally {
        if (!stop) setLoading(false)
      }
    }, 300)
    setConfirming(false)
    setKey(newKey()) // a changed plan is a new approval
    return () => {
      stop = true
      window.clearTimeout(t)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project.id, question, ids, model, (chosen ?? []).join(','), focusKey])

  if (error) return <div className="rounded-md border border-[#F3C9C9] bg-[#FCEEEE] px-3 py-2 text-xs text-signal-rose">{error}</div>
  if (!plan) return <div className="flex items-center gap-2 rounded-md border border-line px-3 py-2 text-xs text-ink-500">{loading && <Loader2 className="size-3 animate-spin" />} The analysis plan appears when a question and sources are selected.</div>

  const selected = chosen ?? plan.modules.filter((m) => m.paid && m.status === 'planned').map((m) => m.key)
  const toggle = (k: string) => setChosen(selected.includes(k) ? selected.filter((x) => x !== k) : [...selected, k])
  const focused = !!plan.focus
  const withRepair = repair && !!plan.repairAvailable
  const approve = withRepair ? plan.repairMaxCostUsd ?? plan.maxCostUsd : plan.maxCostUsd
  const bad = !plan.withinCap || !plan.withinBudget || plan.requests === 0 || approve > plan.remainingBudgetUsd
  const shown = focused ? plan.modules.filter((m) => m.status !== 'not_selected') : plan.modules
  const run = async () => {
    if (!question) return
    setBusy(true)
    try {
      await runAnalysis({ question, questionId, sourceIds, model, provider: 'anthropic', confirmedMaxCostUsd: approve,
        workflow: focused ? { focus, repair: withRepair, idempotencyKey: key } : { modules: selected, repair: withRepair, idempotencyKey: key } })
    } catch {
      /* surfaced as a notice; the same key makes a retry of this request harmless */
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-3" data-workflow-plan>
      <div className="rounded-md border border-line bg-white">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line-soft px-3 py-2">
          <span className="eyebrow">Analysis plan · free, reviewed before any request</span>
          {loading && <Loader2 className="size-3 animate-spin text-ink-400" />}
        </div>
        {plan.focus && <ScopeBox scope={plan.focus} deliverables={plan.deliverables ?? []} />}
        <ul className="divide-y divide-line-soft">
          {shown.map((m) => {
            const meta = planMeta[m.status] ?? planMeta.planned
            const cov = m.coverage
            return (
              <li key={m.key} className="px-3 py-2" data-plan-module={m.key} data-plan-status={m.status}>
                <div className="flex items-start gap-2">
                  {m.paid && !focused ? (
                    <input type="checkbox" className="mt-0.5 accent-[#14917F]" aria-label={`Include ${m.label}`} checked={m.status === 'planned'} onChange={() => toggle(m.key)} />
                  ) : m.paid && m.status !== 'planned' ? (
                    <MinusCircle className="mt-0.5 size-3.5 shrink-0 text-ink-400" aria-hidden />
                  ) : (
                    <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-accent-600" aria-hidden />
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="text-[12.5px] font-semibold text-ink-900">{m.label}</span>
                      <span className={cn('rounded border px-1.5 py-px text-[10.5px] font-medium', meta.cls)}>{m.paid ? meta.label : 'Local · free'}</span>
                      {m.supporting && <span className="rounded border border-[#D6DAF7] bg-[#F5F6FD] px-1.5 py-px text-[10.5px] font-medium text-[#3B4BA8]" data-supporting>Supporting task</span>}
                    </div>
                    <p className="mt-0.5 text-[11.5px] leading-snug text-ink-600">{m.reasons.join(' ')}</p>
                    {cov && (
                      <p className="mt-0.5 text-[11px] text-ink-500">
                        {cov.passages != null && <>{cov.passages} relevant passages · </>}
                        {cov.documents} documents · <strong className="font-semibold text-ink-700">{cov.independentSources} independent source{cov.independentSources === 1 ? '' : 's'}</strong>
                        {m.tasks.length > 0 && <> · {m.tasks.length} request{m.tasks.length === 1 ? '' : 's'} at most</>}
                      </p>
                    )}
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
        <div className="grid grid-cols-3 gap-2 border-t border-line-soft px-3 py-2.5 text-center">
          <Stat label="AI requests (at most)" value={String(plan.requests)} />
          <Stat label="Maximum total cost" value={usd(plan.maxCostUsd)} strong />
          <Stat label="Per-analysis cap" value={usd(plan.perAnalysisCapUsd, 2)} />
        </div>
        <p className="border-t border-line-soft px-3 py-2 text-[11px] leading-relaxed text-ink-500">
          {plan.method} Independent sources count organisations, not documents: several reports from one publisher or research group count once. Requests that are not needed (for
          example a second company batch when few companies are found) are not sent and cost nothing. No request is ever retried automatically.
        </p>
        {plan.warnings.map((w) => (
          <p key={w} className="border-t border-line-soft px-3 py-2 text-xs text-signal-rose">
            {w}
          </p>
        ))}
        {plan.repairAvailable && (
          <label className="flex items-start gap-2 border-t border-line-soft px-3 py-2.5 text-[11.5px] leading-snug text-ink-700" data-repair-option>
            <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={repair} onChange={(e) => setRepair(e.target.checked)} />
            <span>
              <strong className="font-semibold text-ink-900">Allow one repair attempt per step (optional) · maximum {usd(plan.repairMaxCostUsd)}</strong>
              <span className="block text-ink-500">{plan.repairNote}</span>
            </span>
          </label>
        )}
      </div>
      {confirming ? (
        <div className="space-y-2.5 rounded-md border border-[#D6DAF7] bg-[#F5F6FD] p-3 text-xs leading-relaxed text-ink-700" role="dialog" aria-label="Approve the workflow">
          <div className="text-sm font-semibold text-ink-900">Approve up to {usd(approve)} for the complete analysis</div>
          <p>
            One approval runs every planned step to the end, in the background: you can leave this page. {plan.requests} small requests to {plan.modelLabel} at most
            {withRepair ? ', plus at most one repair request for a step that falls short' : ''}, one at a time. The whole approval is reserved now; each request is counted exactly before it is
            sent and is sent only if it still fits. Remaining overall budget after reserving: <strong className="tnum">{usd(plan.remainingBudgetUsd - approve)}</strong>.
          </p>
          <p className="text-ink-500">{sourceIds.length} documents (selected passages only) will be sent to the Anthropic API. Confirm they are public, synthetic or authorised for an external AI provider.</p>
          <div className="flex gap-2">
            <Button variant="accent" size="sm" disabled={busy} onClick={run} data-approve-workflow>
              {busy ? <Loader2 className="animate-spin" /> : <Play />} Approve and run · up to {usd(approve)}
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <Button variant="accent" size="md" className="w-full" disabled={disabled || bad || loading || !!activeRun} onClick={() => setConfirming(true)} data-review-workflow>
          <Play /> Review and approve the plan
        </Button>
      )}
    </div>
  )
}

/** What a focused analysis covers, what it does not assess, and what it delivers. */
export function ScopeBox({ scope, deliverables, compact }: { scope: AnalysisScope; deliverables?: string[]; compact?: boolean }) {
  return (
    <div className={cn('border-b border-line-soft bg-accent-50/40 px-3 py-2.5 text-[12px]', compact && 'rounded-md border')} data-scope>
      <div>
        <span className="font-semibold text-ink-900">Assessed: </span>
        {scope.selected.map((f) => f.label).join(' · ')}
      </div>
      {scope.notSelected.length > 0 && (
        <div className="mt-0.5 text-ink-500" data-not-assessed>
          <span className="font-medium">Not assessed (not selected): </span>
          {scope.notSelected.map((f) => f.label).join(' · ')}
        </div>
      )}
      {deliverables && deliverables.length > 0 && (
        <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11.5px] text-ink-600">
          {deliverables.map((d) => (
            <li key={d}>{d}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Stat({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div>
      <div className={cn('tnum text-[15px] text-ink-900', strong ? 'font-semibold' : 'font-medium')}>{value}</div>
      <div className="text-[10.5px] text-ink-500">{label}</div>
    </div>
  )
}

/* ------------------------------------------------------------ Task progress and costs */

export function useWorkflow(runId: string | null | undefined, live: boolean) {
  const [detail, setDetail] = useState<WorkflowDetail | null>(null)
  const [nonce, setNonce] = useState(0)
  useEffect(() => {
    if (!runId) return setDetail(null)
    let stop = false
    let timer = 0
    const tick = async () => {
      try {
        const d = await api.workflow(runId)
        if (stop) return
        setDetail(d)
        if (live && (d.status === 'running' || d.status === 'queued')) timer = window.setTimeout(tick, 1500)
      } catch {
        if (!stop) setDetail(null)
      }
    }
    tick()
    return () => {
      stop = true
      window.clearTimeout(timer)
    }
  }, [runId, live, nonce])
  return { detail, refresh: () => setNonce((n) => n + 1) }
}

export function TaskTable({ tasks }: { tasks: WorkflowTask[] }) {
  return (
    <div className="scroll-thin overflow-x-auto">
      <table className="w-full min-w-[620px] text-xs" data-task-table>
        <thead>
          <tr className="border-b border-line text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
            <th className="py-1.5 pr-3">Task</th>
            <th className="py-1.5 pr-3">Status</th>
            <th className="py-1.5 pr-3 text-right">Max cost</th>
            <th className="py-1.5 pr-3 text-right" title="All requests this task has made, across every approval">Actual cost (all requests)</th>
            <th className="py-1.5 text-right">Tokens in / out</th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => {
            const m = taskMeta[t.status] ?? taskMeta.planned
            return (
              <tr key={t.key} className="border-b border-line-soft align-top last:border-0" data-task={t.key} data-task-status={t.status}>
                <td className="py-1.5 pr-3">
                  <div className="font-medium text-ink-800">{t.label}</div>
                  {t.companies.length > 0 && <div className="text-[11px] text-ink-500">{t.companies.join(', ')}</div>}
                  {(t.note || t.problems.length > 0) && <div className="mt-0.5 max-w-[420px] text-[11px] leading-snug text-ink-500">{[t.note, ...t.problems].filter(Boolean).join(' ')}</div>}
                </td>
                <td className={cn('py-1.5 pr-3 font-medium', m.cls)}>
                  {(t.status === 'sending' || t.status === 'counting') && <Loader2 className="mr-1 inline size-3 animate-spin" />}
                  {m.label}
                  {t.attempts > 1 && <span className="block text-[10.5px] font-normal text-ink-400">{t.attempts} requests</span>}
                </td>
                <td className="tnum py-1.5 pr-3 text-right text-ink-600">{usd(t.maxCostUsd ?? t.estimatedMaxUsd, 5)}{t.maxCostUsd == null && <span className="text-ink-400">*</span>}</td>
                <td className="tnum py-1.5 pr-3 text-right font-semibold text-ink-900">
                  {t.attempts ? costLabel(t.costUsd, t.attempts) : '—'}
                  {t.countedAtMax && (
                    <span className="block text-[10.5px] font-normal text-[#9C3A5E]">
                      {t.status === 'uncertain' ? 'counted at maximum' : 'includes an earlier uncertain request at its maximum'}
                    </span>
                  )}
                </td>
                <td className="tnum py-1.5 text-right text-ink-500">{t.attempts ? `${t.inputTokens.toLocaleString()} / ${t.outputTokens.toLocaleString()}` : '—'}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p className="mt-1.5 text-[10.5px] text-ink-400">* Planned maximum (local estimate). Once a task is counted, its exact maximum from Anthropic&rsquo;s free token count is shown. Actual costs are calculated from Anthropic-reported tokens and are cumulative: a task that was resumed shows the total of all its requests.</p>
    </div>
  )
}

/** Live progress on the processing screen. */
export function WorkflowProgress({ runId }: { runId: string }) {
  const { detail } = useWorkflow(runId, true)
  if (!detail) return null
  const done = detail.tasks.filter((t) => !['queued', 'counting', 'sending'].includes(t.status)).length
  return (
    <section className="mt-5 rounded-lg border border-line bg-white p-5 shadow-panel" data-workflow-progress>
      <h2 className="text-sm font-semibold text-ink-900">
        Tasks · {done} of {detail.tasks.length} settled · {usd(detail.costUsd)} spent so far
      </h2>
      <p className="mb-3 mt-0.5 text-[12px] text-ink-500">Each task is saved as soon as it finishes. If one fails, the others continue where their inputs allow; nothing is retried automatically.</p>
      <TaskTable tasks={detail.tasks} />
    </section>
  )
}

/* ------------------------------------------------------------ Module checklist and resume */

export function WorkflowPanel({ compact }: { compact?: boolean }) {
  const { project, resumeWorkflow, activeRun, readOnly } = useWorkspace()
  const run = project.analysis?.run
  const wf = project.workflow
  const { detail, refresh } = useWorkflow(run?.analysisMode === 'workflow' ? run.id : null, false)
  const [open, setOpen] = useState(false)
  const [showTasks, setShowTasks] = useState(false)
  if (!wf || !run) return null
  const resumable = wf.modules.some((m) => m.resumable) || (detail?.tasks ?? []).some((t) => ['failed', 'uncertain', 'partial', 'skipped', 'budget', 'planned'].includes(t.status))
  return (
    <div data-workflow-panel data-outcome={wf.outcome}>
      <div className={cn('flex flex-wrap items-center gap-2 rounded-md border px-3 py-2 text-[12.5px]', wf.outcome === 'complete' ? 'border-accent-200 bg-accent-50 text-accent-800' : 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]')} data-outcome-banner>
        {wf.outcome === 'complete' ? <CheckCircle2 className="size-4" /> : <ShieldAlert className="size-4" />}
        <span className="font-semibold">
          {wf.outcome === 'complete' ? (wf.scope ? 'Analysis completed for the selected focus areas.' : 'Workflow completed: every relevant module ran.') : 'Incomplete analysis.'}
        </span>
        <span>
          {wf.outcome === 'complete'
            ? 'This is a software status, not an analyst review. Modules with insufficient evidence or limitations are marked below; nothing was filled in to look complete.'
            : `Not completed: ${wf.incompleteModules.join(', ')}. Verified results of the other modules are kept.`}
        </span>
      </div>
      {wf.scope && (
        <div className="mt-3">
          <ScopeBox scope={wf.scope} compact />
        </div>
      )}
      <ul className={cn('mt-3 grid gap-2', compact ? 'sm:grid-cols-2' : 'sm:grid-cols-2 xl:grid-cols-3')}>
        {wf.modules.filter((m) => m.status !== 'not_selected').map((m) => (
          <ModuleRow key={m.key} m={m} compact={compact} />
        ))}
      </ul>
      {(project.evidenceGaps?.length ?? 0) > 0 && !compact && (
        <div className="mt-4">
          <div className="eyebrow mb-1.5">Evidence gaps reported by the modules</div>
          <ul className="grid gap-1 text-[12px] text-ink-700 sm:grid-cols-2">
            {project.evidenceGaps!.map((g, i) => (
              <li key={i} className="flex gap-2">
                <span className="mt-1.5 size-1 shrink-0 rounded-full bg-ink-400" aria-hidden />
                <span>
                  {g.text} <span className="text-ink-400">({wf.modules.find((m) => m.key === g.module)?.label ?? g.module})</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {project.aiLimitations && !compact && (
        <p className="mt-3 text-[12px] text-ink-600" data-ai-limitations>
          <span className="font-semibold">AI-stated limitations:</span> <CorrectedText text={project.aiLimitations} corrections={correctionsFor(project.corrections, 'aiLimitations')} />
        </p>
      )}
      {!compact && (
        <div className="mt-3">
          <CorrectionsPanel />
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {detail && (
          <span className="text-[11.5px] text-ink-500">
            Spent on this analysis (all approvals): <strong className="tnum text-ink-800">{usd(detail.runSpentUsd)}</strong> of the {usd(detail.perAnalysisCapUsd, 2)} per-analysis cap · {detail.approvals.length} approval{detail.approvals.length === 1 ? '' : 's'}
          </span>
        )}
        <span className="ml-auto flex gap-2">
          {detail && !compact && (
            <Button size="sm" variant="ghost" onClick={() => setShowTasks(!showTasks)} data-show-tasks>
              {showTasks ? 'Hide tasks' : 'Tasks and costs'}
            </Button>
          )}
          {resumable && !readOnly && !project.analysis?.historical && (
            <Button size="sm" variant="primary" disabled={!!activeRun} onClick={() => setOpen(true)} data-open-resume>
              <RotateCcw /> Resume unfinished tasks
            </Button>
          )}
        </span>
      </div>
      {showTasks && detail && <div className="mt-3"><TaskTable tasks={detail.tasks} /></div>}
      {open && <ResumeDialog runId={run.id} onClose={() => { setOpen(false); refresh() }} onResume={resumeWorkflow} />}
    </div>
  )
}

/** Module status, tasks and the Resume button for one workflow run, from its saved task record alone. Used on the run
 *  screen, so a run that produced nothing verified (for example when its first task failed) can still be resumed. */
export function WorkflowRecovery({ runId }: { runId: string }) {
  const { resumeWorkflow, activeRun } = useWorkspace()
  const { detail, refresh } = useWorkflow(runId, false)
  const [open, setOpen] = useState(false)
  const [showTasks, setShowTasks] = useState(true)
  if (!detail) return <Loader2 className="size-4 animate-spin text-ink-400" />
  const resumable = detail.status !== 'running' && detail.status !== 'queued' && detail.outcome !== 'complete'
    && detail.tasks.some((t) => ['failed', 'uncertain', 'partial', 'skipped', 'budget', 'planned'].includes(t.status))
  return (
    <div data-workflow-recovery={runId}>
      <ul className="grid gap-2 sm:grid-cols-2">
        {detail.modules.filter((m) => m.status !== 'not_selected').map((m) => (
          <ModuleRow key={m.key} m={m} />
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <span className="text-[11.5px] text-ink-500">
          Spent on this analysis: <strong className="tnum text-ink-800">{usd(detail.runSpentUsd)}</strong> of the {usd(detail.perAnalysisCapUsd, 2)} per-analysis cap · {detail.approvals.length} approval{detail.approvals.length === 1 ? '' : 's'}
        </span>
        <span className="ml-auto flex gap-2">
          <Button size="sm" variant="ghost" onClick={() => setShowTasks(!showTasks)}>
            {showTasks ? 'Hide tasks' : 'Tasks and costs'}
          </Button>
          {resumable && (
            <Button size="sm" variant="primary" disabled={!!activeRun} onClick={() => setOpen(true)} data-open-resume>
              <RotateCcw /> Resume unfinished tasks
            </Button>
          )}
        </span>
      </div>
      {open && <ResumeDialog runId={runId} onClose={() => { setOpen(false); refresh() }} onResume={resumeWorkflow} />}
      {showTasks && <div className="mt-3"><TaskTable tasks={detail.tasks} /></div>}
    </div>
  )
}

/** Shown on every page while the project's latest workflow run is incomplete or produced nothing verified. */
export function RecoverableRunBanner() {
  const { project, activeRun, readOnly } = useWorkspace()
  const latest = project.analysis?.latestRun
  if (!latest || latest.analysisMode !== 'workflow' || activeRun || readOnly) return null
  const nothing = latest.status === 'failed'
  if (!nothing && !(latest.status === 'completed' && latest.outcome === 'incomplete')) return null
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-[#F0DDB4] bg-[#FBF3E3] px-6 py-2 text-[12.5px] text-[#8A5D0A]" data-recoverable-run={latest.id}>
      <ShieldAlert className="size-4 shrink-0" aria-hidden />
      <span>
        <strong className="font-semibold">{latest.label} is {nothing ? 'incomplete: no verified result yet' : 'incomplete'}.</strong> Its saved tasks are kept; the unfinished ones can be resumed under a new
        approval. Completed tasks are not charged again.
      </span>
      <Link to={`/run/${latest.id}`} className="ml-auto font-semibold underline underline-offset-2 hover:text-[#6B4708]" data-open-recovery>
        Review and resume
      </Link>
    </div>
  )
}

function ModuleRow({ m, compact }: { m: WorkflowModule; compact?: boolean }) {
  const meta = moduleMeta[m.status] ?? moduleMeta.not_started
  const counts = Object.entries(m.counts).filter(([, v]) => v > 0)
  return (
    <li className="rounded-md border border-line px-3 py-2" data-module={m.key} data-module-status={m.status}>
      <div className="flex items-start gap-2">
        <meta.icon className={cn('mt-0.5 size-4 shrink-0', meta.cls)} aria-hidden />
        <div className="min-w-0">
          <div className="text-[12.5px] font-semibold leading-snug text-ink-900">{m.label}</div>
          <div className={cn('text-[11.5px] font-medium', meta.cls)}>{meta.label}</div>
          {counts.length > 0 && <div className="text-[11px] text-ink-500">{counts.map(([k, v]) => `${v} ${k.replace(/([A-Z])/g, ' $1').toLowerCase()}`).join(' · ')}</div>}
          {!compact && m.notes.length > 0 && <p className="mt-0.5 line-clamp-3 text-[11px] leading-snug text-ink-500" title={m.notes.join(' ')}>{m.notes.join(' ')}</p>}
        </div>
      </div>
    </li>
  )
}

function ResumeDialog({ runId, onClose, onResume }: { runId: string; onClose: () => void; onResume: (id: string, b: { includeUncertain: boolean; refresh: boolean; confirmedMaxCostUsd: number; idempotencyKey: string }) => Promise<unknown> }) {
  const [includeUncertain, setIncludeUncertain] = useState(false)
  const [refreshSynthesis, setRefreshSynthesis] = useState(true)
  const [plan, setPlan] = useState<ResumePlan | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const key = useMemo(newKey, [includeUncertain, refreshSynthesis])
  useEffect(() => {
    api.resumePlan(runId, { includeUncertain, refresh: refreshSynthesis }).then(setPlan, (e) => setError(e instanceof Error ? e.message : String(e)))
  }, [runId, includeUncertain, refreshSynthesis])
  const go = async () => {
    if (!plan) return
    setBusy(true)
    try {
      await onResume(runId, { includeUncertain, refresh: refreshSynthesis, confirmedMaxCostUsd: plan.maxCostUsd, idempotencyKey: key })
      onClose()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-3 space-y-2.5 rounded-md border border-[#D6DAF7] bg-[#F5F6FD] p-3 text-xs leading-relaxed text-ink-700" role="dialog" aria-label="Resume the workflow" data-resume-dialog>
      <div className="text-sm font-semibold text-ink-900">Resume unfinished tasks</div>
      {error && <p className="text-signal-rose">{error}</p>}
      {!plan ? (
        !error && <Loader2 className="size-4 animate-spin text-ink-400" />
      ) : (
        <>
          <ul className="space-y-1">
            {plan.tasks.map((t) => (
              <li key={t.key} className="flex gap-2" data-resume-task={t.key}>
                <span className="min-w-0 flex-1">
                  <span className="font-medium text-ink-900">{t.label}</span> <span className="text-ink-500">· {t.reason}</span>
                </span>
                <span className="tnum shrink-0 text-ink-600">≤ {usd(t.maxCostUsd, 5)}</span>
              </li>
            ))}
            {plan.tasks.length === 0 && (
              <li className="text-ink-500" data-nothing-to-resume>
                {plan.uncertainTasks.length && !includeUncertain ? 'Every remaining task depends on a request whose billing is uncertain. Tick the acknowledgement below to continue.' : 'Nothing to resume with these options.'}
              </li>
            )}
          </ul>
          {plan.uncertainTasks.length > 0 && (
            <label className="flex items-start gap-2 rounded border border-[#F0DDB4] bg-[#FBF3E3] p-2 text-[#8A5D0A]" data-uncertain-ack>
              <input type="checkbox" checked={includeUncertain} onChange={(e) => setIncludeUncertain(e.target.checked)} className="mt-0.5 accent-[#B7791F]" data-include-uncertain />
              <span>
                I acknowledge that {plan.uncertainTasks.length === 1 ? 'this request' : `these ${plan.uncertainTasks.length} requests`} may already have been billed
                {plan.uncertainLabels?.length ? ` (${plan.uncertainLabels.join('; ')})` : ''}: each was counted at its maximum. Re-send {plan.uncertainTasks.length === 1 ? 'it' : 'them'}. Leave unticked to avoid paying twice.
              </span>
            </label>
          )}
          {!includeUncertain && (plan.waiting?.length ?? 0) > 0 && (
            <p className="text-[11.5px] text-ink-500" data-waiting>
              Not offered until the uncertain {plan.uncertainTasks.length === 1 ? 'task is' : 'tasks are'} included: {plan.waiting!.map((w) => w.label).join('; ')}.
            </p>
          )}
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={refreshSynthesis} onChange={(e) => setRefreshSynthesis(e.target.checked)} className="mt-0.5 accent-[#14917F]" />
            <span>Refresh the completed synthesis (cross-source, strategy, executive summary) so it includes the newly completed results.</span>
          </label>
          <p>
            Completed tasks are not sent again. This run has committed <strong className="tnum">{usd(plan.runSpentUsd)}</strong>; up to <strong className="tnum">{usd(plan.capRoomUsd)}</strong> more fits within the{' '}
            {usd(plan.perAnalysisCapUsd, 2)} per-analysis cap.
          </p>
          <div className="flex gap-2">
            <Button variant="accent" size="sm" disabled={busy || !plan.tasks.length || !plan.withinCap} onClick={go} data-approve-resume>
              {busy ? <Loader2 className="animate-spin" /> : <Play />} Approve and resume · up to {usd(plan.maxCostUsd)}
            </Button>
            <Button variant="ghost" size="sm" onClick={onClose}>
              Cancel
            </Button>
          </div>
        </>
      )}
    </div>
  )
}

/* ------------------------------------------------------------ Like-for-like benchmark */

export function BenchmarkView({ onSelect }: { onSelect?: (s: Selection) => void }) {
  const { project } = useWorkspace()
  const b = project.benchmark
  if (!b) return null
  return (
    <div className="space-y-4" data-benchmark>
      {b.groups.length === 0 ? (
        <p className="text-sm text-ink-600" data-benchmark-empty>
          {b.facts.length === 0
            ? 'No benchmark figures were extracted: the benchmarking tasks did not run to completion (see Analysis modules). This is not a finding about the companies.'
            : 'No like-for-like comparison could be verified: the documents report companies\u2019 figures for different metrics, units, periods or geographies.'}
        </p>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {b.groups.map((g) => (
            <GroupChart key={g.id} g={g} onSelect={onSelect} />
          ))}
        </div>
      )}
      {(b.suppliers?.length ?? 0) > 0 && (
        <p className="text-[12px] text-ink-600" data-benchmark-suppliers>
          <span className="font-semibold">Not compared (suppliers, not direct competitors):</span>{' '}
          {b.suppliers!.map((s) => `${s.name}${s.basis ? ` (${s.basis})` : ''}`).join('; ')}.
        </p>
      )}
      {(b.notAssessed?.length ?? 0) > 0 && (
        <p className="text-[12px] text-ink-600" data-not-assessed>
          <span className="font-semibold">Named in the documents but not assessed (too little evidence):</span>{' '}
          {b.notAssessed!.map((x) => `${x.company}${x.reason ? ` (${x.reason})` : ''}`).join('; ')}.
        </p>
      )}
      {(b.notComparable.length > 0 || b.missing.length > 0) && (
        <div>
          <div className="eyebrow mb-1.5">Not compared, and why</div>
          <div className="scroll-thin overflow-x-auto">
            <table className="w-full min-w-[560px] text-xs" data-not-comparable>
              <thead>
                <tr className="border-b border-line text-left text-[10.5px] font-semibold uppercase tracking-wide text-ink-500">
                  <th className="py-1.5 pr-3">Company</th>
                  <th className="py-1.5 pr-3">Metric</th>
                  <th className="py-1.5 pr-3">Stated value</th>
                  <th className="py-1.5">Reason</th>
                </tr>
              </thead>
              <tbody>
                {b.notComparable.map((x) => (
                  <tr key={x.factId} className="border-b border-line-soft align-top">
                    <td className="py-1.5 pr-3 font-medium text-ink-800">{x.company}</td>
                    <td className="py-1.5 pr-3 text-ink-700">
                      {x.metric} <span className="text-ink-400">· {x.period || 'period not stated'} · {x.geography || 'geography not stated'}</span>
                    </td>
                    <td className="tnum py-1.5 pr-3 text-ink-700">
                      {onSelect && x.competitorId ? (
                        <button type="button" className="underline decoration-dotted underline-offset-2 hover:text-accent-700" onClick={() => onSelect({ kind: 'competitor', id: x.competitorId })}>
                          {x.display}
                        </button>
                      ) : (
                        x.display
                      )}
                    </td>
                    <td className="py-1.5 text-ink-500">{x.reason}</td>
                  </tr>
                ))}
                {b.missing.map((x, i) => (
                  <tr key={`m${i}`} className="border-b border-line-soft align-top">
                    <td className="py-1.5 pr-3 font-medium text-ink-800">{x.company}</td>
                    <td className="py-1.5 pr-3 text-ink-700">{x.metric}</td>
                    <td className="py-1.5 pr-3 text-ink-400">—</td>
                    <td className="py-1.5 text-ink-500">Insufficient evidence: {x.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {(project.insightDetails?.length ?? 0) > 0 && (
        <div>
          <div className="eyebrow mb-1.5">AI interpretation of the source-checked benchmark</div>
          <ul className="space-y-1">
            {project.insightDetails!.map((i) => (
              <li key={i.text} className="text-[12.5px] leading-snug text-ink-800">
                {i.text} <span className="text-[11px] text-ink-400">(comparison {i.group})</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** One like-for-like comparison: same metric, unit, period and geography. Bars only for non-negative values from verified cells. */
function GroupChart({ g, onSelect }: { g: BenchmarkGroup; onSelect?: (s: Selection) => void }) {
  const vals = g.cells.filter((c) => c.value != null).map((c) => c.value as number)
  const max = Math.max(...vals, 0)
  const bars = vals.length >= 2 && vals.every((v) => v >= 0) && max > 0
  const cells = [...g.cells].sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity))
  return (
    <figure className="rounded-md border border-line p-3" data-benchmark-group={g.id}>
      <figcaption>
        <div className="text-[13px] font-semibold text-ink-900">{g.metric}</div>
        <div className="text-[11px] text-ink-500">
          {g.unit} · {g.period} · {g.geography}
          {g.direction !== 'neither' && <> · {g.direction === 'higher' ? 'higher' : 'lower'} is favourable</>}
        </div>
      </figcaption>
      <ul className="mt-3 space-y-2">
        {cells.map((c) => (
          <li key={c.id} data-benchmark-cell={c.id}>
            <div className="flex items-baseline gap-2 text-[12px]">
              <span className="min-w-0 flex-1 truncate font-medium text-ink-800">{c.company}</span>
              <button
                type="button"
                className="tnum font-semibold text-ink-900 hover:text-accent-700"
                title={`${c.text}${c.basis ? ` (basis: ${c.basis})` : ''} · Sources ${c.sourceIds.join(', ')}`}
                onClick={() => onSelect?.({ kind: 'competitor', id: c.competitorId })}
              >
                {c.display}
              </button>
              {c.rankLabel && <span className="w-[150px] text-right text-[10.5px] font-medium text-ink-600" data-rank>{rankText(c, g.marketContext?.label)}</span>}
              {c.conflict && <span className="text-[10.5px] font-medium text-[#9C3A5E]">conflicting values</span>}
            </div>
            {bars && c.value != null && (
              <div className="mt-1 h-2 rounded-full bg-canvas" aria-hidden>
                <div className="h-2 rounded-full bg-accent-500" style={{ width: `${Math.max(2, (100 * c.value) / max)}%` }} />
              </div>
            )}
          </li>
        ))}
      </ul>
      {g.marketContext && (
        <p className="mt-2 text-[11px] text-ink-700" data-market-context>
          <span className="font-semibold">Market-wide context:</span> {g.marketContext.note} Companies above or below it are marked; this context changes how growth should be read.
        </p>
      )}
      {g.smallBaseNote && (
        <p className="mt-1 text-[11px] text-[#8A5D0A]" data-small-base>
          {g.smallBaseNote}
        </p>
      )}
      {g.notes.map((n) => (
        <p key={n} className="mt-2 text-[11px] text-[#8A5D0A]">
          {n}
        </p>
      ))}
      {cells.some((c) => c.tableRow) && (
        <details className="mt-2 text-[10.5px] text-ink-500">
          <summary className="cursor-pointer">Source table rows ({cells[0]?.tableHeader ? 'columns: ' + cells.find((c) => c.tableHeader)?.tableHeader : 'as printed'})</summary>
          <ul className="mt-1 space-y-0.5 font-mono">
            {cells.filter((c) => c.tableRow).map((c) => <li key={c.id}>{c.tableRow}</li>)}
          </ul>
        </details>
      )}
      <p className="mt-2 text-[10.5px] text-ink-400">Values as stated in the cited passages; Meridian Intelligence does not compute or convert them. Ranks compare only these cells{g.direction !== 'neither' ? ` (${g.direction} is favourable)` : ''}; they are not a judgement of overall performance.</p>
    </figure>
  )
}

/* ------------------------------------------------------------ Finding evidence quality */

export function EvidenceQuality({ finding: f }: { finding: Finding }) {
  const ind = f.independence
  const checks = (f.checks ?? []).filter((c) => c.kind !== 'unsupported_figure') // figures have their own flag
  if (!ind && !checks.length) return null
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-1.5" data-evidence-quality={f.id}>
      {ind && ind.documents > 0 && (
        <span
          className={cn('rounded border px-1.5 py-px text-[10.5px] font-medium', ind.independent >= 2 ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A]')}
          title={ind.groups.map((g) => `${g.label}: ${g.sourceIds.join(', ')}`).join(' · ')}
          data-independence={ind.independent}
        >
          {ind.documents} doc{ind.documents === 1 ? '' : 's'} · {ind.independent} independent source{ind.independent === 1 ? '' : 's'}
        </span>
      )}
      {f.period && <span className="rounded border border-line px-1.5 py-px text-[10.5px] text-ink-600">{f.period}</span>}
      {checks
        .filter((c) => c.kind !== 'single_source')
        .map((c) => (
          <span key={c.kind} className="inline-flex items-center gap-1 text-[10.5px] text-[#8A5D0A]" data-check={c.kind}>
            <AlertTriangle className="size-3" aria-hidden /> {c.text}
          </span>
        ))}
    </div>
  )
}
