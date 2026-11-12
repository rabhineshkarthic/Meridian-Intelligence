import { Compass, Filter, GitCompareArrows, Loader2, Network, RefreshCw, RotateCcw, ScrollText, ShieldCheck, TrendingUp, Waypoints } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import type { FindingCategory, SourceType } from '@/data/types'
import { defaultFilters, type GraphFilters } from '@/lib/graph'
import { findingSourceIds } from '@/lib/intel'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button, Tabs } from '@/components/ui/primitives'
import { Inspector, type Selection } from '@/components/inspector/Inspector'
import { IntelligenceNetwork, NetworkLegend } from '@/components/canvas/IntelligenceNetwork'
import { ContradictionsView, CorroborationView, ImplicationsView, TrendsView } from '@/components/canvas/views'
import { AnalysisGate } from '@/components/shared/live'

type View = 'network' | 'trends' | 'connections' | 'conflicts' | 'implications'
const STAGES = ['Reading sources', 'Extracting claims', 'Resolving entities', 'Linking evidence', 'Detecting conflicts', 'Composing findings']

export default function IntelligenceCanvas() {
  const { project, isLive, activeRun, runAnalysis } = useWorkspace()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const view = (params.get('view') as View) || 'network'
  const [selection, setSelection] = useState<Selection | null>(null)

  const initialFilters = (): GraphFilters => ({
    ...defaultFilters,
    theme: (params.get('theme') as FindingCategory) || 'all',
    competitor: params.get('competitor') || 'all',
  })
  const [filters, setFilters] = useState<GraphFilters>(initialFilters)
  const lastProject = useRef(project.id)
  useEffect(() => {
    if (lastProject.current === project.id) return
    lastProject.current = project.id
    setFilters(defaultFilters)
    setSelection(null)
  }, [project.id])

  const setView = (v: View) => {
    setParams({ view: v }, { replace: true })
    setSelection(null)
  }

  // Synthetic demo: simulated re-run. Live projects call the backend (see rerun below).
  const [stage, setStage] = useState<number | null>(null)
  const [lastRun, setLastRun] = useState(project.synthesisRun.completed)
  useEffect(() => setLastRun(project.synthesisRun.completed), [project])
  useEffect(() => {
    if (stage === null) return
    if (stage >= STAGES.length) {
      setStage(null)
      setLastRun('Just now')
      return
    }
    const t = setTimeout(() => setStage((s) => (s ?? 0) + 1), 600)
    return () => clearTimeout(t)
  }, [stage])

  const themes = useMemo(() => Array.from(new Set(project.findings.map((f) => f.category))), [project])
  const sourceTypes = useMemo(() => {
    const cited = new Set(project.findings.flatMap(findingSourceIds))
    return Array.from(new Set(project.sources.filter((s) => cited.has(s.id)).map((s) => s.type)))
  }, [project])
  const filtered = JSON.stringify(filters) !== JSON.stringify(defaultFilters)
  const processed = project.analysis?.run?.sourceIds.length ?? project.sources.filter((s) => s.status === 'Processed').length
  const running = isLive ? !!activeRun : stage !== null

  // Live: re-run the current question over all readable sources with the same model.
  // If nothing changed, the backend returns the saved analysis instead of calling the model again.
  const rerun = () => {
    const run = project.analysis?.run
    if (!isLive) return setStage(0)
    if (!run) return
    const sourceIds = project.sources.filter((s) => s.status === 'Processed' || s.status === 'Partial').map((s) => s.id)
    runAnalysis({ question: run.question, questionId: run.questionId, sourceIds, model: run.isMock ? undefined : run.model, provider: run.provider }).catch(() => undefined)
  }

  return (
    <AnalysisGate page="the Intelligence Canvas">
    <div className="flex h-full flex-col">
      <div className="shrink-0 border-b border-line bg-white">
        <div className="flex items-start gap-4 px-6 pt-4">
          <div className="min-w-0 flex-1">
            <div className="eyebrow flex items-center gap-2">
              <Waypoints className="size-3" /> {project.synthesisRun.id}
              <span className="font-normal normal-case tracking-normal text-ink-400">
                · {processed} sources · {project.findings.length} findings · {isLive ? (activeRun ? `${activeRun.stage}…` : project.synthesisRun.completed) : stage !== null ? 'running…' : lastRun}
              </span>
            </div>
            <h1 className="mt-1 text-[19px] font-semibold tracking-[-0.01em] text-ink-900">Intelligence Canvas</h1>
          </div>
          <div className="flex items-center gap-2 pt-1">
            <span className="mr-1 hidden items-center gap-1 text-2xs text-accent-700 lg:flex">
              <ShieldCheck className="size-3.5" /> Human verification required
            </span>
            <Button onClick={rerun} disabled={running} title={isLive ? 'Re-run the analysis over the current sources (reuses the saved result if nothing changed)' : 'Simulated in the demonstration project'}>
              {running ? <Loader2 className="animate-spin" /> : <RefreshCw />} Re-run
            </Button>
            <Button variant="primary" onClick={() => navigate('/brief')}>
              <ScrollText /> Generate brief
            </Button>
          </div>
        </div>
        <Tabs
          value={view}
          onChange={setView}
          className="mt-2 border-b-0 px-6"
          tabs={[
            { value: 'network', label: 'Network', icon: <Network /> },
            { value: 'trends', label: 'Trends', count: project.trends.length, icon: <TrendingUp /> },
            { value: 'connections', label: 'Connections', count: project.connections.length, icon: <Waypoints /> },
            { value: 'conflicts', label: 'Conflicts', count: project.contradictions.length, icon: <GitCompareArrows /> },
            { value: 'implications', label: 'Implications', count: project.implications.length, icon: <Compass /> },
          ]}
        />
      </div>

      {stage !== null && (
        <div className="flex shrink-0 items-center gap-3 border-b border-line bg-[#F6F7FD] px-6 py-2 text-xs">
          <span className="inline-flex items-center gap-1.5 font-medium text-signal-indigo">
            <span className="size-1.5 animate-pulse-dot rounded-full bg-signal-indigo" />
            {STAGES[Math.min(stage, STAGES.length - 1)]}…
          </span>
          <div className="flex flex-1 gap-1">
            {STAGES.map((s, i) => (
              <div key={s} className="h-1 flex-1 overflow-hidden rounded-full bg-ink-900/[0.06]">
                <div className={cn('h-full rounded-full bg-signal-indigo transition-all duration-500', i < stage ? 'w-full' : i === stage ? 'w-1/2' : 'w-0')} />
              </div>
            ))}
          </div>
        </div>
      )}

      {view === 'network' ? (
        <>
          <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line bg-white px-6 py-2">
            <Filter className="size-3.5 text-ink-400" />
            {(['source', 'theme', 'competitor', 'implication'] as const).map((k) => (
              <button
                key={k}
                onClick={() => setFilters((f) => ({ ...f, show: { ...f.show, [k]: !f.show[k] } }))}
                aria-pressed={filters.show[k]}
                className={cn(
                  'h-6 rounded-full border px-2.5 text-xs font-medium capitalize transition-colors',
                  filters.show[k] ? 'border-navy-900 bg-navy-900 text-white' : 'border-line-strong bg-white text-ink-500 hover:text-ink-800',
                )}
              >
                {k === 'source' ? 'Sources' : k === 'theme' ? 'Themes' : k === 'competitor' ? 'Competitors' : 'Implications'}
              </button>
            ))}
            <span className="mx-1 h-4 w-px bg-line" />
            <FilterSelect label="Competitor" value={filters.competitor} onChange={(v) => setFilters((f) => ({ ...f, competitor: v }))} options={project.competitors.map((c) => ({ value: c.id, label: c.name }))} />
            <FilterSelect label="Topic" value={filters.theme} onChange={(v) => setFilters((f) => ({ ...f, theme: v as FindingCategory | 'all' }))} options={themes.map((t) => ({ value: t, label: t }))} />
            <FilterSelect label="Source type" value={filters.sourceType} onChange={(v) => setFilters((f) => ({ ...f, sourceType: v as SourceType | 'all' }))} options={sourceTypes.map((t) => ({ value: t, label: t }))} />
            {filtered && (
              <Button size="xs" variant="ghost" onClick={() => setFilters(defaultFilters)}>
                <RotateCcw /> Reset
              </Button>
            )}
            <div className="ml-auto hidden xl:block">
              <NetworkLegend />
            </div>
          </div>
          <div className={cn('relative min-h-0 flex-1 bg-[#F7F8FA] transition-opacity', stage !== null && 'opacity-50')}>
            <IntelligenceNetwork project={project} filters={filters} selection={selection} onSelect={setSelection} />
            {!selection && (
              <div className="pointer-events-none absolute bottom-3 left-4 hidden rounded-md border xl:block border-line bg-white/90 px-2.5 py-1.5 text-2xs text-ink-500 shadow-panel backdrop-blur">
                Hover to trace relationships · click a node or line for evidence
              </div>
            )}
            <div className="absolute bottom-3 left-4 rounded-md border border-line bg-white/95 px-3 py-2 shadow-panel xl:hidden">
              <NetworkLegend />
            </div>
          </div>
        </>
      ) : (
        <div className={cn('scroll-thin min-h-0 flex-1 overflow-y-auto transition-opacity', stage !== null && 'opacity-50')}>
          <div className={cn('mx-auto max-w-[1440px] px-6 py-6 transition-[padding]', selection && '2xl:pr-[460px]')}>
            {view === 'trends' && <TrendsView onSelect={setSelection} />}
            {view === 'connections' && <CorroborationView onSelect={setSelection} />}
            {view === 'conflicts' && <ContradictionsView onSelect={setSelection} />}
            {view === 'implications' && <ImplicationsView onSelect={setSelection} />}
          </div>
        </div>
      )}

      <Inspector selection={selection} onSelect={setSelection} onClose={() => setSelection(null)} />
    </div>
    </AnalysisGate>
  )
}

function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: { value: string; label: string }[] }) {
  return (
    <label className={cn('flex h-6 items-center gap-1 rounded-md border pl-2 text-xs', value !== 'all' ? 'border-accent-400 bg-accent-50 text-accent-700' : 'border-line-strong bg-white text-ink-600')}>
      <span className="text-ink-400">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-full cursor-pointer rounded-md bg-transparent pr-1 font-medium focus:outline-none" aria-label={label}>
        <option value="all">All</option>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}
