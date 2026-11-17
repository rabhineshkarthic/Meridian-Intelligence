import {
  ArrowRight,
  CircleAlert,
  CircleCheck,
  CloudUpload,
  FileText,
  Loader2,
  Sparkles,
  X,
} from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { useLibrary } from '@/state/library'
import { AnalysisPanel } from '@/components/shared/live'
import { useAuth } from '@/components/layout/AuthGate'
import { DossierCard, useOpenDossier } from './Library'
import { FOCUS_AREAS, orderFocus } from '@/lib/focus'
import { choiceReady, ProjectPicker, type ProjectChoice } from '@/components/shared/ProjectPicker'

const FOCUS = FOCUS_AREAS
const FALLBACK_ACCEPT = ['.pdf', '.docx', '.txt', '.md', '.markdown']

/** The research question as the analyst wrote it. The focus areas are no longer added to it: they are sent with the
 *  analysis and decide which tasks run. */
export function missionQuestion(question: string, _focus?: string[]) {
  return question.trim()
}

const kb = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`)

/** Default page after sign-in: add evidence, define the research mission, then confirm the cost and run the analysis. */
export default function Launchpad() {
  const { backend, project, projects, createProject, openForAnalysis, uploadSources } = useWorkspace()
  const cfg = backend.config
  const [files, setFiles] = useState<File[]>([])
  const [refused, setRefused] = useState<{ name: string; reason: string }[]>([])
  // Every analysis belongs to one explicitly chosen project: an existing one (by its ID) or a new one.
  const [choice, setChoice] = useState<ProjectChoice | null>(null)
  const [objective, setObjective] = useState('')
  const [question, setQuestion] = useState('')
  const [focus, setFocus] = useState<string[]>(FOCUS.map((f) => f.id))
  const [stage, setStage] = useState<'compose' | 'preparing' | 'ready'>('compose')
  const [rejected, setRejected] = useState<{ filename: string; error: string }[]>([])
  // Files already in the chosen project (identical content): reused, not uploaded again.
  const [reused, setReused] = useState<{ filename: string; id: string }[]>([])
  const [target, setTarget] = useState<{ questionId?: string; sourceIds?: string[] }>({})
  const created = useRef<string | null>(null)

  const accept = cfg?.limits.accept?.length ? cfg.limits.accept : FALLBACK_ACCEPT
  const maxFiles = cfg?.limits.maxSources ?? 20
  const maxMb = cfg?.limits.maxFileMb ?? 15

  const addFiles = (list: FileList | File[]) => {
    const next = [...files]
    const bad: { name: string; reason: string }[] = []
    for (const f of Array.from(list)) {
      const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase()
      if (!accept.includes(ext)) bad.push({ name: f.name, reason: 'Not a PDF, DOCX, TXT or Markdown file.' })
      else if (f.size > maxMb * 1024 * 1024) bad.push({ name: f.name, reason: `Larger than ${maxMb} MB.` })
      else if (next.some((x) => x.name === f.name && x.size === f.size)) continue
      else if (next.length >= maxFiles) bad.push({ name: f.name, reason: `At most ${maxFiles} documents per project.` })
      else next.push(f)
    }
    setFiles(next)
    setRefused(bad)
  }

  const fullQuestion = missionQuestion(question, focus)
  const offline = backend.online === false
  const demo = !!cfg?.demoMode
  const existing = choice?.kind === 'existing' ? projects.find((p) => p.id === choice.id) ?? null : null
  const hasEvidence = files.length > 0 || (existing?.sourceCount ?? 0) > 0
  const canPrepare =
    stage === 'compose' && hasEvidence && choiceReady(choice, projects) && question.trim().length >= 8 && fullQuestion.length <= 1000 && focus.length > 0 && !offline && !demo

  const prepare = async () => {
    if (!choice) return
    setStage('preparing')
    try {
      let questionId: string | undefined
      if (choice.kind === 'existing') {
        // The analysis is saved under the chosen project's ID; an identical research question already there is reused.
        questionId = await openForAnalysis(choice.id, fullQuestion)
        created.current = choice.id
      } else {
        // Created once: if the upload fails, trying again adds the documents to the same project.
        created.current ??= await createProject({
          name: choice.name.trim().slice(0, 120),
          objective: objective.trim(),
          question: fullQuestion,
          allowDuplicateName: choice.confirmedDuplicate,
        })
      }
      const res = files.length ? await uploadSources(files, created.current) : { accepted: [], rejected: [] }
      const same = res.rejected.map((r) => ({ filename: r.filename, id: /Identical file already uploaded as (D\d+)/.exec(r.error)?.[1] ?? '' })).filter((r) => r.id)
      setReused(same)
      setRejected(res.rejected.filter((r) => !same.some((x) => x.filename === r.filename)))
      // This analysis reads the documents added here (new or already in the project); with none added, every document.
      setTarget({ questionId, sourceIds: files.length ? [...res.accepted.map((a) => a.id), ...same.map((r) => r.id)] : undefined })
      setStage('ready')
    } catch {
      setStage('compose') // the reason is shown as a notice
    }
  }

  const ready = stage === 'ready' && created.current === project.id
  return (
    <div className="min-h-full bg-paper">
      <Hero />
      <div className="mx-auto max-w-[1180px] px-5 pb-12 md:px-8">
        {(offline || demo) && (
          <div className="mb-5 flex items-start gap-2 rounded-lg border border-[#F0DDB4] bg-[#FBF3E3] px-4 py-3 text-sm text-[#8A5D0A]">
            <CircleAlert className="mt-0.5 size-4 shrink-0" />
            <span>
              {demo
                ? 'This shared demo is read-only: new analyses are turned off. Explore the saved dossiers in the Intelligence Library.'
                : 'The Meridian Intelligence backend is not reachable, so a new analysis cannot be started right now.'}{' '}
              <Link to="/library" className="font-medium underline">
                Open the Intelligence Library
              </Link>
            </span>
          </div>
        )}

        <div className="grid gap-5 lg:grid-cols-[1.05fr_1fr]">
          <StudioCard n="01" title="Evidence" subtitle="The documents Meridian Intelligence reads and cites. Nothing is sent to the AI until you confirm the cost.">
            {existing && existing.sourceCount > 0 && (
              <p className="mb-3 rounded-lg border border-paper-line bg-paper/70 px-3 py-2 text-xs text-paper-ink" data-existing-documents>
                <span className="font-medium text-navy-900">{existing.code}</span> already holds {existing.sourceCount} documents. Add more here (optional): files already in the project are
                reused, not uploaded twice. With none added, the analysis can read the project's documents.
              </p>
            )}
            <DropZone disabled={stage !== 'compose' || offline || demo} onFiles={addFiles} accept={accept.join(',')} maxMb={maxMb} />
            {refused.length > 0 && (
              <ul className="mt-3 space-y-1">
                {refused.map((r) => (
                  <li key={r.name} className="flex items-start gap-1.5 text-xs text-signal-rose">
                    <CircleAlert className="mt-px size-3.5 shrink-0" /> <span className="font-medium">{r.name}</span>: {r.reason}
                  </li>
                ))}
              </ul>
            )}
            <EvidenceList files={files} stage={stage} rejected={rejected} reused={reused} onRemove={(f) => setFiles((l) => l.filter((x) => x !== f))} />
          </StudioCard>

          <StudioCard n="02" title="Research Mission" subtitle="What the client needs to decide, and the question the analysis must answer.">
            <div className="space-y-4">
              <div data-project-field>
                <div className="eyebrow text-paper-ink">Project</div>
                <p className="mt-1 text-[11px] leading-snug text-paper-ink">
                  Select an existing project to add this analysis to it, or type a name to create a new one. Analyses of one project can later be combined into a Grand Synthesis.
                </p>
                <div className="mt-2">
                  <ProjectPicker value={choice} onChange={setChoice} disabled={stage !== 'compose'} />
                </div>
              </div>
              <Field label="Research question" hint="The analysis answers this question from your documents only.">
                <textarea
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  rows={3}
                  disabled={stage !== 'compose'}
                  placeholder="e.g. How is competition in Nordic heat pumps changing, and what should our client do about it?"
                  className={fieldCls}
                />
              </Field>
              <div>
                <div className="flex items-baseline justify-between gap-2">
                  <div className="eyebrow text-paper-ink">Focus areas</div>
                  <button type="button" disabled={stage !== 'compose'} className="text-[11px] font-medium text-accent-700 hover:underline disabled:opacity-50" onClick={() => setFocus(focus.length === FOCUS.length ? [] : FOCUS.map((f) => f.id))}>
                    {focus.length === FOCUS.length ? 'Clear' : 'Select all seven'}
                  </button>
                </div>
                <p className="mt-1 text-[11px] leading-snug text-paper-ink">Choose one, several or all seven. Only the selected areas are analysed, reported and charged.</p>
                <div className="mt-2 grid grid-cols-2 gap-2" data-focus-cards>
                  {FOCUS.map((f) => {
                    const on = focus.includes(f.id)
                    return (
                      <button
                        key={f.id}
                        type="button"
                        aria-pressed={on}
                        data-focus={f.id}
                        disabled={stage !== 'compose'}
                        onClick={() => setFocus((l) => (on ? l.filter((x) => x !== f.id) : [...l, f.id]))}
                        className={cn(
                          'flex items-start gap-2.5 rounded-lg border px-3 py-2.5 text-left transition-colors disabled:opacity-60',
                          on ? 'border-accent-400 bg-accent-50/70' : 'border-paper-line bg-white hover:border-[#D5CCBC]',
                        )}
                      >
                        <span className={cn('mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-md', on ? 'bg-accent-500 text-white' : 'bg-paper-deep text-paper-ink')}>
                          <f.icon className="size-3.5" />
                        </span>
                        <span className="min-w-0">
                          <span className="block text-[13px] font-semibold text-navy-900">{f.label}</span>
                          <span className="block text-[11px] leading-snug text-paper-ink">{f.hint}</span>
                        </span>
                      </button>
                    )
                  })}
                </div>
              </div>
              {choice?.kind === 'new' && (
                <Field label="Objective of the new project (optional)">
                  <input value={objective} onChange={(e) => setObjective(e.target.value)} disabled={stage !== 'compose'} placeholder="The decision this supports" className={cn(fieldCls, 'h-10 py-0')} />
                </Field>
              )}
            </div>
          </StudioCard>
        </div>

        {stage !== 'ready' && (
          <div className="mt-5 flex flex-col gap-3 rounded-xl border border-navy-800 bg-navy-900 px-5 py-4 text-white shadow-pop sm:flex-row sm:items-center">
            <div className="min-w-0 flex-1 text-sm">
              <div className="font-medium">
                {choice ? (existing ? `${existing.name} (${existing.code})` : choice.kind === 'new' ? `New project “${choice.name}”` : 'Project') : 'No project selected'} · {files.length}{' '}
                {files.length === 1 ? 'document' : 'documents'} · {focus.length} focus {focus.length === 1 ? 'area' : 'areas'}
              </div>
              <div className="mt-0.5 text-xs text-navy-300">
                {!choice
                  ? 'Select an existing project or type a name to create one.'
                  : !choiceReady(choice, projects)
                    ? 'A project with this name already exists: select it, or confirm that you want a separate project.'
                  : !hasEvidence
                  ? 'Add at least one document to begin.'
                  : focus.length === 0
                    ? 'Select at least one focus area.'
                  : question.trim().length < 8
                    ? 'Write the research question the analysis should answer.'
                    : 'Next: Meridian Intelligence uploads and reads your documents, then shows the exact cost before any AI request.'}
              </div>
            </div>
            <button
              onClick={prepare}
              disabled={!canPrepare}
              className="inline-flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg bg-accent-500 px-5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-accent-600 disabled:cursor-not-allowed disabled:bg-navy-700 disabled:text-navy-400"
            >
              {stage === 'preparing' ? <Loader2 className="size-4 animate-spin" /> : <Sparkles className="size-4" />}
              {stage === 'preparing' ? 'Reading your documents…' : 'Prepare Intelligence Analysis'}
            </button>
          </div>
        )}

        {ready && (
          <div className="mt-5 animate-rise-in">
            <StudioCard n="03" title="Confirm and run" subtitle="Your project and documents are saved. Review the exact cost, then run the analysis. The dossier opens when it is ready.">
              <div className="grid gap-6 lg:grid-cols-[1fr_1.1fr]">
                <div>
                  <div className="eyebrow text-paper-ink">Project</div>
                  <p className="mt-1 text-sm font-semibold text-navy-900" data-launch-project={project.id}>
                    {project.name} <span className="font-mono text-xs font-normal text-paper-ink">· {project.code}</span>
                  </p>
                  <div className="eyebrow mt-4 text-paper-ink">Mission</div>
                  <p className="mt-1.5 font-serif text-[15px] leading-snug text-navy-900">{fullQuestion}</p>
                  <div className="eyebrow mt-4 text-paper-ink">Focus areas</div>
                  <p className="mt-1 text-sm text-navy-900">{FOCUS.filter((f) => focus.includes(f.id)).map((f) => f.label).join(' · ')}</p>
                  <div className="eyebrow mt-5 text-paper-ink">Extracted documents</div>
                  <ul className="mt-2 space-y-1.5">
                    {project.sources.map((s) => (
                      <li key={s.id} className="flex items-start gap-2 text-sm">
                        <SourceState status={s.status} />
                        <span className="min-w-0">
                          <span className="block truncate text-ink-900">{s.filename ?? s.title}</span>
                          <span className="block text-xs text-paper-ink">
                            {s.status === 'Unreadable'
                              ? 'No readable text found'
                              : `${s.status} · ${s.passageCount ?? 0} passages${s.wordCount != null ? ` · ${s.wordCount.toLocaleString()} words` : ''}`}
                            {s.warnings?.length ? ` · ${s.warnings[0]}` : ''}
                          </span>
                        </span>
                      </li>
                    ))}
                    {reused.map((r) => (
                      <li key={r.filename} className="flex items-start gap-2 text-sm text-paper-ink">
                        <CircleCheck className="mt-0.5 size-4 shrink-0 text-accent-600" /> {r.filename}: already in this project as {r.id} (reused)
                      </li>
                    ))}
                    {rejected.map((r) => (
                      <li key={r.filename} className="flex items-start gap-2 text-sm text-signal-rose">
                        <CircleAlert className="mt-0.5 size-4 shrink-0" /> {r.filename}: {r.error}
                      </li>
                    ))}
                  </ul>
                  <Link to="/sources" className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:underline">
                    Open Source Integration <ArrowRight className="size-3" />
                  </Link>
                </div>
                <div className="rounded-lg border border-line bg-white p-4">
                  <AnalysisPanel initialFocus={orderFocus(focus)} initialQuestionId={target.questionId} initialSources={target.sourceIds} />
                </div>
              </div>
            </StudioCard>
          </div>
        )}

        <RecentDossiers />
      </div>
    </div>
  )
}

const fieldCls =
  'mt-1.5 w-full rounded-lg border border-paper-line bg-white px-3 py-2 text-[16px] text-ink-900 placeholder:text-ink-400 transition-colors focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-400/20 disabled:bg-paper sm:text-sm'

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="eyebrow text-paper-ink">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-ink-400">{hint}</span>}
    </label>
  )
}

function Hero() {
  const { auth } = useAuth()
  const friend = auth.mode === 'friends' ? auth.user : null
  const steps = ['Add evidence', 'Define the mission', 'Confirm cost', 'Open the dossier']
  return (
    <div className="studio-grain relative overflow-hidden border-b border-paper-line">
      <div className="pointer-events-none absolute -right-24 -top-24 size-[340px] rounded-full bg-accent-400/10 blur-3xl" />
      <div className="relative mx-auto max-w-[1180px] px-5 pb-8 pt-10 md:px-8 md:pt-12">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-2xs font-semibold uppercase tracking-[0.14em] text-accent-700">Meridian Intelligence Studio · Research Launchpad</div>
          {friend && <div className="truncate text-xs text-paper-ink">Signed in as <span className="font-medium text-navy-900">{friend.email}</span></div>}
        </div>
        <h1 className="mt-3 font-serif text-[34px] font-semibold leading-[1.05] tracking-[-0.015em] text-navy-900 md:text-[46px]">Turn evidence into advantage.</h1>
        <p className="mt-3 max-w-[600px] text-[15px] leading-relaxed text-paper-ink">
          Bring your market documents and a sharp question. Meridian Intelligence reads every page, cites its evidence and assembles a consulting-grade intelligence dossier you can verify.
        </p>
        <ol className="mt-6 flex flex-wrap gap-x-6 gap-y-2">
          {steps.map((s, i) => (
            <li key={s} className="flex items-center gap-2 text-xs font-medium text-navy-700">
              <span className="tnum inline-flex size-5 items-center justify-center rounded-full border border-navy-300 font-mono text-[10px] text-navy-500">{i + 1}</span>
              {s}
            </li>
          ))}
        </ol>
      </div>
    </div>
  )
}

function StudioCard({ n, title, subtitle, children }: { n: string; title: string; subtitle: string; children: ReactNode }) {
  return (
    <section className="rounded-2xl border border-paper-line bg-white/90 p-5 shadow-panel md:p-6">
      <div className="studio-rule pt-3">
        <div className="flex items-baseline gap-2.5">
          <span className="font-mono text-xs font-medium text-accent-600">{n}</span>
          <h2 className="font-serif text-[21px] font-semibold tracking-[-0.01em] text-navy-900">{title}</h2>
        </div>
        <p className="mt-1 text-[13px] leading-relaxed text-paper-ink">{subtitle}</p>
      </div>
      <div className="mt-5">{children}</div>
    </section>
  )
}

function DropZone({ disabled, onFiles, accept, maxMb }: { disabled: boolean; onFiles: (f: FileList) => void; accept: string; maxMb: number }) {
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault()
        if (!disabled) setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        if (!disabled && e.dataTransfer.files.length) onFiles(e.dataTransfer.files)
      }}
      className={cn(
        'relative flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-9 text-center transition-colors',
        disabled ? 'border-paper-line bg-paper/60 opacity-70' : over ? 'border-accent-400 bg-accent-50' : 'border-[#D9D0C1] bg-paper/70 hover:border-accent-400/70',
      )}
    >
      <span className={cn('inline-flex size-12 items-center justify-center rounded-full transition-colors', over ? 'bg-accent-500 text-white' : 'bg-white text-accent-600 shadow-panel')}>
        <CloudUpload className="size-5" />
      </span>
      <div className="mt-3 text-sm font-semibold text-navy-900">Drop your documents here</div>
      <div className="mt-0.5 text-xs text-paper-ink">PDF, DOCX, TXT or Markdown · up to {maxMb} MB each</div>
      <button
        type="button"
        disabled={disabled}
        onClick={() => input.current?.click()}
        className="mt-4 inline-flex h-10 items-center rounded-lg border border-navy-900 bg-white px-4 text-sm font-medium text-navy-900 transition-colors hover:bg-navy-900 hover:text-white disabled:pointer-events-none sm:h-9"
      >
        Browse files
      </button>
      <input
        ref={input}
        type="file"
        multiple
        accept={accept}
        className="hidden"
        aria-label="Choose documents"
        onChange={(e) => {
          if (e.target.files?.length) onFiles(e.target.files)
          e.target.value = ''
        }}
      />
    </div>
  )
}

function EvidenceList({ files, stage, rejected, reused, onRemove }: { files: File[]; stage: string; rejected: { filename: string }[]; reused: { filename: string; id: string }[]; onRemove: (f: File) => void }) {
  if (!files.length) return null
  const total = files.reduce((a, f) => a + f.size, 0)
  return (
    <div className="mt-4">
      <div className="flex items-baseline justify-between">
        <span className="eyebrow text-paper-ink">Selected evidence</span>
        <span className="tnum text-xs text-paper-ink">
          {files.length} {files.length === 1 ? 'document' : 'documents'} · {kb(total)}
        </span>
      </div>
      <ul className="mt-2 divide-y divide-paper-line rounded-lg border border-paper-line bg-white">
        {files.map((f) => {
          const failed = rejected.some((r) => r.filename === f.name)
          const same = reused.find((r) => r.filename === f.name)
          return (
            <li key={`${f.name}:${f.size}`} className="flex items-center gap-3 px-3 py-2.5">
              <FileText className="size-4 shrink-0 text-navy-500" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm text-ink-900">{f.name}</div>
                <div className="text-[11px] text-paper-ink">
                  {f.name.slice(f.name.lastIndexOf('.') + 1).toUpperCase()} · {kb(f.size)} ·{' '}
                  {stage === 'compose' ? 'Ready to upload' : stage === 'preparing' ? 'Uploading and extracting…' : failed ? 'Not added' : same ? `Already in the project as ${same.id}` : 'Uploaded'}
                </div>
              </div>
              {stage === 'compose' ? (
                <button onClick={() => onRemove(f)} className="rounded p-1.5 text-ink-400 hover:bg-paper hover:text-ink-700" aria-label={`Remove ${f.name}`}>
                  <X className="size-4" />
                </button>
              ) : stage === 'preparing' ? (
                <Loader2 className="size-4 animate-spin text-accent-600" />
              ) : failed ? (
                <CircleAlert className="size-4 text-signal-rose" />
              ) : (
                <CircleCheck className="size-4 text-accent-600" />
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

function SourceState({ status }: { status: string }) {
  if (status === 'Processed') return <CircleCheck className="mt-0.5 size-4 shrink-0 text-accent-600" />
  if (status === 'Unreadable') return <CircleAlert className="mt-0.5 size-4 shrink-0 text-signal-rose" />
  if (status === 'Partial') return <CircleAlert className="mt-0.5 size-4 shrink-0 text-signal-amber" />
  return <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-accent-600" />
}

function RecentDossiers() {
  const { dossiers } = useLibrary()
  const open = useOpenDossier()
  const navigate = useNavigate()
  const recent = dossiers.filter((d) => d.status === 'completed').slice(0, 3)
  if (!recent.length) return null
  return (
    <div className="mt-10">
      <div className="flex items-baseline justify-between">
        <h2 className="font-serif text-lg font-semibold text-navy-900">Continue from your library</h2>
        <button onClick={() => navigate('/library')} className="inline-flex items-center gap-1 text-xs font-medium text-accent-700 hover:underline">
          All saved analyses <ArrowRight className="size-3" />
        </button>
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        {recent.map((d) => (
          <DossierCard key={d.key} d={d} open={() => open(d)} current={false} compact />
        ))}
      </div>
    </div>
  )
}
