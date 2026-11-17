import { ArrowRight, BookMarked, CircleAlert, FolderOpen, Library as LibraryIcon, Loader2, Lock, Plus, Search, Trash2, X } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { useLibrary, type Dossier } from '@/state/library'
import { useAuth } from '@/components/layout/AuthGate'

type Filter = 'all' | 'completed' | 'other'

export function fmtWhen(iso: string) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
}

/** Opens a saved dossier at Cross-Source Analysis. Reading only: never starts or repeats an analysis. */
export function useOpenDossier() {
  const { openDossier, setProjectId } = useWorkspace()
  const navigate = useNavigate()
  return (d: Dossier) => {
    if (d.mode === 'synthetic') setProjectId(d.projectId)
    else openDossier(d.projectId, d.isLatest ? null : d.run!.id)
    navigate('/analysis')
  }
}

export default function Library() {
  const { dossiers, samples, projectsWithoutRuns, loading, error } = useLibrary()
  const { project, readOnly, setProjectId, backend } = useWorkspace()
  const navigate = useNavigate()
  const open = useOpenDossier()
  const [q, setQ] = useState('')
  const [filter, setFilter] = useState<Filter>('all')
  const [folder, setFolder] = useState<string | null>(null)

  const folders = useMemo(() => {
    const m = new Map<string, { id: string; name: string; code: string; n: number }>()
    for (const d of dossiers) {
      const f = m.get(d.projectId) ?? { id: d.projectId, name: d.projectName, code: d.projectCode, n: 0 }
      f.n += 1
      m.set(d.projectId, f)
    }
    return [...m.values()]
  }, [dossiers])

  const needle = q.trim().toLowerCase()
  const matches = (d: Dossier) => !needle || `${d.title} ${d.projectName} ${d.projectCode} ${d.label} ${d.by ?? ''}`.toLowerCase().includes(needle)
  const shown = dossiers.filter(
    (d) => matches(d) && (!folder || d.projectId === folder) && (filter === 'all' || (filter === 'completed') === (d.status === 'completed')),
  )
  const shownSamples = folder ? [] : samples.filter(matches)
  const isOpen = (d: Dossier) =>
    d.projectId === project.id && (d.mode === 'synthetic' || (d.isLatest ? !readOnly : project.analysis?.run?.id === d.run?.id))

  return (
    <div className="min-h-full bg-paper">
      <div className="studio-grain border-b border-paper-line">
        <div className="mx-auto max-w-[1180px] px-5 pb-7 pt-9 md:px-8">
          <div className="flex items-center gap-2 text-2xs font-semibold uppercase tracking-[0.14em] text-accent-700">
            <LibraryIcon className="size-3.5" /> Intelligence Library
          </div>
          <div className="mt-3 flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="font-serif text-[30px] font-semibold leading-[1.1] tracking-[-0.01em] text-navy-900 md:text-[34px]">Every dossier, ready to reopen.</h1>
              <p className="mt-2 max-w-[560px] text-sm leading-relaxed text-paper-ink">
                Your team's shared research: every member's analyses, saved with their own findings, citations, contradictions and review decisions. Opening one only reads it: no AI request, no cost.
              </p>
            </div>
            <button
              onClick={() => navigate('/', { state: { fresh: Date.now() } })}
              className="inline-flex h-9 items-center gap-1.5 rounded-md bg-navy-900 px-3.5 text-sm font-medium text-white shadow-sm transition-colors hover:bg-navy-800"
            >
              <Plus className="size-4" /> New analysis
            </button>
          </div>
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <label className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg border border-paper-line bg-white px-3 shadow-sm focus-within:border-accent-400 sm:max-w-[420px]">
              <Search className="size-4 shrink-0 text-ink-400" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="Search questions, projects or run labels"
                aria-label="Search the Intelligence Library"
                className="h-full min-w-0 flex-1 bg-transparent text-[16px] text-ink-900 outline-none placeholder:text-ink-400 sm:text-sm"
              />
              {q && (
                <button onClick={() => setQ('')} aria-label="Clear search" className="rounded p-0.5 text-ink-400 hover:text-ink-700">
                  <X className="size-3.5" />
                </button>
              )}
            </label>
            <div className="flex rounded-lg border border-paper-line bg-white p-0.5 text-xs font-medium shadow-sm">
              {(
                [
                  ['all', 'All'],
                  ['completed', 'Completed'],
                  ['other', 'Failed or running'],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  onClick={() => setFilter(k)}
                  className={cn('rounded-md px-3 py-1.5 transition-colors', filter === k ? 'bg-navy-900 text-white' : 'text-ink-600 hover:text-ink-900')}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="mx-auto grid max-w-[1180px] gap-6 px-5 py-6 md:px-8 lg:grid-cols-[220px_1fr]">
        <aside className="min-w-0">
          <div className="eyebrow mb-2 text-paper-ink">Projects</div>
          <div className="flex gap-1.5 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible">
            <FolderButton active={!folder} onClick={() => setFolder(null)} label="All projects" n={dossiers.length} />
            {folders.map((f) => (
              <FolderButton key={f.id} active={folder === f.id} onClick={() => setFolder(f.id)} label={f.name} code={f.code} n={f.n} />
            ))}
          </div>
          <ManageProjects onDeleted={(id) => folder === id && setFolder(null)} />
          {projectsWithoutRuns.length > 0 && !folder && (
            <div className="mt-5 hidden lg:block">
              <div className="eyebrow mb-2 text-paper-ink">Awaiting analysis</div>
              {projectsWithoutRuns.map((p) => (
                <button
                  key={p.id}
                  onClick={() => {
                    setProjectId(p.id)
                    navigate('/sources')
                  }}
                  className="block w-full truncate rounded-md px-2 py-1.5 text-left text-xs text-ink-600 hover:bg-paper-deep hover:text-ink-900"
                >
                  {p.name}
                </button>
              ))}
            </div>
          )}
        </aside>

        <section className="min-w-0 space-y-3">
          {backend.online === false ? (
            <Notice>The Meridian Intelligence backend is not reachable, so saved analyses cannot be listed right now. Sample dossiers are still available below.</Notice>
          ) : error ? (
            <Notice>{error}</Notice>
          ) : loading ? (
            <div className="flex items-center gap-2 py-6 text-sm text-paper-ink">
              <Loader2 className="size-4 animate-spin" /> Loading your saved analyses…
            </div>
          ) : shown.length === 0 ? (
            <div className="rounded-xl border border-dashed border-paper-line bg-white/60 px-6 py-10 text-center">
              <BookMarked className="mx-auto size-6 text-accent-600" />
              <div className="mt-3 font-serif text-lg font-semibold text-navy-900">{dossiers.length ? 'No analyses match' : 'No saved analyses yet'}</div>
              <p className="mx-auto mt-1 max-w-[380px] text-sm text-paper-ink">
                {dossiers.length ? 'Try another search or filter.' : 'Start on the Research Launchpad: add your documents, define the research question and run your first cross-source analysis.'}
              </p>
            </div>
          ) : (
            shown.map((d, i) => <DossierCard key={d.key} d={d} open={() => open(d)} current={isOpen(d)} delay={i} />)
          )}

          {shownSamples.length > 0 && (
            <div className="pt-6">
              <div className="eyebrow mb-2 text-paper-ink">Sample dossiers · synthetic data</div>
              <div className="space-y-3">
                {shownSamples.map((d, i) => (
                  <DossierCard key={d.key} d={d} open={() => open(d)} current={isOpen(d)} delay={i} />
                ))}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-start gap-2 rounded-lg border border-[#F0DDB4] bg-[#FBF3E3] px-4 py-3 text-sm text-[#8A5D0A]">
      <CircleAlert className="mt-0.5 size-4 shrink-0" /> {children}
    </div>
  )
}

/** Administrators only: delete a whole project (documents, analyses, reviews) for the whole team, after typing its name. An
 *  archive copy is kept on the server; spending already recorded stays counted against the budgets. */
function ManageProjects({ onDeleted }: { onDeleted: (id: string) => void }) {
  const { projects, deleteProject, backend } = useWorkspace()
  const { auth } = useAuth()
  const [target, setTarget] = useState<{ id: string; name: string } | null>(null)
  const [typed, setTyped] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const live = projects.filter((p) => p.mode === 'live')
  const admin = auth.mode !== 'friends' || !!auth.user?.isAdmin
  if (!admin || backend.config?.demoMode || live.length === 0) return null
  const remove = async () => {
    if (!target) return
    setBusy(true)
    setError(null)
    try {
      await deleteProject(target.id)
      onDeleted(target.id)
      setTarget(null)
      setTyped('')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="mt-5" data-manage-projects>
      <div className="eyebrow mb-2 text-paper-ink">Manage projects</div>
      <ul className="space-y-0.5">
        {live.map((p) => (
          <li key={p.id} className="flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-ink-700 hover:bg-paper-deep">
            <span className="min-w-0 flex-1 truncate" title={p.name}>{p.name}</span>
            <button className="shrink-0 rounded p-1 text-ink-400 hover:bg-[#FCEEEE] hover:text-signal-rose" aria-label={`Delete ${p.name}`} data-delete-project={p.id}
              onClick={() => { setTarget({ id: p.id, name: p.name }); setTyped(''); setError(null) }}>
              <Trash2 className="size-3.5" />
            </button>
          </li>
        ))}
      </ul>
      {target && (
        <div className="mt-2 space-y-2 rounded-md border border-[#F3C9C9] bg-[#FCEEEE] p-3 text-xs leading-relaxed text-ink-700" role="dialog" aria-label="Delete project">
          <div className="font-semibold text-signal-rose">Delete “{target.name}” for the whole team?</div>
          <p>Its documents, analyses, Grand Syntheses and reviews are removed for every member. An archive copy is kept on the server. Spending already recorded stays counted against the budgets.</p>
          <label className="block">
            Type the project name to confirm
            <input value={typed} onChange={(e) => setTyped(e.target.value)} className="mt-1 h-8 w-full rounded border border-line-strong bg-white px-2 text-[16px] sm:text-xs" data-delete-confirm />
          </label>
          {error && <p className="text-signal-rose">{error}</p>}
          <div className="flex gap-2">
            <button disabled={typed.trim() !== target.name.trim() || busy} onClick={remove} data-delete-confirm-button
              className="inline-flex h-7 items-center gap-1 rounded bg-signal-rose px-2.5 font-medium text-white disabled:opacity-40">
              {busy ? <Loader2 className="size-3 animate-spin" /> : <Trash2 className="size-3" />} Delete permanently
            </button>
            <button onClick={() => setTarget(null)} className="h-7 rounded px-2.5 text-ink-600 hover:bg-white">Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}

function FolderButton({ active, onClick, label, code, n }: { active: boolean; onClick: () => void; label: string; code?: string; n: number }) {
  return (
    <button
      onClick={onClick}
      className={cn(
        'flex shrink-0 items-center gap-2 rounded-md px-2.5 py-2 text-left text-[13px] transition-colors lg:w-full',
        active ? 'bg-navy-900 text-white' : 'text-ink-700 hover:bg-paper-deep',
      )}
    >
      <FolderOpen className={cn('size-3.5 shrink-0', active ? 'text-accent-400' : 'text-paper-ink')} />
      <span className="min-w-0 max-w-[180px] truncate lg:max-w-none lg:flex-1">{label}</span>
      {code && <span className={cn('hidden font-mono text-[10px] lg:inline', active ? 'text-navy-300' : 'text-ink-400')}>{code.split('-')[0]}</span>}
      <span className={cn('tnum rounded px-1.5 text-[10.5px] font-semibold', active ? 'bg-white/10' : 'bg-paper-deep text-ink-600')}>{n}</span>
    </button>
  )
}

const STATUS: Record<Dossier['status'], { label: string; spine: string; text: string }> = {
  completed: { label: 'Run completed', spine: 'bg-accent-500', text: 'text-accent-700' },
  sample: { label: 'Sample', spine: 'bg-navy-400', text: 'text-navy-500' },
  failed: { label: 'Failed · nothing saved', spine: 'bg-signal-rose', text: 'text-signal-rose' },
  running: { label: 'In progress', spine: 'bg-signal-amber', text: 'text-signal-amber' },
  queued: { label: 'Queued', spine: 'bg-signal-amber', text: 'text-signal-amber' },
}

export function DossierCard({ d, open, current, delay = 0, compact }: { d: Dossier; open: () => void; current: boolean; delay?: number; compact?: boolean }) {
  // A workflow run whose relevant modules did not all complete is saved and openable, but never labelled "Completed".
  const recoverable = d.run?.analysisMode === 'workflow' && d.status === 'failed'
  const st = d.status === 'completed' && d.run?.outcome === 'incomplete'
    ? { label: 'Incomplete · resumable', spine: 'bg-signal-amber', text: 'text-[#8A5D0A]' }
    : recoverable ? { label: 'Incomplete · no verified result yet · resumable', spine: 'bg-signal-amber', text: 'text-[#8A5D0A]' } : STATUS[d.status]
  const openable = d.status === 'completed' || d.status === 'sample'
  const stats = [
    d.coverage?.mode === 'focused'
      ? `Focused: ${d.coverage.percentWords}% of ${d.coverage.wordsTotal.toLocaleString()} words, ${d.coverage.documentsRepresented} of ${d.coverage.documents} documents`
      : `${d.sourceCount} ${d.sourceCount === 1 ? 'source' : 'sources'} analysed`,
    d.findingCount !== null ? `${d.findingCount} findings` : null,
    d.citations !== null ? `${d.citations} citations matched to source text` : null,
    d.run ? (d.run.isMock ? 'Mock (no AI)' : d.run.modelLabel) : 'Synthetic data',
    d.run && !d.run.isMock && d.run.usage.costUsd ? `$${d.run.usage.costUsd.toFixed(4)}` : null,
  ].filter(Boolean)
  return (
    <article
      className={cn(
        'group relative overflow-hidden rounded-xl border bg-white shadow-panel transition-[box-shadow,border-color] animate-rise-in',
        current ? 'border-accent-400 ring-1 ring-accent-400/40' : 'border-paper-line hover:border-[#D5CCBC] hover:shadow-pop',
      )}
      style={{ animationDelay: `${Math.min(delay, 8) * 40}ms` }}
      data-dossier={d.key}
    >
      <span className={cn('absolute inset-y-0 left-0 w-1', st.spine)} />
      <div className={cn('flex flex-col gap-3 pl-5 pr-4', compact ? 'h-full justify-between py-3' : 'py-4 sm:flex-row sm:items-center')}>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-2xs font-semibold uppercase tracking-[0.08em]">
            <span className="font-mono normal-case tracking-normal text-ink-500">
              {d.projectCode} · {d.label}
            </span>
            <span className={st.text}>{st.label}</span>
            {d.mode === 'live' && d.status === 'completed' && (d.isLatest ? (
              <span className="rounded bg-accent-50 px-1.5 py-px text-accent-700">Latest</span>
            ) : (
              <span className="inline-flex items-center gap-1 rounded bg-paper-deep px-1.5 py-px text-paper-ink">
                <Lock className="size-2.5" /> Earlier · read-only
              </span>
            ))}
            {current && <span className="rounded bg-navy-900 px-1.5 py-px text-white">Open now</span>}
            {d.run?.synthesisOf && <span className="rounded bg-[#F5F6FD] px-1.5 py-px text-[#3B4BA8]" data-synthesis-badge>Grand Synthesis · {d.run.synthesisOf.length} analyses</span>}
          </div>
          {d.run?.focus && !d.run.synthesisOf && (
            <div className="mt-1 text-[11px] text-ink-600" data-dossier-focus>
              Focus: {d.run.focus.join(' · ')}
            </div>
          )}
          <h3 className={cn('mt-1.5 line-clamp-2 font-serif font-semibold leading-snug text-navy-900', compact ? 'text-[15px]' : 'text-[17px]')}>{d.title}</h3>
          <div className="mt-1 truncate text-xs text-paper-ink">
            {d.projectName} · {d.mode === 'live' ? fmtWhen(d.date) : d.date}
            {d.by && <> · by {d.by}</>}
          </div>
          {!compact && <div className="mt-2.5 flex flex-wrap gap-1.5">
            {stats.map((s) => (
              <span key={s} className="tnum rounded-full border border-paper-line bg-paper px-2 py-0.5 text-[11px] text-ink-600">
                {s}
              </span>
            ))}
          </div>}
          {d.status === 'failed' && d.run?.error && !compact && <p className="mt-2 line-clamp-2 text-xs text-ink-500">{d.run.error}</p>}
        </div>
        {openable ? (
          <button
            onClick={open}
            className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-md border border-navy-900 bg-navy-900 px-4 text-sm font-medium text-white transition-colors hover:bg-navy-800 sm:h-9"
          >
            Open dossier <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
          </button>
        ) : recoverable && d.run ? (
          <Link
            to={`/run/${d.run.id}`}
            className="inline-flex h-10 shrink-0 items-center justify-center gap-1.5 rounded-md border border-navy-900 px-4 text-sm font-medium text-navy-900 transition-colors hover:bg-paper sm:h-9"
            data-open-recovery={d.run.id}
          >
            Review and resume <ArrowRight className="size-4" />
          </Link>
        ) : null}
      </div>
    </article>
  )
}
