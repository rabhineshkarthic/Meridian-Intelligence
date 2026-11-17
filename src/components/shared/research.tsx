// Building blocks shared by the three research stages: Sources → Cross-Source Analysis → Intelligence Brief.
import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import type { Finding, Project, Stance } from '@/data/types'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'

export const STAGES = [
  { n: 1, to: '/sources', label: 'Source Integration' },
  { n: 2, to: '/analysis', label: 'Cross-Source Analysis' },
  { n: 3, to: '/brief', label: 'Intelligence Brief' },
] as const

/** Page header for a research stage, in the Intelligence Workspace style: eyebrow, the three-stage path and the title. */
export function StageHeader({ stage, title, description, actions, children }: { stage: 1 | 2 | 3; title: string; description?: ReactNode; actions?: ReactNode; children?: ReactNode }) {
  const { project } = useWorkspace()
  return (
    <div className="no-print border-b border-line bg-white">
      <div className="mx-auto max-w-[1440px] px-6 pt-5">
        <div className="flex flex-wrap items-start gap-x-6 gap-y-3 pb-4">
          <div className="min-w-0 flex-1">
            <div className="eyebrow mb-1.5 flex flex-wrap items-center gap-2">
              <span className="text-accent-700">Stage {stage} of 3</span>
              <span className="text-ink-300">·</span>
              <span className="truncate normal-case tracking-normal text-ink-500">{project.name}</span>
            </div>
            <h1 className="text-[19px] font-semibold tracking-[-0.01em] text-ink-900">{title}</h1>
            {description && <p className="mt-1 max-w-3xl text-sm text-ink-500">{description}</p>}
          </div>
          {actions && <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2 pt-1">{actions}</div>}
        </div>
        <ol className="-mb-px flex items-center gap-1 overflow-x-auto pb-3 text-xs" aria-label="Research stages">
          {STAGES.map((s, i) => (
            <li key={s.to} className="flex shrink-0 items-center gap-1">
              {i > 0 && <span className="mx-1.5 h-px w-6 bg-line-strong" aria-hidden />}
              <NavLink
                to={s.to}
                className={cn('inline-flex items-center gap-2 rounded-full border px-2.5 py-1 transition-colors', s.n === stage ? 'border-navy-900 bg-navy-900 font-medium text-white' : 'border-line text-ink-600 hover:border-line-strong hover:text-ink-900')}
              >
                <span className={cn('tnum font-mono text-[10px]', s.n === stage ? 'text-accent-400' : 'text-ink-400')}>{String(s.n).padStart(2, '0')}</span>
                {s.label}
              </NavLink>
            </li>
          ))}
        </ol>
        {children}
      </div>
    </div>
  )
}

/** A titled panel on a stage page. */
export function Block({ id, title, count, note, actions, children, className }: { id?: string; title: string; count?: number; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={cn('scroll-mt-6 overflow-hidden rounded-lg border border-line bg-white shadow-panel', className)}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-line-soft px-4 py-3">
        <h2 className="text-sm font-semibold text-ink-900">
          {title}
          {count !== undefined && <span className="tnum ml-1.5 rounded bg-ink-900/[0.05] px-1.5 py-px text-[11px] font-semibold text-ink-600">{count}</span>}
        </h2>
        {note && <p className="min-w-0 flex-1 text-xs text-ink-500">{note}</p>}
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </div>
      <div>{children}</div>
    </section>
  )
}

/** Plain statement shown when a section has nothing to report; says why rather than leaving a gap. */
export function Nothing({ children }: { children: ReactNode }) {
  return <p className="px-4 py-4 text-sm text-ink-500">{children}</p>
}

const stanceDot: Record<Stance, string> = {
  supports: 'bg-accent-500',
  context: 'border border-ink-400 bg-white',
  contradicts: 'bg-signal-rose',
}
export const stanceWord: Record<Stance, string> = { supports: 'supports', context: 'context', contradicts: 'contradicts' }

/** A clickable reference to one cited passage: document ID and location, coloured by stance. */
export function PassageRef({ excerptId, stance, onOpen }: { excerptId: string; stance?: Stance; onOpen?: () => void }) {
  const { project } = useWorkspace()
  const { excerptById } = indexProject(project)
  const ex = excerptById.get(excerptId)
  if (!ex) return null
  const where = ex.location && ex.location !== '—' ? ex.location : ex.passageId ?? ''
  return (
    <button
      type="button"
      onClick={onOpen}
      title={`${stance ? `${stanceWord[stance]} · ` : ''}${ex.text.slice(0, 220)}${ex.text.length > 220 ? '…' : ''}`}
      className="inline-flex max-w-full items-center gap-1.5 rounded border border-line bg-white px-1.5 py-0.5 text-[11px] text-ink-700 transition-colors hover:border-ink-400 hover:text-ink-900"
    >
      {stance && <span className={cn('size-[7px] shrink-0 rounded-full', stanceDot[stance])} aria-label={stanceWord[stance]} />}
      <span className="font-mono font-semibold">{ex.sourceId}</span>
      {where && <span className="truncate text-ink-500">{where}</span>}
    </button>
  )
}

/** Independent documents behind a finding, by stance. */
export function sourcesByStance(f: Finding) {
  const by = (s: Stance) => Array.from(new Set(f.evidence.filter((e) => e.stance === s).map((e) => e.excerptId.split('-')[0])))
  return { supports: by('supports'), context: by('context'), contradicts: by('contradicts') }
}

export type Agreement = 'corroborated' | 'single' | 'contested' | 'unsupported'

/** How the cited documents line up behind a finding. Counts only quotations verified in the source text. */
export function agreementOf(f: Finding): Agreement {
  const s = sourcesByStance(f)
  if (s.contradicts.length) return 'contested'
  if (f.evidenceStatus === 'insufficient' || s.supports.length === 0) return 'unsupported'
  return s.supports.length >= 2 ? 'corroborated' : 'single'
}

export const agreementLabel: Record<Agreement, string> = {
  corroborated: 'Corroborated by independent sources',
  single: 'Single source',
  contested: 'Sources disagree',
  unsupported: 'No verified support',
}

const ids = (list: string[]) => list.join(', ')

/** What the saved analysis actually read, in plain words. Never implies more was read than was sent. */
export function coverageFacts(project: Project) {
  const run = project.analysis?.run
  if (!run) return null
  const analysed = run.sourceIds
  const notIncluded = project.sources.filter((s) => !analysed.includes(s.id)).map((s) => s.id)
  const c = run.coverage
  let reading: string
  const dc = project.documentCoverage
  if (run.isMock) reading = 'Mock run: no AI model read the documents. Output is for software testing only.'
  else if (run.analysisMode === 'workflow' && dc)
    reading = `Modular workflow: each task read only the passages selected for its topic. ${dc.passagesSent.toLocaleString()} of ${dc.passagesIndexed.toLocaleString()} extracted passages, from ${dc.sentToAi} of ${dc.selected} selected documents, reached the AI; ${dc.cited} documents are cited in the verified results. The remaining text was not read.`
  else if (c?.mode === 'focused')
    reading = `Focused reading: the AI read ${c.passagesSelected.toLocaleString()} of ${c.passagesTotal.toLocaleString()} extracted passages (${c.percentWords}% of ${c.wordsTotal.toLocaleString()} words) from ${c.documentsRepresented} of ${c.documents} selected documents. Passages were chosen by keyword relevance to the question; the remaining text was not read.`
  else
    reading = `Complete reading: the full extracted text of the ${analysed.length} selected document${analysed.length === 1 ? '' : 's'} was sent to the AI.`
  return {
    run,
    analysed,
    notIncluded,
    reading,
    focused: c?.mode === 'focused',
    scope: `${analysed.length} of ${project.sources.length} project document${project.sources.length === 1 ? '' : 's'} analysed (${ids(analysed)})${notIncluded.length ? `; not included: ${ids(notIncluded)}` : ''}.`,
  }
}

/** One-paragraph statement of analysis scope, coverage and citation checks. */
export function CoverageStatement({ className }: { className?: string }) {
  const { project } = useWorkspace()
  const facts = coverageFacts(project)
  const cit = project.analysis?.validation?.citations
  if (!facts) return null
  return (
    <div data-coverage-statement className={cn('rounded-lg border border-line border-l-[3px] border-l-accent-500 bg-white px-4 py-3 text-[13px] leading-relaxed text-ink-700 shadow-panel', className)}>
      <span className="font-semibold text-ink-900">Coverage. </span>
      {facts.scope} {facts.reading}
      {cit && (
        <>
          {' '}
          {cit.valid} quotation{cit.valid === 1 ? '' : 's'} matched in the source text{cit.rejected ? `; ${cit.rejected} could not be found and were discarded` : ''}. A match shows the words appear in the source, not that the
          interpretation is correct.
        </>
      )}
    </div>
  )
}
