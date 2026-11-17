import { AlertTriangle, ArrowDownUp, Building2, CheckCircle2, ChevronRight, FileSearch, Filter, Layers, Loader2, Pencil, Quote, ScanText, Search, Trash2, Upload, X, XCircle } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Reliability, Source, SourceType } from '@/data/types'
import { api, type SourceDetail } from '@/lib/api'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Button, Input, Panel, Segmented } from '@/components/ui/primitives'
import { EmptyState, PageHeader, ReliabilityDots, SourceIcon, SourceStatusLabel, sourceTypeIcon } from '@/components/shared/intel'
import { ExcerptText } from '@/components/shared/ExcerptText'
import { usePhaseTimer } from '@/components/shared/live'
import { NewProjectDialog } from '@/components/layout/NewProjectDialog'

const levelRank: Record<Reliability, number> = { High: 3, Medium: 2, Low: 1, Unrated: 0 }
const SOURCE_TYPES = Object.keys(sourceTypeIcon) as SourceType[]

function parseDate(d: string) {
  const t = Date.parse(d)
  return Number.isNaN(t) ? Date.now() : t
}

export default function SourceIntelligence() {
  const { project, isLive } = useWorkspace()
  usePhaseTimer('setup', isLive)
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('s')
  const [q, setQ] = useState('')
  const [type, setType] = useState<'all' | SourceType>('all')
  const [rel, setRel] = useState<'all' | Reliability>('all')
  const [sort, setSort] = useState<{ key: 'date' | 'reliability' | 'cited'; dir: 1 | -1 }>({ key: 'date', dir: -1 })
  const [ingestOpen, setIngestOpen] = useState(isLive && project.sources.length === 0)
  useEffect(() => {
    if (isLive && project.sources.length === 0) setIngestOpen(true)
  }, [isLive, project.id, project.sources.length])

  const citedBy = useMemo(() => {
    const m = new Map<string, Set<string>>()
    for (const f of project.findings)
      for (const e of f.evidence) {
        const sid = e.excerptId.split('-')[0]
        if (!m.has(sid)) m.set(sid, new Set())
        m.get(sid)!.add(f.id)
      }
    return m
  }, [project])

  const rows = useMemo(() => {
    const term = q.trim().toLowerCase()
    const list = project.sources.filter(
      (s) =>
        (type === 'all' || s.type === type) &&
        (rel === 'all' || s.reliability === rel) &&
        (!term || `${s.title} ${s.publisher} ${s.entities.join(' ')} ${s.id}`.toLowerCase().includes(term)),
    )
    const val = (s: Source) =>
      sort.key === 'date' ? parseDate(s.date) : sort.key === 'reliability' ? levelRank[s.reliability] : citedBy.get(s.id)?.size ?? 0
    return [...list].sort((a, b) => (val(a) - val(b)) * sort.dir)
  }, [project, q, type, rel, sort, citedBy])

  const selected = project.sources.find((s) => s.id === selectedId)
  const select = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('s', id)
    else next.delete('s')
    setParams(next, { replace: true })
  }

  const toggleSort = (key: typeof sort.key) => setSort((s) => ({ key, dir: s.key === key ? ((s.dir * -1) as 1 | -1) : -1 }))

  const typeCounts = SOURCE_TYPES.map((t) => ({ t, n: project.sources.filter((s) => s.type === t).length })).filter((x) => x.n > 0)
  const totalExcerpts = project.sources.reduce((a, s) => a + s.excerpts.length, 0)

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        eyebrow="Research"
        title="Source Intelligence"
        description={isLive ? 'Uploaded documents, their extracted text and where each one is cited in the analysis.' : 'Every document feeding the synthesis, with reliability, extracted evidence and where it is cited.'}
        actions={
          <Button variant="primary" onClick={() => setIngestOpen((v) => !v)}>
            <Upload /> {isLive ? 'Upload documents' : 'Ingest sources'}
          </Button>
        }
      >
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 pb-3 text-xs text-ink-500">
          <span>
            <span className="tnum font-semibold text-ink-800">{project.sources.length}</span> documents
          </span>
          <span>
            <span className="tnum font-semibold text-ink-800">{totalExcerpts}</span> {isLive ? 'quotations cited in the analysis' : 'evidence excerpts indexed'}
          </span>
          <span>
            <span className="tnum font-semibold text-ink-800">{project.sources.reduce((a, s) => a + s.pages, 0)}</span> PDF pages
          </span>
          {isLive && (
            <span>
              <span className="tnum font-semibold text-ink-800">{project.sources.reduce((a, s) => a + (s.passageCount ?? 0), 0)}</span> passages extracted
            </span>
          )}
          <span className="flex flex-wrap items-center gap-1.5">
            {typeCounts.map(({ t, n }) => (
              <Badge key={t} tone="outline">
                {t} <span className="tnum text-ink-400">{n}</span>
              </Badge>
            ))}
          </span>
        </div>
      </PageHeader>

      {ingestOpen && <IngestPanel />}

      <div className="mx-auto flex w-full max-w-[1440px] min-h-0 flex-1 gap-4 px-6 py-5">
        <Panel className="flex min-w-0 flex-1 flex-col overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 border-b border-line-soft px-3 py-2">
            <Input icon={<Search />} placeholder="Search title, publisher, entity…" value={q} onChange={(e) => setQ(e.target.value)} className="w-[260px]" />
            <div className="flex items-center gap-1.5">
              <Filter className="size-3.5 text-ink-400" />
              <select
                value={type}
                onChange={(e) => setType(e.target.value as typeof type)}
                className="h-7 rounded-md border border-line-strong bg-white px-2 text-sm text-ink-700 focus:outline-none"
              >
                <option value="all">All types</option>
                {typeCounts.map(({ t }) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>
            <Segmented
              size="xs"
              value={rel}
              onChange={setRel}
              options={[
                { value: 'all', label: 'Any reliability' },
                { value: 'High', label: 'High' },
                { value: 'Medium', label: 'Medium' },
                { value: 'Low', label: 'Low' },
                ...(isLive ? [{ value: 'Unrated' as const, label: 'Unrated' }] : []),
              ]}
            />
            <span className="ml-auto text-xs text-ink-500">
              {rows.length} of {project.sources.length}
            </span>
          </div>
          <div className="scroll-thin min-h-0 flex-1 overflow-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 z-10 bg-white">
                <tr className="border-b border-line text-left text-2xs font-semibold uppercase tracking-wide text-ink-500">
                  <th className="w-12 py-2 pl-4 font-semibold">ID</th>
                  <th className="whitespace-nowrap py-2 pr-4 font-semibold">Source</th>
                  <th className="hidden py-2 pr-4 font-semibold lg:table-cell">Type</th>
                  <th className="whitespace-nowrap py-2 pr-4 font-semibold">
                    <button onClick={() => toggleSort('date')} className="inline-flex items-center gap-1 uppercase hover:text-ink-800">
                      Published <ArrowDownUp className={cn('size-3', sort.key === 'date' ? 'text-ink-800' : 'text-ink-300')} />
                    </button>
                  </th>
                  <th className="whitespace-nowrap py-2 pr-4 font-semibold">
                    <button onClick={() => toggleSort('reliability')} className="inline-flex items-center gap-1 uppercase hover:text-ink-800">
                      Reliability <ArrowDownUp className={cn('size-3', sort.key === 'reliability' ? 'text-ink-800' : 'text-ink-300')} />
                    </button>
                  </th>
                  <th className="whitespace-nowrap py-2 pr-4 font-semibold">
                    <button onClick={() => toggleSort('cited')} className="inline-flex items-center gap-1 uppercase hover:text-ink-800">
                      Cited by <ArrowDownUp className={cn('size-3', sort.key === 'cited' ? 'text-ink-800' : 'text-ink-300')} />
                    </button>
                  </th>
                  <th className="py-2 pr-4 font-semibold">Status</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => {
                  const cites = citedBy.get(s.id)
                  const active = s.id === selectedId
                  return (
                    <tr
                      key={s.id}
                      onClick={() => select(active ? null : s.id)}
                      className={cn(
                        'cursor-pointer border-b border-line-soft transition-colors',
                        active ? 'bg-accent-50/60' : 'hover:bg-canvas/70',
                      )}
                    >
                      <td className="relative py-2.5 pl-4 font-mono text-2xs text-ink-400">
                        {active && <span className="absolute inset-y-0 left-0 w-[3px] bg-accent-500" />}
                        {s.id}
                      </td>
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2.5">
                          <SourceIcon type={s.type} />
                          <div className="min-w-0">
                            <div className="max-w-[380px] truncate font-medium text-ink-900">{s.title}</div>
                            <div className="truncate text-xs text-ink-500">{s.publisher}</div>
                          </div>
                        </div>
                      </td>
                      <td className="hidden whitespace-nowrap py-2.5 pr-4 text-xs text-ink-600 lg:table-cell">{s.type}</td>
                      <td className="tnum whitespace-nowrap py-2.5 pr-4 text-xs text-ink-600">{s.date}</td>
                      <td className="py-2.5 pr-4">
                        <ReliabilityDots level={s.reliability} />
                      </td>
                      <td className="py-2.5 pr-4">
                        {cites?.size ? (
                          <span className="flex gap-0.5">
                            {Array.from(cites).map((f) => (
                              <span key={f} className="rounded bg-navy-900/[0.06] px-1 font-mono text-[10px] text-ink-700">
                                {f}
                              </span>
                            ))}
                          </span>
                        ) : (
                          <span className="text-xs text-ink-400">—</span>
                        )}
                      </td>
                      <td className="py-2.5 pr-4">
                        <SourceStatusLabel status={s.status} />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {rows.length === 0 &&
              (project.sources.length === 0 ? (
                <EmptyState icon={Upload} title="No documents yet" description="Upload PDF, DOCX, TXT or Markdown files to start." />
              ) : (
                <EmptyState icon={FileSearch} title="No sources match" description="Adjust the search or filters." />
              ))}
          </div>
        </Panel>

        {selected && isLive && <LiveSourceDetail key={selected.id} source={selected} onClose={() => select(null)} />}
        {selected && !isLive && <SyntheticSourceDetail source={selected} onClose={() => select(null)} />}
      </div>
    </div>
  )
}

/** Read-only detail of a source in the synthetic demonstration project. */
export function SyntheticSourceDetail({ source, onClose }: { source: Source; onClose: () => void }) {
  const { project } = useWorkspace()
  return (
    <Panel className="flex w-full max-w-[400px] shrink-0 animate-fade-in flex-col overflow-hidden">
      <div className="flex items-start gap-3 border-b border-line-soft px-4 py-3">
        <SourceIcon type={source.type} className="size-8" />
        <div className="min-w-0 flex-1">
          <div className="font-mono text-2xs text-ink-400">
            {source.id} · {source.type}
          </div>
          <div className="text-sm font-semibold leading-snug text-ink-900">{source.title}</div>
          <div className="text-xs text-ink-500">{source.publisher}</div>
        </div>
        <button onClick={() => onClose()} className="rounded p-1 text-ink-400 hover:bg-canvas hover:text-ink-700" aria-label="Close">
          <X className="size-4" />
        </button>
      </div>
      <div className="scroll-thin min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-3">
        <p className="text-sm text-ink-700">{source.summary}</p>
        <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-md border border-line bg-line text-xs">
          {[
            ['Published', source.date],
            ['Region', source.region],
            ['Pages', String(source.pages)],
            ['Added', source.added],
            ['Reliability', source.reliability],
            ['Excerpts', String(source.excerpts.length)],
          ].map(([k, v]) => (
            <div key={k} className="bg-white px-2.5 py-2">
              <dt className="text-2xs text-ink-500">{k}</dt>
              <dd className="tnum truncate font-medium text-ink-800">{v}</dd>
            </div>
          ))}
        </dl>
        {source.entities.length > 0 && (
          <div>
            <div className="eyebrow mb-1.5">Entities detected</div>
            <div className="flex flex-wrap gap-1">
              {source.entities.map((e) => (
                <Badge key={e} tone="outline">
                  <Building2 className="text-ink-400" />
                  {e}
                </Badge>
              ))}
            </div>
          </div>
        )}
        <div>
          <div className="eyebrow mb-1.5">Extracted evidence</div>
          {source.excerpts.length === 0 ? (
            <div className="rounded-md border border-dashed border-line-strong bg-canvas/60 px-3 py-4 text-center text-xs text-ink-500">
              {source.status === 'Processed' ? 'No citable claims extracted.' : 'Extraction pending — excerpts will appear once processing completes.'}
            </div>
          ) : (
            <div className="space-y-2">
              {source.excerpts.map((ex) => {
                const findings = project.findings.filter((f) => f.evidence.some((e) => e.excerptId === ex.id))
                return (
                  <div key={ex.id} className="rounded-md border border-line bg-white p-2.5">
                    <div className="mb-1 flex items-center justify-between text-2xs text-ink-500">
                      <span className="font-mono">{ex.id}</span>
                      <span>{ex.location}</span>
                    </div>
                    <p className="font-serif text-[13px] leading-relaxed text-ink-800">“{ex.text}”</p>
                    {findings.length > 0 && (
                      <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-line-soft pt-2">
                        <span className="text-2xs text-ink-500">Cited in</span>
                        {findings.map((f) => (
                          <Link
                            key={f.id}
                            to={`/evidence?f=${f.id}`}
                            className="rounded bg-accent-50 px-1 font-mono text-[10px] text-accent-700 ring-1 ring-inset ring-accent-200 hover:bg-accent-100"
                          >
                            {f.id}
                          </Link>
                        ))}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
        </div>
      </div>
    </Panel>
  )
}

const ACCEPT = '.pdf,.docx,.txt,.md,.markdown'

function IngestPanel() {
  const { isLive, uploadSources, backend } = useWorkspace()
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)
  const [creating, setCreating] = useState(false)
  const [result, setResult] = useState<{ accepted: Source[]; rejected: { filename: string; error: string }[] } | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const limits = backend.config?.limits
  const demo = !!backend.config?.demoMode

  const send = async (files: File[]) => {
    if (!files.length) return
    setBusy(true)
    setResult(null)
    try {
      for (let i = 0; i < files.length; i += 10) {
        const r = await uploadSources(files.slice(i, i + 10))
        setResult((prev) => ({ accepted: [...(prev?.accepted ?? []), ...r.accepted], rejected: [...(prev?.rejected ?? []), ...r.rejected] }))
      }
    } catch {
      /* surfaced as a notice */
    } finally {
      setBusy(false)
      if (input.current) input.current.value = ''
    }
  }

  const steps = [
    { icon: ScanText, t: 'Validate & extract', d: 'PDF, DOCX, TXT, Markdown; scanned pages flagged' },
    { icon: Quote, t: 'Passages', d: 'Stable IDs with page or section references' },
    { icon: Building2, t: 'AI synthesis', d: 'Claude reads all selected sources together' },
    { icon: Layers, t: 'Citation check', d: 'Every quotation matched against the text' },
  ]

  return (
    <div className="animate-fade-in border-b border-line bg-white">
      <NewProjectDialog open={creating} onOpenChange={setCreating} />
      <div className="mx-auto grid max-w-[1440px] grid-cols-12 gap-6 px-6 py-4">
        <div className="col-span-12 lg:col-span-5">
          <div className="eyebrow mb-2">Upload documents</div>
          {!isLive ? (
            <div className="rounded-lg border border-dashed border-signal-amber/50 bg-[#FBF3E3]/50 p-4 text-sm text-[#8A5D0A]">
              This is the synthetic demonstration project; its sources are fixed. Create a live project to upload and analyse your own documents.
              <div className="mt-3">
                <Button variant="primary" disabled={backend.online === false || demo} onClick={() => setCreating(true)}>
                  New project
                </Button>
                {backend.online === false && <span className="ml-2 text-xs">Backend offline</span>}
              </div>
            </div>
          ) : demo ? (
            <div className="rounded-lg border border-dashed border-signal-amber/50 bg-[#FBF3E3]/50 p-4 text-sm text-[#8A5D0A]">
              Uploading documents is turned off in this shared demo. The three sources below are fictional sample documents; open any of them to read the extracted
              passages the analysis cites.
            </div>
          ) : (
            <>
              <button
                type="button"
                onClick={() => input.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault()
                  setDrag(true)
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDrag(false)
                  send(Array.from(e.dataTransfer.files))
                }}
                className={cn(
                  'flex w-full flex-col items-center justify-center rounded-lg border border-dashed px-4 py-6 text-center transition-colors',
                  drag ? 'border-accent-400 bg-accent-50/60' : 'border-line-strong bg-canvas/70 hover:border-ink-400',
                )}
              >
                {busy ? <Loader2 className="size-5 animate-spin text-accent-600" /> : <Upload className="size-5 text-ink-400" />}
                <span className="mt-2 text-sm font-medium text-ink-800">{busy ? 'Uploading and extracting…' : 'Drop files here or click to choose'}</span>
                <span className="mt-0.5 text-2xs text-ink-500">
                  PDF, DOCX, TXT, Markdown · up to {limits?.maxFileMb ?? 15} MB each · {limits?.maxSources ?? 25} documents per project
                </span>
              </button>
              <input ref={input} type="file" multiple accept={ACCEPT} className="hidden" data-testid="file-input" onChange={(e) => send(Array.from(e.target.files ?? []))} />
              {result && (
                <ul className="mt-2 space-y-1 text-xs">
                  {result.accepted.map((s) => (
                    <li key={s.id} className="flex items-start gap-1.5 text-ink-700">
                      {s.status === 'Processed' ? <CheckCircle2 className="mt-px size-3.5 shrink-0 text-accent-600" /> : <AlertTriangle className="mt-px size-3.5 shrink-0 text-signal-amber" />}
                      <span>
                        <span className="font-mono text-ink-500">{s.id}</span> {s.filename} — {s.passageCount} passages
                        {s.status !== 'Processed' && <span className="text-[#8A5D0A]"> · {s.status}: {s.warnings?.[s.warnings.length - 1]}</span>}
                      </span>
                    </li>
                  ))}
                  {result.rejected.map((r) => (
                    <li key={r.filename} className="flex items-start gap-1.5 text-[#9C3A5E]">
                      <XCircle className="mt-px size-3.5 shrink-0" />
                      <span>
                        {r.filename} — {r.error}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="mt-2 text-2xs text-ink-400">Use public or synthetic documents. Content is sent to the Anthropic API only when you run an analysis.</p>
            </>
          )}
        </div>
        <div className="col-span-12 lg:col-span-7">
          <div className="eyebrow mb-2">Pipeline</div>
          <div className="grid grid-cols-4 gap-2">
            {steps.map((step, i) => (
              <div key={step.t} className="relative rounded-md border border-line bg-white p-2.5">
                <div className="flex items-center gap-1.5">
                  <span className="inline-flex size-5 items-center justify-center rounded bg-navy-900 font-mono text-[10px] text-accent-400">{i + 1}</span>
                  <step.icon className="size-3.5 text-ink-400" />
                </div>
                <div className="mt-1.5 text-xs font-semibold text-ink-800">{step.t}</div>
                <div className="text-2xs text-ink-500">{step.d}</div>
                {i < 3 && <ChevronRight className="absolute -right-2.5 top-1/2 z-10 size-3.5 -translate-y-1/2 rounded-full bg-canvas text-ink-400" />}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

const EDIT_TYPES = Object.keys(sourceTypeIcon) as SourceType[]

export function LiveSourceDetail({ source, onClose }: { source: Source; onClose: () => void }) {
  const { project, updateSource, removeSource } = useWorkspace()
  const [detail, setDetail] = useState<SourceDetail | null>(null)
  const [tab, setTab] = useState<'evidence' | 'text'>(source.excerpts.length ? 'evidence' : 'text')
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState({ title: source.title, publisher: source.publisher === 'Uploaded document' ? '' : source.publisher, type: source.type, date: source.rawDate ?? '', reliability: source.reliability, region: source.region === '—' ? '' : source.region, origin: source.origin ?? '' })

  useEffect(() => {
    api.getSource(project.id, source.id).then(setDetail).catch(() => setDetail(null))
  }, [project.id, source.id])

  const cited = new Map(source.excerpts.map((e) => [e.passageId, e]))
  const save = () => updateSource(source.id, form).then(() => setEditing(false)).catch(() => undefined)
  const field = 'mt-0.5 h-7 w-full rounded-md border border-line-strong bg-white px-2 text-xs text-ink-900 focus:border-accent-400 focus:outline-none'

  return (
    <Panel className="flex w-full max-w-[440px] shrink-0 animate-fade-in flex-col overflow-hidden">
      <div className="flex items-start gap-3 border-b border-line-soft px-4 py-3">
        <SourceIcon type={source.type} className="size-8" />
        <div className="min-w-0 flex-1">
          <div className="font-mono text-2xs text-ink-400">
            {source.id} · {source.filename}
          </div>
          <div className="text-sm font-semibold leading-snug text-ink-900">{source.title}</div>
          <div className="text-xs text-ink-500">{source.publisher}</div>
        </div>
        <button onClick={onClose} className="rounded p-1 text-ink-400 hover:bg-canvas hover:text-ink-700" aria-label="Close">
          <X className="size-4" />
        </button>
      </div>
      <div className="scroll-thin min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-3">
        {(source.warnings ?? []).map((w) => (
          <div key={w} className="flex gap-1.5 rounded-md bg-[#FBF3E3] px-2.5 py-2 text-xs text-[#8A5D0A]">
            <AlertTriangle className="mt-px size-3.5 shrink-0" /> {w}
          </div>
        ))}
        {editing ? (
          <div className="grid grid-cols-2 gap-2 rounded-md border border-line p-2.5">
            <label className="col-span-2 text-2xs text-ink-500">
              Title
              <input className={field} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
            </label>
            <label className="text-2xs text-ink-500">
              Publisher
              <input className={field} value={form.publisher} onChange={(e) => setForm({ ...form, publisher: e.target.value })} />
            </label>
            <label className="text-2xs text-ink-500">
              Publication date
              <input className={field} value={form.date} placeholder="YYYY-MM-DD" onChange={(e) => setForm({ ...form, date: e.target.value })} />
            </label>
            <label className="text-2xs text-ink-500">
              Type
              <select className={field} value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as SourceType })}>
                {EDIT_TYPES.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>
            <label className="text-2xs text-ink-500">
              Reliability (analyst rating)
              <select className={field} value={form.reliability} onChange={(e) => setForm({ ...form, reliability: e.target.value as Reliability })}>
                {(['Unrated', 'High', 'Medium', 'Low'] as const).map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>
            <label className="col-span-2 text-2xs text-ink-500">
              Region
              <input className={field} value={form.region} onChange={(e) => setForm({ ...form, region: e.target.value })} />
            </label>
            <label className="col-span-2 text-2xs text-ink-500">
              Underlying source (organisation or dataset, if different from the publisher)
              <input className={field} value={form.origin} placeholder="e.g. the research group or dataset this report is based on" onChange={(e) => setForm({ ...form, origin: e.target.value })} />
              <span className="mt-0.5 block text-[10.5px] text-ink-400">Documents with the same underlying source count as one independent source when findings are corroborated.</span>
            </label>
            <div className="col-span-2 flex gap-2 pt-1">
              <Button size="xs" variant="accent" disabled={!form.title.trim()} onClick={save}>
                Save
              </Button>
              <Button size="xs" variant="ghost" onClick={() => setEditing(false)}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <dl className="grid grid-cols-3 gap-px overflow-hidden rounded-md border border-line bg-line text-xs">
            {[
              ['Published', source.date],
              ['Status', source.status],
              ['Format', (source.kind ?? '').toUpperCase()],
              ['Pages', source.pages ? String(source.pages) : '—'],
              ['Passages', String(source.passageCount ?? 0)],
              ['Characters', (source.charCount ?? 0).toLocaleString()],
              ['Reliability', source.reliability],
              ['Region', source.region],
              ['Independent source', source.independenceGroup ?? '—'],
              ['Added', source.added],
            ].map(([k, v]) => (
              <div key={k} className="bg-white px-2.5 py-2">
                <dt className="text-2xs text-ink-500">{k}</dt>
                <dd className="tnum truncate font-medium text-ink-800">{v}</dd>
              </div>
            ))}
          </dl>
        )}
        {!editing && (
          <div className="flex gap-2">
            <Button size="xs" onClick={() => setEditing(true)}>
              <Pencil /> Edit metadata
            </Button>
            <Button
              size="xs"
              variant="ghost"
              className="text-signal-rose"
              onClick={() => window.confirm(`Remove ${source.id} (${source.filename})? Its extracted text and file are deleted, and its evidence disappears from the current analysis.`) && removeSource(source.id).then(onClose).catch(() => undefined)}
            >
              <Trash2 /> Remove source
            </Button>
          </div>
        )}
        {source.entities.length > 0 && (
          <div>
            <div className="eyebrow mb-1.5">Companies from the analysis found in this text</div>
            <div className="flex flex-wrap gap-1">
              {source.entities.map((e) => (
                <Badge key={e} tone="outline">
                  <Building2 className="text-ink-400" />
                  {e}
                </Badge>
              ))}
            </div>
          </div>
        )}
        <Segmented
          size="xs"
          value={tab}
          onChange={setTab}
          options={[
            { value: 'evidence', label: 'Cited quotations', count: source.excerpts.length },
            { value: 'text', label: 'Extracted text', count: source.passageCount ?? 0 },
          ]}
        />
        {tab === 'evidence' ? (
          source.excerpts.length === 0 ? (
            <div className="rounded-md border border-dashed border-line-strong bg-canvas/60 px-3 py-4 text-center text-xs text-ink-500">
              {project.analysis?.run ? 'The current analysis does not cite this document.' : 'No analysis yet.'}
            </div>
          ) : (
            <div className="space-y-2">
              {source.excerpts.map((ex) => {
                const findings = project.findings.filter((f) => f.evidence.some((e) => e.excerptId === ex.id))
                return (
                  <div key={ex.id} className="rounded-md border border-line bg-white p-2.5">
                    <div className="mb-1 flex items-center justify-between text-2xs text-ink-500">
                      <span className="font-mono">
                        {ex.id} · passage {ex.passageId}
                      </span>
                      <span>{ex.location}</span>
                    </div>
                    <p className="font-serif text-[13px] leading-relaxed text-ink-800">
                      <ExcerptText text={ex.text} highlight={ex.highlight} />
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-line-soft pt-2 text-2xs text-ink-500">
                      <span>Quote {ex.match === 'exact' ? 'matched exactly' : ex.match === 'relocated' ? 'matched in a different passage than cited' : 'matched (typography normalised)'}</span>
                      {findings.length > 0 && <span className="ml-auto">Cited in</span>}
                      {findings.map((f) => (
                        <Link key={f.id} to={`/evidence?f=${f.id}`} className="rounded bg-accent-50 px-1 font-mono text-[10px] text-accent-700 ring-1 ring-inset ring-accent-200 hover:bg-accent-100">
                          {f.id}
                        </Link>
                      ))}
                    </div>
                  </div>
                )
              })}
            </div>
          )
        ) : !detail ? (
          <div className="flex items-center gap-2 text-xs text-ink-500">
            <Loader2 className="size-3.5 animate-spin" /> Loading extracted text…
          </div>
        ) : detail.passages.length === 0 ? (
          <div className="rounded-md border border-dashed border-line-strong bg-canvas/60 px-3 py-4 text-center text-xs text-ink-500">No text could be extracted from this file.</div>
        ) : (
          <ol className="space-y-1.5">
            {detail.passages.map((p) => {
              const ex = cited.get(p.id)
              return (
                <li key={p.id} className={cn('rounded-md border px-2.5 py-2', ex ? 'border-accent-200 bg-accent-50/30' : 'border-line-soft')}>
                  <div className="mb-0.5 flex justify-between font-mono text-[10px] text-ink-400">
                    <span>{p.id}</span>
                    <span>{p.location}</span>
                  </div>
                  <p className="text-xs leading-relaxed text-ink-700">{p.text}</p>
                </li>
              )
            })}
          </ol>
        )}
      </div>
    </Panel>
  )
}
