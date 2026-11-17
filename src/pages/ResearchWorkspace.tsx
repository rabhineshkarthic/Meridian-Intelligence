import { CalendarClock, Check, ChevronDown, ChevronRight, CircleDot, FileStack, FolderKanban, HelpCircle, History, Pencil, Plus, Sparkles, Target, Trash2, Users } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import type { ResearchQuestion, RunInfo } from '@/data/types'
import { api } from '@/lib/api'
import { cn, initials } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Button, Input, Panel, PanelHeader, Segmented } from '@/components/ui/primitives'
import { ConfidenceMeter, PageHeader, ReliabilityDots, SourceIcon, SourceStatusLabel, VerificationPill } from '@/components/shared/intel'
import { AnalysisPanel, usePhaseTimer } from '@/components/shared/live'
import { NewProjectDialog } from '@/components/layout/NewProjectDialog'

const statusTone = { Open: 'neutral', 'In synthesis': 'indigo', Answered: 'accent' } as const

export default function ResearchWorkspace() {
  const { projects, project, setProjectId, addQuestion, editQuestion, deleteQuestion, verification, isLive } = useWorkspace()
  const [creating, setCreating] = useState(false)
  const [editingQ, setEditingQ] = useState<{ id: string; text: string } | null>(null)
  usePhaseTimer('setup', isLive)
  const navigate = useNavigate()
  const [expanded, setExpanded] = useState<string | null>(project.researchQuestions[0]?.id ?? null)
  const [draft, setDraft] = useState('')
  const [adding, setAdding] = useState(false)
  const [qFilter, setQFilter] = useState<'all' | ResearchQuestion['status']>('all')

  const questions = project.researchQuestions.filter((q) => qFilter === 'all' || q.status === qFilter)
  const count = (s: ResearchQuestion['status']) => project.researchQuestions.filter((q) => q.status === s).length

  const submit = () => {
    if (!draft.trim()) return
    addQuestion(draft.trim())
    setDraft('')
    setAdding(false)
  }

  return (
    <div>
      <PageHeader
        eyebrow="Research"
        title="Research Workspace"
        description="Organise research projects, the questions they must answer, and the documents that inform them."
        actions={
          <>
            <Button onClick={() => setCreating(true)}>
              <FolderKanban /> New project
            </Button>
            <Button variant="primary" onClick={() => setAdding(true)}>
              <Plus /> Research question
            </Button>
          </>
        }
      />
      <NewProjectDialog open={creating} onOpenChange={setCreating} />

      <div className="mx-auto grid max-w-[1440px] grid-cols-12 gap-4 px-6 py-5">
        {/* Projects */}
        <div className="col-span-12 space-y-4 lg:col-span-3">
          <Panel>
            <PanelHeader icon={<FolderKanban />} title="Projects" subtitle={`${projects.length}`} />
            <div className="p-1.5">
              {projects.map((p) => {
                const active = p.id === project.id
                return (
                  <button
                    key={p.id}
                    onClick={() => {
                      setProjectId(p.id)
                      setExpanded(null)
                    }}
                    className={cn(
                      'flex w-full items-start gap-2.5 rounded-md px-2.5 py-2.5 text-left transition-colors',
                      active ? 'bg-navy-900 text-white' : 'hover:bg-canvas',
                    )}
                  >
                    <span
                      className={cn(
                        'mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded font-mono text-[9.5px] font-semibold',
                        active ? 'bg-white/10 text-accent-400' : 'bg-navy-900 text-accent-400',
                      )}
                    >
                      {p.code.split('-')[0]}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className={cn('text-sm font-medium leading-snug', active ? 'text-white' : 'text-ink-900')}>{p.name}</div>
                      <div className={cn('mt-0.5 text-xs', active ? 'text-navy-300' : 'text-ink-500')}>
                        {p.mode === 'live' ? 'Live project' : 'Synthetic demo'} · {p.status}
                      </div>
                      <div className={cn('mt-2 text-2xs', active ? 'text-navy-300' : 'text-ink-500')}>{p.detail}</div>
                    </div>
                    {active && <Check className="mt-1 size-3.5 text-accent-400" />}
                  </button>
                )
              })}
            </div>
          </Panel>

          {isLive ? <ProjectBriefEditor /> : <Panel>
            <PanelHeader icon={<Target />} title="Project brief" />
            <dl className="space-y-3 px-4 py-3 text-sm">
              <div>
                <dt className="eyebrow mb-1">Objective</dt>
                <dd className="text-ink-700">{project.objective}</dd>
              </div>
              <div>
                <dt className="eyebrow mb-1.5">Scope</dt>
                <dd className="flex flex-wrap gap-1">
                  {project.scope.map((s) => (
                    <Badge key={s} tone="outline">
                      {s}
                    </Badge>
                  ))}
                </dd>
              </div>
              <div className="flex gap-6">
                <div>
                  <dt className="eyebrow mb-1 flex items-center gap-1">
                    <CalendarClock className="size-3" /> Due
                  </dt>
                  <dd className="tnum text-ink-800">{project.dueDate}</dd>
                </div>
                <div>
                  <dt className="eyebrow mb-1">Client</dt>
                  <dd className="text-ink-800">{project.client.replace('Synthetic client · ', '')}</dd>
                </div>
              </div>
              <div>
                <dt className="eyebrow mb-1.5 flex items-center gap-1">
                  <Users className="size-3" /> Team
                </dt>
                <dd className="flex -space-x-1.5">
                  {project.team.map((m) => (
                    <span
                      key={m}
                      title={m}
                      className="inline-flex size-7 items-center justify-center rounded-full bg-navy-700 text-[10px] font-semibold text-white ring-2 ring-white"
                    >
                      {initials(m)}
                    </span>
                  ))}
                </dd>
              </div>
            </dl>
          </Panel>}
        </div>

        {/* Questions */}
        <div className="col-span-12 space-y-4 lg:col-span-9">
          <Panel>
            <PanelHeader
              icon={<HelpCircle />}
              title="Research questions"
              subtitle="Each question is linked to the findings that answer it"
              actions={
                <Segmented
                  size="xs"
                  value={qFilter}
                  onChange={setQFilter}
                  options={[
                    { value: 'all', label: 'All', count: project.researchQuestions.length },
                    { value: 'Open', label: 'Open', count: count('Open') },
                    { value: 'In synthesis', label: 'In synthesis', count: count('In synthesis') },
                    { value: 'Answered', label: 'Answered', count: count('Answered') },
                  ]}
                />
              }
            />
            {adding && (
              <div className="flex items-center gap-2 border-b border-line-soft bg-accent-50/40 px-4 py-2.5">
                <CircleDot className="size-3.5 text-accent-500" />
                <Input
                  autoFocus
                  className="flex-1"
                  value={draft}
                  placeholder="e.g. How sensitive is compact BEV demand to incentive withdrawal in Germany?"
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') submit()
                    if (e.key === 'Escape') setAdding(false)
                  }}
                />
                <Button variant="accent" onClick={submit} disabled={!draft.trim()}>
                  Add
                </Button>
                <Button variant="ghost" onClick={() => setAdding(false)}>
                  Cancel
                </Button>
              </div>
            )}
            <div className="divide-y divide-line-soft">
              {questions.map((q) => {
                const open = expanded === q.id
                const linked = project.findings.filter((f) => q.findingIds.includes(f.id))
                const verifiedCount = linked.filter((f) => verification(f.id).status === 'verified').length
                return (
                  <div key={q.id}>
                    <button onClick={() => setExpanded(open ? null : q.id)} className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-canvas/60">
                      {open ? <ChevronDown className="size-3.5 text-ink-400" /> : <ChevronRight className="size-3.5 text-ink-400" />}
                      <span className="w-8 font-mono text-2xs text-ink-400">{q.id}</span>
                      <span className="flex-1 text-sm font-medium text-ink-900">{q.question}</span>
                      <span className="hidden text-xs text-ink-500 md:block">
                        {linked.length ? `${verifiedCount}/${linked.length} findings analyst-approved` : 'No findings yet'}
                      </span>
                      <span className="hidden w-[64px] text-right text-xs text-ink-500 md:block">{q.owner}</span>
                      <Badge tone={statusTone[q.status]} className="w-[84px] justify-center">
                        {q.status}
                      </Badge>
                    </button>
                    {open && (
                      <div className="animate-fade-in border-t border-line-soft bg-canvas/50 px-4 py-3 pl-[76px]">
                        {isLive && (
                          <div className="mb-2.5 flex items-center gap-2">
                            {editingQ?.id === q.id ? (
                              <>
                                <Input autoFocus className="flex-1" value={editingQ.text} onChange={(e) => setEditingQ({ id: q.id, text: e.target.value })} />
                                <Button size="xs" variant="accent" disabled={editingQ.text.trim().length < 8} onClick={() => editQuestion(q.id, editingQ.text.trim()).then(() => setEditingQ(null)).catch(() => undefined)}>
                                  Save
                                </Button>
                                <Button size="xs" variant="ghost" onClick={() => setEditingQ(null)}>
                                  Cancel
                                </Button>
                              </>
                            ) : (
                              <>
                                <Button size="xs" variant="ghost" onClick={() => setEditingQ({ id: q.id, text: q.question })}>
                                  <Pencil /> Edit
                                </Button>
                                <Button size="xs" variant="ghost" onClick={() => window.confirm(`Delete ${q.id}?`) && deleteQuestion(q.id).catch(() => undefined)}>
                                  <Trash2 /> Delete
                                </Button>
                              </>
                            )}
                          </div>
                        )}
                        {linked.length === 0 ? (
                          <div className="text-xs text-ink-500">
                            {isLive ? 'No findings linked yet. Run an analysis for this question below.' : 'No findings linked yet. This question will be included in the next synthesis run once relevant sources are ingested.'}
                          </div>
                        ) : (
                          <div className="space-y-1.5">
                            {linked.map((f) => (
                              <Link
                                key={f.id}
                                to={`/evidence?f=${f.id}`}
                                className="flex items-center gap-3 rounded-md border border-line bg-white px-3 py-2 hover:border-line-strong"
                              >
                                <span className="font-mono text-2xs text-ink-400">{f.id}</span>
                                <span className="flex-1 truncate text-sm text-ink-800">{f.title}</span>
                                <ConfidenceMeter score={f.confidenceScore} level={f.confidence} compact />
                                <VerificationPill status={verification(f.id).status} />
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </Panel>

          {isLive && (
            <Panel>
              <PanelHeader icon={<Sparkles />} title="AI analysis" subtitle="Synthesise the selected sources against one strategic question" />
              <div className="grid gap-5 p-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
                <AnalysisPanel />
                <RunHistory />
              </div>
            </Panel>
          )}

          <Panel>
            <PanelHeader
              icon={<FileStack />}
              title="Document library"
              subtitle={`${project.sources.length} documents`}
              actions={
                <Button size="xs" onClick={() => navigate('/sources')}>
                  Manage sources
                </Button>
              }
            />
            <div className="grid grid-cols-1 gap-px bg-line-soft md:grid-cols-2 xl:grid-cols-3">
              {project.sources.map((s) => (
                <Link key={s.id} to={`/sources?s=${s.id}`} className="flex items-start gap-3 bg-white px-4 py-3 hover:bg-canvas/60">
                  <SourceIcon type={s.type} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium text-ink-800">{s.title}</div>
                    <div className="truncate text-xs text-ink-500">
                      {s.publisher} · {s.date}
                    </div>
                    <div className="mt-1.5 flex items-center gap-3">
                      <SourceStatusLabel status={s.status} />
                      <ReliabilityDots level={s.reliability} />
                      <span className="font-mono text-2xs text-ink-400">{s.id}</span>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  )
}

function ProjectBriefEditor() {
  const { project, updateProject, deleteProject } = useWorkspace()
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({ name: '', client: '', objective: '', scope: '', dueDate: '' })
  const start = () => {
    setForm({
      name: project.name,
      client: project.client === '—' ? '' : project.client,
      objective: project.objective,
      scope: project.scope.join(', '),
      dueDate: project.dueDate === '—' ? '' : project.dueDate,
    })
    setEditing(true)
  }
  const save = () =>
    updateProject({ name: form.name.trim(), shortName: form.name.trim().slice(0, 40), client: form.client, objective: form.objective, scope: form.scope.split(',').map((x) => x.trim()).filter(Boolean), dueDate: form.dueDate })
      .then(() => setEditing(false))
      .catch(() => undefined)
  const field = 'mt-1 w-full rounded-md border border-line-strong bg-white px-2.5 py-1.5 text-sm text-ink-900 focus:border-accent-400 focus:outline-none'
  return (
    <Panel>
      <PanelHeader icon={<Target />} title="Project brief" actions={!editing && <Button size="xs" variant="ghost" onClick={start}><Pencil /> Edit</Button>} />
      {editing ? (
        <div className="space-y-2.5 px-4 py-3 text-sm">
          {(['name', 'client', 'dueDate'] as const).map((k) => (
            <label key={k} className="block">
              <span className="eyebrow">{k === 'dueDate' ? 'Due date' : k}</span>
              <input className={field} value={form[k]} placeholder={k === 'dueDate' ? 'YYYY-MM-DD' : ''} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
            </label>
          ))}
          <label className="block">
            <span className="eyebrow">Objective</span>
            <textarea rows={3} className={field} value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })} />
          </label>
          <label className="block">
            <span className="eyebrow">Scope (comma-separated)</span>
            <input className={field} value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })} />
          </label>
          <div className="flex items-center gap-2 pt-1">
            <Button size="xs" variant="accent" disabled={form.name.trim().length < 2} onClick={save}>Save</Button>
            <Button size="xs" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>
            <Button size="xs" variant="ghost" className="ml-auto text-signal-rose" onClick={() => window.confirm(`Delete “${project.name}” with all its sources, analyses and reviews for the whole team? Only the workspace administrator can do this; an archive copy is kept on the server.`) && deleteProject().catch(() => undefined)}>
              <Trash2 /> Delete project
            </Button>
          </div>
        </div>
      ) : (
        <dl className="space-y-3 px-4 py-3 text-sm">
          <div>
            <dt className="eyebrow mb-1">Objective</dt>
            <dd className="text-ink-700">{project.objective || <span className="text-ink-400">Not set</span>}</dd>
          </div>
          <div>
            <dt className="eyebrow mb-1.5">Scope</dt>
            <dd className="flex flex-wrap gap-1">
              {project.scope.length ? project.scope.map((s) => <Badge key={s} tone="outline">{s}</Badge>) : <span className="text-ink-400">Not set</span>}
            </dd>
          </div>
          <div className="flex gap-6">
            <div>
              <dt className="eyebrow mb-1 flex items-center gap-1"><CalendarClock className="size-3" /> Due</dt>
              <dd className="tnum text-ink-800">{project.dueDate}</dd>
            </div>
            <div>
              <dt className="eyebrow mb-1">Client</dt>
              <dd className="text-ink-800">{project.client}</dd>
            </div>
          </div>
          <div>
            <dt className="eyebrow mb-1">Updated</dt>
            <dd className="text-ink-700">{project.updated}</dd>
          </div>
        </dl>
      )}
    </Panel>
  )
}

function RunHistory() {
  const { project, activeRun } = useWorkspace()
  const [runs, setRuns] = useState<RunInfo[]>([])
  const latestId = project.analysis?.latestRun?.id
  useEffect(() => {
    api.listRuns(project.id).then(setRuns).catch(() => setRuns([]))
  }, [project.id, latestId, activeRun?.status])
  const current = project.analysis?.run?.id
  return (
    <div>
      <div className="eyebrow mb-1.5 flex items-center gap-1.5"><History className="size-3" /> Run history</div>
      {runs.length === 0 ? (
        <p className="text-xs text-ink-500">No analyses yet.</p>
      ) : (
        <ul className="max-h-[420px] space-y-1.5 overflow-y-auto">
          {runs.map((r) => (
            <li key={r.id} className={cn('rounded-md border px-3 py-2 text-xs', r.id === current ? 'border-accent-200 bg-accent-50/40' : 'border-line')}>
              <div className="flex items-center gap-2">
                <span className="font-mono font-semibold text-ink-800">{r.label}</span>
                <span className="text-ink-700">{r.modelLabel}</span>
                {r.id === current && <Badge tone="accent">Shown</Badge>}
                <span className={cn('ml-auto font-medium', r.status === 'failed' ? 'text-signal-rose' : r.status === 'completed' ? 'text-accent-700' : 'text-signal-indigo')}>{r.status}</span>
              </div>
              <div className="mt-1 truncate text-ink-500" title={r.question}>{r.question}</div>
              {(r.focus || r.synthesisOf) && (
                <div className="mt-0.5 text-2xs text-ink-600">
                  {r.synthesisOf ? `Grand Synthesis of ${r.synthesisOf.map((x) => x.runLabel).join(', ')}` : `Focus: ${r.focus!.join(' · ')}`}
                </div>
              )}
              <div className="tnum mt-1 flex flex-wrap gap-x-3 text-2xs text-ink-500">
                <span>{new Date(r.startedAt).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })}</span>
                <span>{r.sourceIds.length} sources</span>
                {r.durationMs != null && <span>{(r.durationMs / 1000).toFixed(1)}s</span>}
                {!r.isMock && r.usage.outputTokens > 0 && (
                  <span>{(r.usage.inputTokens + r.usage.cacheReadTokens + r.usage.cacheWriteTokens).toLocaleString()} in · {r.usage.outputTokens.toLocaleString()} out · ≈ ${r.usage.costUsd.toFixed(4)}</span>
                )}
                {r.citations && <span>{r.citations.valid}/{r.citations.total} quotes verified</span>}
                {r.revalidatedFrom && <span>re-checked from {r.revalidatedFrom} · no AI call, $0</span>}
              </div>
              {r.error && <div className="mt-1 text-2xs text-signal-rose">{r.error}</div>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
