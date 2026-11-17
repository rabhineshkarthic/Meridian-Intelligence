// Grand Synthesis (Combine analyses): pick completed analyses of this project, review the free synthesis plan (areas
// covered and missing, warnings, tasks, maximum cost), approve once. The original analyses are only read, never re-run
// or changed; the synthesis is saved as a new analysis of the project.
import { AlertTriangle, CheckCircle2, Combine, FolderInput, Layers, Loader2, MinusCircle, Play, ShieldCheck, XCircle } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type MatchingProjects, type SynthesisCandidate, type WorkflowPlan, type WorkspacePreview } from '@/lib/api'
import { FOCUS_AREAS } from '@/lib/focus'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Panel } from '@/components/ui/primitives'
import { ScopeBox } from '@/components/visual/workflow'
import { ProjectPicker } from '@/components/shared/ProjectPicker'

const usd = (n: number | null | undefined, d = 4) => (n == null ? '—' : `$${n.toFixed(d)}`)
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)
// Analyses chosen in "Combine analyses from matching projects", preselected once their consolidated workspace opens.
const PRESELECT = 'meridian.combine.preselect'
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
  const [workspace, setWorkspace] = useState(false)
  const [question, setQuestion] = useState('')
  const [recs, setRecs] = useState<number | null>(null)

  useEffect(() => {
    if (!isLive) return
    api.synthesisCandidates(project.id).then(
      (r) => {
        setList(r.analyses)
        setWorkspace(!!r.workspace)
        let pre: { projectId: string; runIds: string[] } | null = null
        try {
          pre = JSON.parse(sessionStorage.getItem(PRESELECT) || 'null')
        } catch {
          pre = null
        }
        const eligibleIds = new Set(r.analyses.filter((a) => a.eligible).map((a) => a.runId))
        setPicked(pre?.projectId === project.id ? pre.runIds.filter((id) => eligibleIds.has(id)) : r.analyses.filter((a) => a.selectedByDefault).map((a) => a.runId))
        setError(null)
      },
      (e) => setError(e instanceof Error ? e.message : String(e)),
    )
  }, [project.id, isLive, activeRun?.status])

  // Any change to the selection or the options withdraws the plan: a new plan is a new approval.
  useEffect(() => {
    setPlan(null)
    setPlanError(null)
    setConfirming(false)
    setKey(newKey())
  }, [picked.join(','), question, recs])
  const options = { ...(question.trim() ? { question: question.trim() } : {}), ...(recs ? { recommendations: recs } : {}) }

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
      setPlan(await api.synthesisPlan(project.id, { runIds: picked, ...options }))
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
      await runSynthesis({ runIds: picked, ...options, confirmedMaxCostUsd: approve, idempotencyKey: key, repair: withRepair })
    } catch {
      /* surfaced as a notice; the same key makes a repeated request harmless */
    } finally {
      setBusy(false)
    }
  }

  return (
    <Shell>
      {!workspace && <MatchingPanel />}
      {workspace && (
        <p className="mb-3 flex gap-2 rounded-md border border-accent-200 bg-accent-50/60 px-3 py-2 text-xs text-ink-700" data-workspace-note>
          <Layers className="mt-px size-3.5 shrink-0 text-accent-700" />
          <span>
            Consolidated workspace: the analyses below stay in their own projects, unchanged (project and ID shown on each). Their documents were copied here once each,
            so every citation resolves to the same passage.
          </span>
        </p>
      )}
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
                      <span className="font-mono font-semibold text-ink-800" data-candidate-label>{a.label}</span>
                      <span className="font-medium text-ink-900">{a.kind === 'synthesis' ? 'Grand Synthesis' : a.focus.length ? a.focus.join(' · ') : 'Full analysis (earlier version)'}</span>
                      <span className="text-ink-500">{day(a.completedAt)}</span>
                      <span className={cn('rounded border px-1.5 py-px text-[10.5px] font-medium', a.status === 'completed' ? 'border-accent-200 bg-accent-50 text-accent-700' : 'border-line bg-canvas text-ink-600')} data-candidate-status>
                        {a.status === 'completed' ? (a.outcome === 'incomplete' ? 'Completed · partly' : 'Completed') : a.status === 'failed' ? 'Failed' : a.status === 'running' || a.status === 'queued' ? 'Running' : a.status}
                      </span>
                      {a.eligible && <span className="text-ink-500">{a.findings} verified findings{a.competitors ? ` · ${a.competitors} companies` : ''}</span>}
                    </span>
                    <span className="mt-0.5 block truncate text-ink-600" title={a.question}>{a.question}</span>
                    {a.linked && (
                      <span className="mt-0.5 block text-ink-500" data-candidate-project>
                        From project <span className="font-mono">{a.projectCode}</span> · ID <span className="font-mono">{a.projectId}</span> · linked, unchanged
                      </span>
                    )}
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
        <div className="mt-3 grid gap-3 sm:grid-cols-[1fr_200px]" data-synthesis-options>
          <label className="block text-xs">
            <span className="font-semibold text-ink-800">Overall research question (optional)</span>
            <textarea
              value={question}
              maxLength={1000}
              rows={2}
              disabled={readOnly}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Default: the questions of the combined analyses"
              className="mt-1 w-full rounded-md border border-line-strong bg-white px-2.5 py-1.5 text-sm text-ink-900 placeholder:text-ink-400 focus:border-accent-400 focus:outline-none"
              data-synthesis-question
            />
          </label>
          <label className="block text-xs">
            <span className="font-semibold text-ink-800">Strategic recommendations</span>
            <select
              value={recs ?? ''}
              disabled={readOnly}
              onChange={(e) => setRecs(e.target.value ? Number(e.target.value) : null)}
              className="mt-1 h-9 w-full rounded-md border border-line-strong bg-white px-2 text-sm text-ink-900"
              data-synthesis-recommendations
            >
              <option value="">Standard (2–5)</option>
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n} value={n}>
                  Exactly {n}, prioritised
                </option>
              ))}
            </select>
          </label>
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
            <p className="mt-1 text-xs text-ink-700" data-plan-question>
              <span className="font-semibold">Research question:</span> {plan.question}
              {recs ? <span className="text-ink-500"> · exactly {recs} prioritised recommendation{recs === 1 ? '' : 's'}</span> : null}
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

/** "Combine analyses from matching projects": the analyst's analyses saved in separate projects of the same name. Names only
 *  help find them: the exact analyses are selected, checked (free) and confirmed, then a consolidated workspace receives a
 *  copy of their documents and links the analyses, which stay unchanged in their own projects. */
function MatchingPanel() {
  const { project, setProjectId, refreshProjects, readOnly } = useWorkspace()
  const [m, setM] = useState<MatchingProjects | null>(null)
  const [open, setOpen] = useState(false)
  const [sel, setSel] = useState<string[]>([])
  const [pv, setPv] = useState<WorkspacePreview | null>(null)
  const [confirmSubject, setConfirmSubject] = useState(false)
  const [confirmed, setConfirmed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    setM(null)
    setOpen(false)
    setSel([])
    api.synthesisMatching(project.id).then(setM, () => setM(null))
  }, [project.id])
  useEffect(() => {
    setPv(null)
    setConfirmed(false)
    setErr(null)
  }, [sel.join(','), confirmSubject])

  if (!m || (m.projects.length < 2 && !m.workspaces.length)) return null
  const all = m.projects.flatMap((p) => p.analyses.filter((a) => a.eligible).map((a) => a.runId))
  const covered = new Set(m.projects.flatMap((p) => p.analyses.filter((a) => sel.includes(a.runId)).flatMap((a) => a.focus)))
  const check = async () => {
    setBusy(true)
    try {
      setPv(await api.workspacePreview(project.id, { runIds: sel, confirmSubject }))
      setErr(null)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  const create = async () => {
    setBusy(true)
    try {
      const r = await api.createWorkspace(project.id, { runIds: sel, confirmSubject })
      try {
        sessionStorage.setItem(PRESELECT, JSON.stringify({ projectId: r.projectId, runIds: r.analyses }))
      } catch {
        /* the selection is then made by hand */
      }
      await refreshProjects()
      setProjectId(r.projectId)
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel className="mb-5 p-4" data-matching-panel>
      <div className="flex items-start gap-2.5">
        <FolderInput className="mt-0.5 size-4 shrink-0 text-accent-700" />
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-ink-900">Combine analyses from matching projects</h2>
          <p className="mt-0.5 text-xs text-ink-500">
            {m.projects.length} separate projects are named “{m.name}”. A matching name does not make them one project: select the exact analyses to combine, check
            them (free) and confirm. Their documents are then copied once into a consolidated workspace; the analyses stay unchanged in their own projects.
          </p>
        </div>
      </div>
      {m.workspaces.map((w) => (
        <div key={w.projectId} className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-accent-200 bg-accent-50/50 px-3 py-2 text-xs" data-existing-workspace={w.projectId}>
          <Layers className="size-3.5 text-accent-700" />
          <span className="min-w-0 flex-1">
            Consolidated workspace <span className="font-mono">{w.code}</span> already exists (created {day(w.createdAt)}).
          </span>
          <Button size="sm" variant="accent" onClick={() => setProjectId(w.projectId)} data-open-workspace>
            Open it
          </Button>
        </div>
      ))}
      {m.projects.length >= 2 && !open && (
        <Button className="mt-3" variant="secondary" size="sm" onClick={() => setOpen(true)} data-show-matching>
          <Combine /> Show the analyses of all {m.projects.length} projects
        </Button>
      )}
      {open && (
        <div className="mt-3">
          <div className="flex items-baseline justify-between text-xs">
            <span className="text-ink-500">{sel.length} selected</span>
            <button type="button" className="font-medium text-accent-700 hover:underline" onClick={() => setSel(sel.length === all.length ? [] : all)} data-matching-all>
              {sel.length === all.length ? 'Clear' : `Select all ${all.length} eligible`}
            </button>
          </div>
          <div className="mt-2 space-y-3">
            {m.projects.map((p) => (
              <div key={p.projectId} className="rounded-md border border-line" data-matching-project={p.projectId}>
                <div className="border-b border-line-soft bg-canvas px-3 py-1.5 text-[11px] text-ink-600">
                  <span className="font-mono font-semibold text-ink-800">{p.code}</span> · ID <span className="font-mono">{p.projectId}</span> · created {day(p.createdAt)}
                  {p.createdBy && ` · by ${p.createdBy}`}
                </div>
                <ul className="divide-y divide-line-soft">
                  {p.analyses.map((a) => {
                    const on = sel.includes(a.runId)
                    return (
                      <li key={a.runId}>
                        <label className={cn('flex gap-3 px-3 py-2 text-xs', !a.eligible && 'opacity-70')} data-matching-run={a.runId}>
                          <input type="checkbox" className="mt-0.5 accent-[#14917F]" disabled={!a.eligible || readOnly} checked={on}
                            onChange={() => setSel(on ? sel.filter((x) => x !== a.runId) : [...sel, a.runId])} />
                          <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center gap-x-2">
                              <span className="font-mono font-semibold text-ink-800">{a.label}</span>
                              <span className="font-medium text-ink-900">{a.kind === 'synthesis' ? 'Grand Synthesis' : a.focus.length ? a.focus.join(' · ') : 'Full analysis (earlier version)'}</span>
                              <span className="text-ink-500">{day(a.completedAt)}</span>
                              {a.eligible && <span className="text-ink-500">{a.findings} verified findings{a.competitors ? ` · ${a.competitors} companies` : ''}</span>}
                            </span>
                            <span className="mt-0.5 block truncate text-ink-600" title={a.question}>{a.question}</span>
                            {!a.eligible && <span className="mt-0.5 block text-[#8A5D0A]">Not combinable: {a.reason}</span>}
                          </span>
                        </label>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </div>
          <div className="mt-3 flex flex-wrap gap-1.5 text-xs">
            {FOCUS_AREAS.map((f) => (
              <span key={f.id} className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5', covered.has(f.label) ? 'border-accent-300 bg-white text-accent-800' : 'border-line text-ink-400')}>
                {covered.has(f.label) ? <CheckCircle2 className="size-3" /> : <MinusCircle className="size-3" />} {f.label}
              </span>
            ))}
          </div>
          <Button className="mt-3 w-full" variant="primary" disabled={sel.length < 2 || busy || readOnly} onClick={check} data-check-workspace>
            {busy && !pv ? <Loader2 className="animate-spin" /> : <ShieldCheck />} {sel.length < 2 ? 'Select at least two analyses' : 'Check compatibility, documents and citations (free)'}
          </Button>
          {err && <p className="mt-2 text-xs text-signal-rose" data-workspace-error>{err}</p>}
          {pv && (
            <div className="mt-3 space-y-2 rounded-md border border-line p-3 text-xs" data-workspace-preview>
              <p className="text-ink-700">
                <strong className="text-ink-900">{pv.analyses.length} analyses</strong> · {pv.documents.length} distinct documents ({pv.documentReferences} document references,{' '}
                {pv.duplicateDocuments} identical copies counted once) · {pv.citations} citations checked against their original passages.
              </p>
              {pv.blockers.map((b) => (
                <p key={b} className="flex gap-1.5 text-signal-rose" data-workspace-blocker>
                  <XCircle className="mt-px size-3.5 shrink-0" /> {b}
                </p>
              ))}
              {pv.warnings.map((w) => (
                <p key={w} className="flex gap-1.5 text-[#8A5D0A]" data-workspace-warning>
                  <AlertTriangle className="mt-px size-3.5 shrink-0" /> {w}
                </p>
              ))}
              {pv.blockers.some((b) => b.includes('confirm that they study the same')) && (
                <label className="flex items-start gap-2 text-ink-700">
                  <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={confirmSubject} onChange={(e) => setConfirmSubject(e.target.checked)} data-confirm-subject />
                  These projects study the same company or subject.
                </label>
              )}
              {pv.ready && (
                <>
                  <label className="flex items-start gap-2 text-ink-700">
                    <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} data-confirm-workspace />
                    <span>
                      Combine exactly these analyses: {pv.analyses.map((a) => `${a.label} (${a.focus.join(', ') || 'full analysis'})`).join('; ')}.
                    </span>
                  </label>
                  <Button variant="accent" className="w-full" disabled={!confirmed || busy} onClick={create} data-create-workspace>
                    {busy ? <Loader2 className="animate-spin" /> : <Layers />} Create the consolidated workspace (free · no AI request)
                  </Button>
                </>
              )}
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}
