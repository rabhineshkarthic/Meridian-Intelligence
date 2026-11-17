import { AlertTriangle, ArrowRight, Loader2, Plus, Upload, XCircle } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import type { Source } from '@/data/types'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Button } from '@/components/ui/primitives'
import { AnalysisPanel, usePhaseTimer, useSourceSelection } from '@/components/shared/live'
import { Block, Nothing, StageHeader } from '@/components/shared/research'
import { SourceCoverageChart } from '@/components/charts/evidence'
import { SourceCoverageSummary } from '@/components/visual/coverage'
import { LiveSourceDetail, SyntheticSourceDetail } from './SourceIntelligence'

const FALLBACK_ACCEPT = ['.pdf', '.docx', '.txt', '.md', '.markdown']

/** Extraction quality in words an analyst can act on. */
function extraction(s: Source): { label: string; detail?: string; tone: 'full' | 'partial' | 'none' | 'pending' } {
  if (s.status === 'Processed') return { label: 'Full text', tone: 'full' }
  if (s.status === 'Partial') {
    const pages = s.warnings?.map((w) => w.match(/(\d+) of (\d+) pages? had no extractable text/i)).find(Boolean)
    return { label: 'Partial', detail: pages ? `${pages[1]} of ${pages[2]} pages without text` : 'Some text could not be extracted', tone: 'partial' }
  }
  if (s.status === 'Unreadable') return { label: 'No readable text', detail: s.warnings?.[s.warnings.length - 1], tone: 'none' }
  return { label: s.status, tone: 'pending' }
}

/** Publication date only when the document states it; dates read from file metadata are marked as unconfirmed. */
function published(s: Source) {
  if (!s.date || s.date === '—') return { text: 'Not stated', note: undefined }
  const fromMeta = s.warnings?.some((w) => /date taken from/i.test(w))
  return { text: s.date, note: fromMeta ? 'unconfirmed' : undefined }
}

/** Stage 1: the documents behind the research question, how well each was extracted, and which ones the next analysis reads. */
export default function SourceIntegration() {
  const { project, isLive, readOnly, backend } = useWorkspace()
  usePhaseTimer('setup', isLive)
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('s')
  const detail = project.sources.find((s) => s.id === selectedId)
  const selection = useSourceSelection()
  const demo = !!backend.config?.demoMode
  const canUpload = isLive && !readOnly && !demo && backend.online !== false
  const run = project.analysis?.run
  const open = (id: string | null) => {
    const next = new URLSearchParams(params)
    if (id) next.set('s', id)
    else next.delete('s')
    setParams(next, { replace: true })
  }

  const cited = useMemo(() => {
    const m = new Map<string, number>()
    for (const s of project.sources) m.set(s.id, s.excerpts.length)
    return m
  }, [project])
  const words = project.sources.reduce((a, s) => a + (s.wordCount ?? 0), 0)
  const full = project.sources.filter((s) => s.status === 'Processed').length
  const partial = project.sources.filter((s) => s.status === 'Partial').length
  const unreadable = project.sources.filter((s) => s.status === 'Unreadable').length
  const allSelected = selection.readable.length > 0 && selection.selected.length === selection.readable.length

  return (
    <div className="min-h-full bg-canvas">
      <StageHeader
        stage={1}
        title="Source Integration"
        description="The documents behind this research question, how well each was extracted, and how much of each the AI actually read. Nothing is sent to the AI until you confirm the cost of an analysis."
        actions={
          <Button onClick={() => navigate('/', { state: { fresh: Date.now() } })}>
            <Plus /> New analysis
          </Button>
        }
      />

      <div className="mx-auto flex max-w-[1440px] flex-col gap-5 px-6 py-5 lg:flex-row lg:items-start">
        <div className="min-w-0 flex-1 space-y-5">
          <QuestionBlock />

          <Block
            id="coverage"
            title="Source coverage and contribution"
            note={project.analysis?.run ? `What ${project.analysis.run.label} read and cited, per document. Select a row to inspect its passages.` : 'Indexed passages per document.'}
          >
            <SourceCoverageSummary onOpen={(id) => open(id)} />
            <div className="p-4">
              <SourceCoverageChart onOpen={(id) => open(id)} />
            </div>
          </Block>

          <Block
            title="Documents"
            count={project.sources.length}
            note={
              project.sources.length > 0 && (
                <>
                  {isLive && words > 0 && <>{words.toLocaleString()} extracted words · </>}
                  {full} full text{partial ? ` · ${partial} partial` : ''}
                  {unreadable ? ` · ${unreadable} without readable text` : ''}
                  {run && ` · ${run.label} analysed ${run.sourceIds.length}`}
                </>
              )
            }
          >
            {canUpload && <Uploader />}
            {project.sources.length === 0 ? (
              <Nothing>No documents yet. Add PDF, DOCX, TXT or Markdown files to begin.</Nothing>
            ) : (
              <div className="scroll-thin overflow-x-auto">
                <table className={cn('w-full text-sm', !detail && 'min-w-[680px]')} data-testid="source-table">
                  <thead>
                    <tr className="border-b border-line text-left text-[11px] font-medium text-ink-500">
                      {isLive && (
                        <th className="w-9 py-2 pl-3">
                          <input
                            type="checkbox"
                            aria-label="Select all readable documents for the next analysis"
                            checked={allSelected}
                            disabled={readOnly || selection.readable.length === 0}
                            onChange={() => selection.setSelected(allSelected ? [] : selection.readable.map((s) => s.id))}
                            className="accent-[#14917F]"
                          />
                        </th>
                      )}
                      <th className="w-12 py-2 pl-3">ID</th>
                      <th className="py-2 pr-4">Document</th>
                      {!detail && <th className="py-2 pr-4">Published</th>}
                      {isLive && !detail && <th className="py-2 pr-4">Scope</th>}
                      <th className="py-2 pr-4">Extraction</th>
                      <th className="py-2 pr-4 text-right">Words</th>
                      {!detail && <th className="py-2 pr-3">{run ? `In ${run.label}` : 'Analysed'}</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {project.sources.map((s) => {
                      const ex = extraction(s)
                      const pub = published(s)
                      const readable = selection.readable.some((r) => r.id === s.id)
                      const inRun = run?.sourceIds.includes(s.id)
                      const active = s.id === selectedId
                      return (
                        <tr
                          key={s.id}
                          data-source={s.id}
                          onClick={() => open(active ? null : s.id)}
                          className={cn('cursor-pointer border-b border-line-soft align-top last:border-0', active ? 'bg-accent-50/60' : 'hover:bg-canvas/70')}
                        >
                          {isLive && (
                            <td className="py-2.5 pl-3" onClick={(e) => e.stopPropagation()}>
                              <input
                                type="checkbox"
                                aria-label={`Include ${s.id} in the next analysis`}
                                checked={selection.selected.includes(s.id)}
                                disabled={!readable || readOnly}
                                onChange={(e) => selection.setSelected((sel) => (e.target.checked ? [...sel, s.id] : sel.filter((x) => x !== s.id)))}
                                className="accent-[#14917F]"
                              />
                            </td>
                          )}
                          <td className="py-2.5 pl-3 font-mono text-xs text-ink-500">{s.id}</td>
                          <td className="max-w-[250px] py-2.5 pr-4">
                            <div className="truncate font-medium text-ink-900">{s.title}</div>
                            <div className="truncate text-xs text-ink-500">
                              {s.kind ? s.kind.toUpperCase() : s.type} · {s.filename ?? s.publisher}
                            </div>
                          </td>
                          {!detail && (
                            <td className="whitespace-nowrap py-2.5 pr-4 text-xs text-ink-700">
                              {pub.text}
                              {pub.note && <div className="text-[11px] text-ink-400" title="Taken from the file's metadata, not stated in the document">{pub.note}</div>}
                            </td>
                          )}
                          {isLive && !detail && (
                            <td className="whitespace-nowrap py-2.5 pr-4 text-xs text-ink-700" data-source-scope={s.scope ?? 'unknown'} title={s.region && s.region !== '—' ? `Region: ${s.region}` : 'Region not set'}>
                              {s.scope ?? <span className="text-ink-400">Not set</span>}
                            </td>
                          )}
                          <td className="py-2.5 pr-4 text-xs">
                            <span className={cn('inline-flex items-center gap-1.5 whitespace-nowrap', ex.tone === 'full' ? 'text-ink-700' : ex.tone === 'partial' ? 'text-[#8A5D0A]' : ex.tone === 'none' ? 'text-signal-rose' : 'text-ink-500')}>
                              <span className={cn('size-1.5 rounded-full', ex.tone === 'full' ? 'bg-accent-500' : ex.tone === 'partial' ? 'bg-signal-amber' : ex.tone === 'none' ? 'bg-signal-rose' : 'bg-ink-300')} />
                              {ex.label}
                            </span>
                            {ex.detail && <div className="mt-0.5 whitespace-nowrap text-[11px] text-ink-500">{ex.detail}</div>}
                          </td>
                          <td className="tnum whitespace-nowrap py-2.5 pr-4 text-right text-xs text-ink-700">{s.wordCount != null ? s.wordCount.toLocaleString() : '—'}</td>
                          {!detail && (
                            <>
                          <td className="whitespace-nowrap py-2.5 pr-3 text-xs">
                            {!run ? (
                              <span className="text-ink-400">—</span>
                            ) : inRun ? (
                              <span className="text-ink-700">
                                Yes{cited.get(s.id) ? <span className="text-ink-500"> · {cited.get(s.id)} cited</span> : <span className="text-ink-400"> · not cited</span>}
                              </span>
                            ) : (
                              <span className="text-ink-400">Not included</span>
                            )}
                          </td>
                            </>
                          )}
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
            {project.sources.length > 0 && (
              <p className="border-t border-line-soft px-4 py-2.5 text-xs text-ink-500">Select a row to read its extracted passages and the quotations the analysis cites from it. Publication dates marked “unconfirmed” were read from file metadata.</p>
            )}
          </Block>
        </div>

        <aside className={cn('w-full shrink-0 space-y-6', detail ? 'lg:w-[400px]' : 'lg:w-[340px]')}>
          {detail ? (
            isLive ? (
              <LiveSourceDetail key={detail.id} source={detail} onClose={() => open(null)} />
            ) : (
              <SyntheticSourceDetail key={detail.id} source={detail} onClose={() => open(null)} />
            )
          ) : (
            <RunBlock selection={selection} />
          )}
        </aside>
      </div>
    </div>
  )
}

function QuestionBlock() {
  const { project, isLive, readOnly, addQuestion, editQuestion, backend } = useWorkspace()
  const [editing, setEditing] = useState<string | null>(null)
  const [text, setText] = useState('')
  const writable = isLive && !readOnly && !backend.config?.demoMode
  const save = async () => {
    const q = text.trim()
    if (q.length < 8) return
    try {
      if (editing === 'new') await addQuestion(q)
      else if (editing) await editQuestion(editing, q)
      setEditing(null)
    } catch {
      /* shown as a notice */
    }
  }
  const editor = (
    <div className="space-y-2">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value.slice(0, 1000))}
        rows={3}
        autoFocus
        placeholder="e.g. How are cocoa price volatility and sustainability rules reshaping chocolate makers' strategies?"
        className="w-full rounded-md border border-line-strong bg-white px-3 py-2 text-sm text-ink-900 placeholder:text-ink-400 focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-400/20"
      />
      <div className="flex gap-2">
        <Button size="sm" variant="primary" disabled={text.trim().length < 8} onClick={save}>
          Save question
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setEditing(null)}>
          Cancel
        </Button>
      </div>
    </div>
  )
  return (
    <Block
      title="Research question"
      note={project.objective ? `Objective: ${project.objective}` : undefined}
      actions={
        writable &&
        !editing && (
          <button
            className="text-xs font-medium text-accent-700 hover:underline"
            onClick={() => {
              setText('')
              setEditing('new')
            }}
          >
            Add a question
          </button>
        )
      }
    >
      {project.researchQuestions.length === 0 && editing !== 'new' && <Nothing>No research question yet. The analysis answers the question you write here, from your documents only.</Nothing>}
      <ol className="space-y-3 px-4 py-4 empty:hidden">
        {project.researchQuestions.map((q) => (
          <li key={q.id} className="flex gap-3">
            <span className="mt-0.5 font-mono text-xs text-ink-400">{q.id}</span>
            <div className="min-w-0 flex-1">
              {editing === q.id ? (
                editor
              ) : (
                <>
                  <p className="font-serif text-[16px] leading-snug text-ink-900">{q.question}</p>
                  {writable && (
                    <button
                      className="mt-1 text-xs text-ink-500 hover:text-ink-900 hover:underline"
                      onClick={() => {
                        setText(q.question)
                        setEditing(q.id)
                      }}
                    >
                      Edit
                    </button>
                  )}
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
      {editing === 'new' && <div className="px-4 pb-4 pt-1">{editor}</div>}
    </Block>
  )
}

function Uploader() {
  const { uploadSources, backend } = useWorkspace()
  const limits = backend.config?.limits
  const accept = limits?.accept?.length ? limits.accept : FALLBACK_ACCEPT
  const [busy, setBusy] = useState<string | null>(null)
  const [drag, setDrag] = useState(false)
  const [result, setResult] = useState<{ accepted: Source[]; rejected: { filename: string; error: string }[] } | null>(null)
  const input = useRef<HTMLInputElement>(null)

  const send = async (files: File[]) => {
    if (!files.length) return
    setResult(null)
    try {
      for (let i = 0; i < files.length; i++) {
        setBusy(`Extracting ${files[i].name} (${i + 1} of ${files.length})…`)
        const r = await uploadSources([files[i]])
        setResult((prev) => ({ accepted: [...(prev?.accepted ?? []), ...r.accepted], rejected: [...(prev?.rejected ?? []), ...r.rejected] }))
      }
    } catch {
      /* surfaced as a notice */
    } finally {
      setBusy(null)
      if (input.current) input.current.value = ''
    }
  }

  return (
    <div className="border-b border-line-soft p-4">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          setDrag(true)
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDrag(false)
          if (!busy) send(Array.from(e.dataTransfer.files))
        }}
        className={cn('flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-dashed px-4 py-3 transition-colors', drag ? 'border-accent-500 bg-accent-50/60' : 'border-line-strong bg-canvas/60')}
      >
        <Button variant="primary" disabled={!!busy} onClick={() => input.current?.click()}>
          {busy ? <Loader2 className="animate-spin" /> : <Upload />} Add documents
        </Button>
        <span className="min-w-0 flex-1 text-xs text-ink-500">
          {busy ?? (
            <>
              or drop files here · PDF, DOCX, TXT or Markdown · up to {limits?.maxFileMb ?? 40} MB each · {limits?.maxSources ?? 25} documents
              {limits?.maxProjectWords ? ` and ${limits.maxProjectWords.toLocaleString()} words` : ''} per project
            </>
          )}
        </span>
        <input ref={input} type="file" multiple accept={accept.join(',')} className="hidden" aria-label="Choose documents" onChange={(e) => send(Array.from(e.target.files ?? []))} />
      </div>
      {result && (
        <ul className="mt-2 space-y-1 text-xs">
          {result.accepted
            .filter((s) => s.status !== 'Processed')
            .map((s) => (
              <li key={s.id} className="flex items-start gap-1.5 text-[#8A5D0A]">
                <AlertTriangle className="mt-px size-3.5 shrink-0" />
                <span>
                  <span className="font-mono">{s.id}</span> {s.filename}: {s.status === 'Partial' ? 'partly extracted' : s.status.toLowerCase()}
                  {s.warnings?.length ? ` · ${s.warnings[s.warnings.length - 1]}` : ''}
                </span>
              </li>
            ))}
          {result.rejected.map((r) => (
            <li key={r.filename} className="flex items-start gap-1.5 text-signal-rose">
              <XCircle className="mt-px size-3.5 shrink-0" />
              <span>
                {r.filename}: {r.error}
              </span>
            </li>
          ))}
          {result.accepted.length > 0 && (
            <li className="text-ink-500">
              {result.accepted.length} document{result.accepted.length === 1 ? '' : 's'} added and selected for the next analysis.
            </li>
          )}
        </ul>
      )}
    </div>
  )
}

function RunBlock({ selection }: { selection: ReturnType<typeof useSourceSelection> }) {
  const { project, isLive, readOnly, openDossier, backend } = useWorkspace()
  const run = project.analysis?.run
  return (
    <>
      {run && (
        <div className="rounded-lg border border-line bg-white px-4 py-3 text-sm shadow-panel">
          <div className="text-xs font-medium text-ink-500">Latest saved analysis</div>
          <div className="mt-0.5 text-ink-900">
            {run.label} · {new Date(run.completedAt ?? run.startedAt).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })} · {run.sourceIds.length} documents
          </div>
          <Link to="/analysis" className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:underline">
            Open Cross-Source Analysis <ArrowRight className="size-3" />
          </Link>
        </div>
      )}
      {!isLive ? (
        <div className="rounded-lg border border-line bg-white px-4 py-3 text-sm shadow-panel text-ink-600">
          This demonstration project uses fictional documents and a saved analysis; nothing can be added or re-run here. Start a new research project to analyse your own documents.
        </div>
      ) : readOnly ? (
        <div className="rounded-md border border-paper-line bg-paper px-4 py-3 text-sm text-ink-700">
          You are viewing an earlier saved analysis, which is read-only.{' '}
          <button className="font-medium text-ink-900 underline" onClick={() => openDossier(project.id, null)}>
            Open the latest analysis
          </button>{' '}
          to add documents or run a new one.
        </div>
      ) : backend.config?.demoMode ? null : (
        <div className="rounded-lg border border-line bg-white p-4 shadow-panel">
          <h2 className="text-sm font-semibold text-ink-900">Run cross-source analysis</h2>
          <p className="mb-4 mt-1 text-xs leading-relaxed text-ink-500">
            Claude compares the selected documents against the research question. You see the maximum cost, and how much of the text will be read, before anything is sent.
          </p>
          <AnalysisPanel selection={selection} />
        </div>
      )}
    </>
  )
}
