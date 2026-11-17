// Grand Synthesis (Combine analyses): pick completed analyses of this project, review the free synthesis plan (areas
// covered and missing, warnings, tasks, maximum cost), approve once. The original analyses are only read, never re-run
// or changed; the synthesis is saved as a new analysis of the project.
import { AlertTriangle, CheckCircle2, Combine, Loader2, MinusCircle, Play } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type SynthesisCandidate, type WorkflowPlan } from '@/lib/api'
import { FOCUS_AREAS } from '@/lib/focus'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Panel } from '@/components/ui/primitives'
import { ScopeBox } from '@/components/visual/workflow'
import { ProjectPicker } from '@/components/shared/ProjectPicker'

const usd = (n: number | null | undefined, d = 4) => (n == null ? '—' : `$${n.toFixed(d)}`)
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)
const day = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—')

export default function CombineAnalyses() {
  const { project, isLive, readOnly, activeRun, backend, runSynthesis } = useWorkspace()
  const [list, setList] = useState<SynthesisCandidate[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const [plan, setPlan] = useState<WorkflowPlan | null>(null)
  const [planError, setPlanError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [repair, setRepair] = useState(false)
  const [busy, setBusy] = useState(false)
  const [key, setKey] = useState(newKey)

  useEffect(() => {
    if (!isLive) return
    api.synthesisCandidates(project.id).then(
      (r) => {
        setList(r.analyses)
        setPicked(r.analyses.filter((a) => a.selectedByDefault).map((a) => a.runId))
        setError(null)
      },
      (e) => setError(e instanceof Error ? e.message : String(e)),
    )
  }, [project.id, isLive, activeRun?.status])

  // Any change to the selection withdraws the plan: a new plan is a new approval.
  useEffect(() => {
    setPlan(null)
    setPlanError(null)
    setConfirming(false)
    setKey(newKey())
  }, [picked.join(',')])

  const chosen = useMemo(() => (list ?? []).filter((a) => picked.includes(a.runId)), [list, picked])
  const covered = useMemo(() => new Set(chosen.flatMap((a) => a.focus)), [chosen])
  const legacyPicked = chosen.some((a) => a.legacy)

  if (!isLive)
    return <Shell><p className="text-sm text-ink-600">Select a project above to combine its analyses. Demonstration projects cannot be combined.</p></Shell>
  if (error) return <Shell><p className="text-sm text-signal-rose">{error}</p></Shell>
  if (!list) return <Shell><Loader2 className="size-4 animate-spin text-ink-400" /></Shell>
  const eligible = list.filter((a) => a.eligible).map((a) => a.runId)

  const review = async () => {
    setLoading(true)
    try {
      setPlan(await api.synthesisPlan(project.id, { runIds: picked }))
      setPlanError(null)
    } catch (e) {
      setPlanError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }
  const withRepair = repair && !!plan?.repairAvailable
  const approve = plan ? (withRepair ? plan.repairMaxCostUsd ?? plan.maxCostUsd : plan.maxCostUsd) : 0
  const bad = !plan || !plan.withinCap || !plan.withinBudget || approve > plan.remainingBudgetUsd
  const run = async () => {
    setBusy(true)
    try {
      await runSynthesis({ runIds: picked, confirmedMaxCostUsd: approve, idempotencyKey: key, repair: withRepair })
    } catch {
      /* surfaced as a notice; the same key makes a repeated request harmless */
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      <Panel className="p-4">
        <div className="flex items-baseline justify-between gap-2">
          <h2 className="text-sm font-semibold text-ink-900">2 · Choose completed analyses of “{project.name}” <span className="font-mono text-xs font-normal text-ink-500">· {project.code}</span></h2>
          <span className="flex items-center gap-3 text-xs text-ink-500">
            {eligible.length > 1 && !readOnly && (
              <button type="button" className="font-medium text-accent-700 hover:underline" data-select-all-eligible
                onClick={() => setPicked(picked.length === eligible.length ? [] : eligible)}>
                {picked.length === eligible.length ? 'Clear' : `Select all ${eligible.length} eligible`}
              </button>
            )}
            {picked.length} selected
          </span>
        </div>
        <p className="mt-0.5 text-xs text-ink-500">
          Only analyses saved in this project (ID <span className="font-mono">{project.id}</span>) are listed and can be combined; analyses of other projects, even with the same
          name, never are. Unfinished, failed and earlier Grand Synthesis runs are excluded, with the reason shown.
        </p>
        <ul className="mt-3 space-y-1.5" data-candidates>
          {list.length === 0 && <li className="text-sm text-ink-500">This project has no analyses yet.</li>}
          {list.map((a) => {
            const on = picked.includes(a.runId)
            return (
              <li key={a.runId}>
                <label className={cn('flex gap-3 rounded-md border px-3 py-2', !a.eligible ? 'border-line bg-canvas opacity-75' : on ? 'border-accent-300 bg-accent-50/50' : 'border-line hover:border-line-strong')} data-candidate={a.runId}>
                  <input
                    type="checkbox"
                    className="mt-1 accent-[#14917F]"
                    disabled={!a.eligible || readOnly}
                    checked={on}
                    onChange={() => setPicked(on ? picked.filter((x) => x !== a.runId) : [...picked, a.runId])}
                  />
                  <span className="min-w-0 flex-1 text-xs">
                    <span className="flex flex-wrap items-center gap-x-2">
                      <span className="font-mono font-semibold text-ink-800">{a.label}</span>
                      <span className="font-medium text-ink-900">{a.kind === 'synthesis' ? 'Grand Synthesis' : a.focus.length ? a.focus.join(' · ') : 'Full analysis (earlier version)'}</span>
                      <span className="text-ink-500">{day(a.completedAt)}</span>
                      <span className={cn('rounded border px-1.5 py-px text-[10.5px] font-medium', a.status === 'completed' ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-line bg-canvas text-ink-600')} data-candidate-status>
                        {a.status === 'completed' ? (a.outcome === 'incomplete' ? 'Completed · partly' : 'Completed') : a.status === 'failed' ? 'Failed' : a.status === 'running' || a.status === 'queued' ? 'Running' : a.status}
                      </span>
                      {a.eligible && <span className="text-ink-500">{a.findings} verified findings{a.competitors ? ` · ${a.competitors} companies` : ''}</span>}
                    </span>
                    <span className="mt-0.5 block truncate text-ink-600" title={a.question}>{a.question}</span>
                    {!a.eligible && <span className="mt-0.5 block text-[#8A5D0A]">Not combinable: {a.reason}</span>}
                    {a.note && <span className="mt-0.5 block text-[#8A5D0A]">{a.note}</span>}
                    {a.incompleteModules.length > 0 && <span className="mt-0.5 block text-ink-500">Incomplete modules: {a.incompleteModules.join(', ')}</span>}
                  </span>
                </label>
              </li>
            )
          })}
        </ul>
        <div className="mt-3 rounded-md border border-line bg-canvas px-3 py-2 text-xs" data-coverage-preview>
          <div className="font-semibold text-ink-800">Focus areas covered by the selection</div>
          <div className="mt-1 flex flex-wrap gap-1.5">
            {FOCUS_AREAS.map((f) => {
              const has = covered.has(f.label)
              return (
                <span key={f.id} className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5', has ? 'border-accent-300 bg-white text-accent-800' : 'border-line text-ink-400')}>
                  {has ? <CheckCircle2 className="size-3" /> : <MinusCircle className="size-3" />} {f.label}
                </span>
              )
            })}
          </div>
          {legacyPicked && <p className="mt-1 text-ink-500">An earlier analysis without focus areas is selected: its areas are taken from its findings.</p>}
        </div>
        <Button className="mt-3 w-full" variant="primary" disabled={picked.length < 2 || loading || readOnly || !!activeRun} onClick={review} data-review-synthesis>
          {loading ? <Loader2 className="animate-spin" /> : <Combine />} {picked.length < 2 ? 'Select at least two analyses' : 'Review the synthesis plan (free)'}
        </Button>
        {planError && <p className="mt-2 text-xs text-signal-rose">{planError}</p>}
      </Panel>

      {plan && (
        <Panel className="mt-5 overflow-hidden" data-synthesis-plan>
          <div className="border-b border-line-soft px-4 py-3">
            <h2 className="text-sm font-semibold text-ink-900">3 · Synthesis plan · nothing has been sent</h2>
            <p className="mt-0.5 text-xs text-ink-500">
              {plan.importedFindings} verified findings from {plan.synthesis?.sources.length} analyses, re-checked against the documents
              {plan.synthesis?.duplicatesMerged ? `; ${plan.synthesis.duplicatesMerged} duplicates merged and counted once` : ''}. The original analyses are not re-run or changed.
            </p>
          </div>
          {plan.focus && <ScopeBox scope={plan.focus} deliverables={plan.deliverables ?? []} />}
          <ul className="divide-y divide-line-soft">
            {plan.modules.filter((m) => m.status !== 'not_selected').map((m) => (
              <li key={`${m.key}-${m.label}`} className="px-4 py-2 text-xs">
                <span className="font-semibold text-ink-900">{m.label}</span>
                <span className={cn('ml-2 rounded border px-1.5 py-px text-[10.5px] font-medium', m.paid ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-line bg-canvas text-ink-600')}>
                  {m.paid ? 'AI request' : 'Imported · free'}
                </span>
                <p className="mt-0.5 text-ink-600">{m.reasons.join(' ')}</p>
              </li>
            ))}
          </ul>
          <div className="grid grid-cols-3 gap-2 border-t border-line-soft px-4 py-2.5 text-center">
            <Stat label="AI requests (at most)" value={String(plan.requests)} />
            <Stat label="Maximum total cost" value={usd(plan.maxCostUsd)} strong />
            <Stat label="Per-analysis cap" value={usd(plan.perAnalysisCapUsd, 2)} />
          </div>
          {plan.warnings.map((w) => (
            <p key={w} className="flex gap-1.5 border-t border-line-soft px-4 py-2 text-xs text-[#8A5D0A]">
              <AlertTriangle className="mt-px size-3.5 shrink-0" /> {w}
            </p>
          ))}
          {plan.repairAvailable && (
            <label className="flex items-start gap-2 border-t border-line-soft px-4 py-2.5 text-[11.5px] text-ink-700">
              <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={repair} onChange={(e) => setRepair(e.target.checked)} />
              <span>
                <strong className="font-semibold text-ink-900">Allow one repair attempt per step (optional) · maximum {usd(plan.repairMaxCostUsd)}</strong>
                <span className="block text-ink-500">{plan.repairNote}</span>
              </span>
            </label>
          )}
          <div className="border-t border-line-soft p-4">
            {confirming ? (
              <div className="space-y-2.5 rounded-md border border-[#D6DAF7] bg-[#F5F6FD] p-3 text-xs leading-relaxed text-ink-700" role="dialog" aria-label="Approve the Grand Synthesis">
                <div className="text-sm font-semibold text-ink-900">Approve up to {usd(approve)} for this Grand Synthesis</div>
                <p>
                  One approval runs every synthesis step to the end in the background. Each request is counted exactly before it is sent and sent only if it still fits. Remaining budget after
                  reserving: <strong className="tnum">{usd(plan.remainingBudgetUsd - approve)}</strong>. Verified findings and the passages they cite are sent to the Anthropic API.
                </p>
                <div className="flex gap-2">
                  <Button variant="accent" size="sm" disabled={busy} onClick={run} data-approve-synthesis>
                    {busy ? <Loader2 className="animate-spin" /> : <Play />} Approve and run · up to {usd(approve)}
                  </Button>
                  <Button variant="ghost" size="sm" onClick={() => setConfirming(false)}>
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <Button variant="accent" className="w-full" disabled={bad || !backend.config?.aiConfigured || !!activeRun || readOnly} onClick={() => setConfirming(true)} data-confirm-synthesis>
                <Play /> Approve the Grand Synthesis
              </Button>
            )}
          </div>
        </Panel>
      )}
    </Shell>
  )
}

function Shell({ children }: { children: React.ReactNode }) {
  const { project, isLive, setProjectId, activeRun } = useWorkspace()
  return (
    <div className="min-h-full bg-paper">
      <div className="border-b border-line bg-white">
        <div className="mx-auto max-w-[920px] px-4 py-5 sm:px-6">
          <div className="eyebrow text-accent-700">Grand Synthesis · {project.name}</div>
          <h1 className="mt-1 text-[19px] font-semibold text-ink-900">Combine analyses</h1>
          <p className="mt-1 text-sm text-ink-500">
            Combine completed analyses of this project (for example a consumer, a product, a competitor and a pricing analysis) into one consolidated Intelligence Brief. Original
            citations are kept and re-checked; duplicated evidence counts once. See the <Link to="/library" className="text-accent-700 hover:underline">Intelligence Library</Link> for every saved analysis.
          </p>
        </div>
      </div>
      <div className="mx-auto max-w-[920px] px-4 py-6 sm:px-6">
        <Panel className="mb-5 p-4" data-combine-project>
          <h2 className="text-sm font-semibold text-ink-900">1 · Select the project</h2>
          <p className="mb-2 mt-0.5 text-xs text-ink-500">The Grand Synthesis combines analyses of this one project and is saved in it.</p>
          <ProjectPicker
            allowCreate={false}
            disabled={!!activeRun}
            placeholder="Search projects by name, code or ID"
            selectedNote="Selected project · the Grand Synthesis is saved here"
            value={isLive ? { kind: 'existing', id: project.id } : null}
            onChange={(c) => c?.kind === 'existing' && setProjectId(c.id)}
          />
        </Panel>
        {children}
      </div>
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
