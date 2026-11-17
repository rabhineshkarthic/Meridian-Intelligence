import { FlaskConical, Info, Loader2, Timer, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api, type EvaluationRecord, type EvaluationState } from '@/lib/api'
import { SERIES } from '@/lib/chart'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Button, Panel, PanelHeader, Tip } from '@/components/ui/primitives'
import { PageHeader } from '@/components/shared/intel'
import { ApiUsagePanel } from '@/components/shared/live'

const PARTS = [
  { key: 'setupMin', label: 'Setup (upload, question)', color: SERIES[3] },
  { key: 'ai', label: 'AI processing', color: SERIES[1] },
  { key: 'verificationMin', label: 'Human verification', color: SERIES[0] },
  { key: 'correctionMin', label: 'Brief preparation & correction', color: SERIES[2] },
] as const

const min = (s?: number) => (s === undefined ? '—' : s < 60 ? `${Math.round(s)}s` : `${(s / 60).toFixed(1)} min`)
const round1 = (v: number) => Math.round(v * 10) / 10

function partValue(r: EvaluationRecord, key: (typeof PARTS)[number]['key']) {
  return key === 'ai' ? (r.aiProcessingS ?? 0) / 60 : (r[key] ?? 0)
}

export default function Evaluation() {
  const { project, isLive, readOnly } = useWorkspace()
  const [state, setState] = useState<EvaluationState | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    if (!isLive) return
    api.evaluation(project.id).then(setState).catch((e) => setError(e.message))
  }, [isLive, project.id])
  useEffect(load, [load])

  return (
    <div>
      <PageHeader
        eyebrow="Deliverables"
        title="Evaluation"
        description="Measure the full AI-assisted workflow against a manual baseline. The 30% time reduction is the consulting hypothesis, not a result, until it is measured here."
      />
      <div className="mx-auto max-w-[1240px] space-y-5 px-6 py-5">
        <Panel className="flex items-start gap-3 px-4 py-3 text-sm text-ink-700">
          <FlaskConical className="mt-0.5 size-4 shrink-0 text-signal-indigo" />
          <div className="space-y-1">
            <p>
              <strong className="font-semibold">Hypothesis:</strong> AI-assisted preparation of an intelligence brief is about <strong>30% faster</strong> than manual preparation. No result is shown until
              a manual baseline and the AI-assisted times have been recorded for the same brief.
            </p>
            <p className="text-xs text-ink-500">
              Meridian Intelligence measures AI processing time per run and active time (tab visible, recent interaction) on Sources/Workspace (setup), Evidence Review (verification) and the Brief (preparation & correction). Time the
              manual baseline separately, for example by having a second analyst prepare the same brief without Meridian Intelligence.
            </p>
          </div>
        </Panel>

        <ApiUsagePanel />

        {!isLive ? (
          <Panel className="px-5 py-8 text-center text-sm text-ink-500">Evaluation runs on live projects. Create or select a live project to record measurements.</Panel>
        ) : error ? (
          <Panel className="px-5 py-8 text-center text-sm text-signal-rose">{error}</Panel>
        ) : !state ? (
          <div className="flex items-center gap-2 text-sm text-ink-500">
            <Loader2 className="size-4 animate-spin" /> Loading…
          </div>
        ) : (
          <>
            <Measured state={state} />
            {readOnly ? (
              <Panel className="px-4 py-3 text-sm text-ink-600">
                Evaluation figures always refer to the project's latest analysis ({state.measured.runLabel ?? 'none yet'}). Open that analysis from the Intelligence Library to record or delete evaluations.
              </Panel>
            ) : (
              <>
                <RecordForm state={state} onSaved={load} />
                <Records state={state} onChange={load} />
              </>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="bg-white px-4 py-3">
      <div className="text-2xs text-ink-500">{label}</div>
      <div className="tnum mt-0.5 text-lg font-semibold text-ink-900">{value}</div>
      {hint && <div className="text-2xs text-ink-400">{hint}</div>}
    </div>
  )
}

function Measured({ state }: { state: EvaluationState }) {
  const m = state.measured
  if (!m.runId) return <Panel className="px-5 py-6 text-sm text-ink-500">No completed analysis yet. Measurements appear after the first run.</Panel>
  const c = m.citations
  return (
    <Panel>
      <PanelHeader icon={<Timer />} title="Measured by Meridian Intelligence" subtitle={`Latest analysis ${m.runLabel} · ${m.provider === 'mock' ? 'mock provider' : m.model}`} />
      <div className="grid grid-cols-2 gap-px bg-line md:grid-cols-4">
        <Stat label="AI processing" value={min(m.aiProcessingS)} hint="Wall-clock time of the run" />
        <Stat label="Setup (active)" value={min(m.setupS)} hint="Sources & Workspace pages, all runs" />
        <Stat label="Verification (active)" value={min(m.verificationS)} hint="Evidence Review, this run" />
        <Stat label="Brief prep & correction (active)" value={min(m.correctionS)} hint="Executive Brief, this run" />
        <Stat label="Findings reviewed" value={`${(m.reviews?.verified ?? 0) + (m.reviews?.flagged ?? 0) + (m.reviews?.rejected ?? 0)} / ${m.findings ?? 0}`} hint={`${m.reviews?.verified ?? 0} verified · ${m.reviews?.flagged ?? 0} flagged · ${m.reviews?.rejected ?? 0} rejected`} />
        <Stat label="Quotations verified in source" value={c ? `${c.valid} / ${c.total}` : '—'} hint={c ? `${c.rejected} rejected · ${c.exact} exact · ${c.normalised + c.relocated} normalised` : undefined} />
        <Stat label="Tokens" value={m.inputTokens ? `${((m.inputTokens ?? 0) / 1000).toFixed(1)}K / ${((m.outputTokens ?? 0) / 1000).toFixed(1)}K` : '—'} hint="Input / output" />
        <Stat label="Estimated API cost" value={m.provider === 'mock' ? '$0 (mock)' : `≈ $${(m.costUsd ?? 0).toFixed(4)}`} hint="From reported tokens at list prices; estimate" />
      </div>
    </Panel>
  )
}

function NumberField({ label, value, onChange, hint, step = 'any' }: { label: string; value: string; onChange: (v: string) => void; hint?: string; step?: string }) {
  return (
    <label className="block">
      <span className="eyebrow">{label}</span>
      <input
        type="number"
        min={0}
        step={step}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="tnum mt-1 h-8 w-full rounded-md border border-line-strong bg-white px-2.5 text-sm text-ink-900 focus:border-accent-400 focus:outline-none"
      />
      {hint && <span className="mt-0.5 block text-2xs text-ink-400">{hint}</span>}
    </label>
  )
}

function RecordForm({ state, onSaved }: { state: EvaluationState; onSaved: () => void }) {
  const { project, setNotice } = useWorkspace()
  const m = state.measured
  const prefill = () => ({
    label: '',
    manualBaselineMin: '',
    setupMin: m.setupS ? String(round1(m.setupS / 60)) : '',
    aiProcessingS: m.aiProcessingS !== undefined ? String(m.aiProcessingS) : '',
    verificationMin: m.verificationS ? String(round1(m.verificationS / 60)) : '',
    correctionMin: m.correctionS ? String(round1(m.correctionS / 60)) : '',
    citationsChecked: '',
    citationsIncorrect: '',
    notes: '',
  })
  const [f, setF] = useState(prefill)
  const [busy, setBusy] = useState(false)
  useEffect(() => setF(prefill()), [m.runId]) // eslint-disable-line react-hooks/exhaustive-deps

  const num = (v: string) => (v.trim() === '' ? null : Number(v))
  const save = async () => {
    setBusy(true)
    try {
      await api.addEvaluation(project.id, {
        runId: m.runId,
        label: f.label,
        manualBaselineMin: num(f.manualBaselineMin),
        setupMin: num(f.setupMin),
        aiProcessingS: num(f.aiProcessingS),
        verificationMin: num(f.verificationMin),
        correctionMin: num(f.correctionMin),
        citationsChecked: num(f.citationsChecked),
        citationsIncorrect: num(f.citationsIncorrect),
        notes: f.notes,
      })
      setF(prefill())
      onSaved()
    } catch (e) {
      setNotice({ tone: 'error', text: (e as Error).message })
    } finally {
      setBusy(false)
    }
  }
  const set = (k: keyof ReturnType<typeof prefill>) => (v: string) => setF((x) => ({ ...x, [k]: v }))

  return (
    <Panel>
      <PanelHeader title="Record an evaluation" subtitle="Measured values are prefilled and can be corrected" />
      <div className="grid gap-4 p-4 md:grid-cols-4">
        <label className="block md:col-span-2">
          <span className="eyebrow">Label</span>
          <input value={f.label} onChange={(e) => set('label')(e.target.value)} placeholder="e.g. Heat pump brief, analyst A vs analyst B" className="mt-1 h-8 w-full rounded-md border border-line-strong bg-white px-2.5 text-sm text-ink-900 focus:border-accent-400 focus:outline-none" />
        </label>
        <NumberField label="Manual baseline (min)" value={f.manualBaselineMin} onChange={set('manualBaselineMin')} hint="Same brief prepared without Meridian Intelligence" />
        <NumberField label="Setup (min)" value={f.setupMin} onChange={set('setupMin')} hint="Uploading, defining the question" />
        <NumberField label="AI processing (s)" value={f.aiProcessingS} onChange={set('aiProcessingS')} hint="From the run" />
        <NumberField label="Human verification (min)" value={f.verificationMin} onChange={set('verificationMin')} hint="Evidence Review" />
        <NumberField label="Preparation & correction (min)" value={f.correctionMin} onChange={set('correctionMin')} hint="Editing and finalising the brief" />
        <div />
        <NumberField label="Citations checked by analyst" value={f.citationsChecked} onChange={set('citationsChecked')} step="1" hint="Quotes opened and read in context" />
        <NumberField label="Citations found misleading" value={f.citationsIncorrect} onChange={set('citationsIncorrect')} step="1" hint="Quote real, but misread or irrelevant" />
        <label className="block md:col-span-2">
          <span className="eyebrow">Notes</span>
          <input value={f.notes} onChange={(e) => set('notes')(e.target.value)} placeholder="Conditions, participants, caveats" className="mt-1 h-8 w-full rounded-md border border-line-strong bg-white px-2.5 text-sm text-ink-900 focus:border-accent-400 focus:outline-none" />
        </label>
      </div>
      <div className="flex items-center justify-end gap-3 border-t border-line-soft px-4 py-3">
        <span className="text-2xs text-ink-500">A time reduction is calculated only when the baseline, AI processing and verification times are all recorded.</span>
        <Button variant="primary" disabled={busy} onClick={save}>
          {busy && <Loader2 className="animate-spin" />} Save evaluation
        </Button>
      </div>
    </Panel>
  )
}

function Records({ state, onChange }: { state: EvaluationState; onChange: () => void }) {
  const { project } = useWorkspace()
  const records = state.records
  if (records.length === 0) return <Panel className="px-5 py-6 text-sm text-ink-500">No evaluations recorded yet. No efficiency result can be claimed.</Panel>
  const max = Math.max(...records.map((r) => Math.max(r.manualBaselineMin ?? 0, r.assistedTotalMin ?? 0)), 1)
  return (
    <Panel>
      <PanelHeader
        title="Recorded evaluations"
        subtitle={`${records.filter((r) => r.complete).length} complete of ${records.length}`}
        actions={
          <div className="flex flex-wrap items-center gap-3 text-2xs text-ink-600">
            {PARTS.map((p) => (
              <span key={p.key} className="flex items-center gap-1">
                <span className="size-2 rounded-sm" style={{ background: p.color }} /> {p.label}
              </span>
            ))}
            <span className="flex items-center gap-1">
              <span className="size-2 rounded-sm bg-ink-300" /> Manual baseline
            </span>
          </div>
        }
      />
      <div className="divide-y divide-line-soft">
        {records.map((r) => (
          <div key={r.id} className="grid gap-4 px-4 py-3 md:grid-cols-[240px_1fr_150px]">
            <div className="min-w-0">
              <div className="truncate text-sm font-medium text-ink-900">{r.label || 'Untitled evaluation'}</div>
              <div className="text-2xs text-ink-500">{new Date(r.createdAt).toLocaleString('en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</div>
              {r.citationsChecked != null && (
                <div className="mt-1 text-2xs text-ink-500">
                  Citation review: {r.citationsChecked - (r.citationsIncorrect ?? 0)}/{r.citationsChecked} judged accurate
                </div>
              )}
              {r.notes && <div className="mt-1 line-clamp-2 text-2xs text-ink-500">{r.notes}</div>}
            </div>
            <div className="space-y-1.5 self-center">
              <div className="flex items-center gap-2">
                <span className="w-16 shrink-0 text-2xs text-ink-500">Assisted</span>
                <div className="flex h-3 flex-1 gap-[2px]">
                  {PARTS.map((p) => {
                    const v = partValue(r, p.key)
                    return v > 0 ? (
                      <Tip key={p.key} content={`${p.label}: ${round1(v)} min`}>
                        <span className="h-full rounded-[2px]" style={{ width: `${(v / max) * 100}%`, background: p.color }} />
                      </Tip>
                    ) : null
                  })}
                </div>
                <span className="tnum w-16 text-right text-xs text-ink-700">{r.assistedTotalMin != null ? `${r.assistedTotalMin} min` : '—'}</span>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-16 shrink-0 text-2xs text-ink-500">Manual</span>
                <div className="flex h-3 flex-1">
                  {r.manualBaselineMin ? <span className="h-full rounded-[2px] bg-ink-300" style={{ width: `${(r.manualBaselineMin / max) * 100}%` }} /> : <span className="text-2xs italic text-ink-400">not recorded</span>}
                </div>
                <span className="tnum w-16 text-right text-xs text-ink-700">{r.manualBaselineMin != null ? `${r.manualBaselineMin} min` : '—'}</span>
              </div>
            </div>
            <div className="flex items-start justify-between gap-2 md:flex-col md:items-end">
              {r.reductionPct != null ? (
                <div className="text-right">
                  <div className={cn('tnum text-xl font-semibold', r.reductionPct >= 0 ? 'text-ink-900' : 'text-signal-rose')}>
                    {r.reductionPct >= 0 ? '−' : '+'}
                    {Math.abs(r.reductionPct)}%
                  </div>
                  <div className="text-2xs text-ink-500">{r.reductionPct >= 0 ? 'time reduction' : 'slower than manual'} · single measurement</div>
                  <Badge tone={r.reductionPct >= state.hypothesisPct ? 'accent' : 'amber'} className="mt-1">
                    {r.reductionPct >= state.hypothesisPct ? 'Meets' : 'Below'} {state.hypothesisPct}% hypothesis
                  </Badge>
                </div>
              ) : (
                <Badge tone="outline" className="h-auto whitespace-normal py-0.5">
                  <Info /> Incomplete — not a result
                </Badge>
              )}
              <button onClick={() => window.confirm('Delete this evaluation record?') && api.deleteEvaluation(project.id, r.id).then(onChange)} className="rounded p-1 text-ink-400 hover:bg-canvas hover:text-signal-rose" aria-label="Delete evaluation">
                <Trash2 className="size-3.5" />
              </button>
            </div>
          </div>
        ))}
      </div>
    </Panel>
  )
}
