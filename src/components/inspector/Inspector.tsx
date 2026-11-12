import {
  ArrowLeft,
  ArrowRight,
  BookOpenCheck,
  Building2,
  ChevronDown,
  Compass,
  FileText,
  GitCompareArrows,
  Lightbulb,
  Network,
  Tag,
  TrendingUp,
  TriangleAlert,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { Excerpt, Stance } from '@/data/types'
import { competitorFor, findingCompetitors, findingSourceIds, findingsForCompetitor, positionOf, positionStyle, sourcesMentioning } from '@/lib/intel'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge } from '@/components/ui/primitives'
import { ExcerptText } from '@/components/shared/ExcerptText'
import { CategoryTag, ConfidenceMeter, EvidenceStatusBadge, LevelText, ReliabilityDots, SourceIcon, VerificationPill } from '@/components/shared/intel'

export type Selection =
  | { kind: 'finding'; id: string }
  | { kind: 'source'; id: string }
  | { kind: 'theme'; id: string }
  | { kind: 'competitor'; id: string }
  | { kind: 'implication'; id: string }
  | { kind: 'trend'; id: string }
  | { kind: 'contradiction'; id: string }
  | { kind: 'connection'; id: string }
  | { kind: 'evidence'; findingId: string; excerptId: string }
  | { kind: 'relation'; findingId: string; target: 'theme' | 'competitor' | 'implication'; id: string }
  | { kind: 'cell'; competitorId: string; theme: string }

const kindMeta: Record<Selection['kind'], { label: string; icon: LucideIcon }> = {
  finding: { label: 'Finding', icon: Lightbulb },
  source: { label: 'Source document', icon: FileText },
  theme: { label: 'Market theme', icon: Tag },
  competitor: { label: 'Competitor', icon: Building2 },
  implication: { label: 'Strategic implication', icon: Compass },
  trend: { label: 'Emerging trend', icon: TrendingUp },
  contradiction: { label: 'Potential conflict', icon: GitCompareArrows },
  connection: { label: 'Cross-source connection', icon: Network },
  evidence: { label: 'Evidence link', icon: FileText },
  relation: { label: 'Analytical relationship', icon: Network },
  cell: { label: 'Competitive assessment', icon: Building2 },
}

export const stanceMeta: Record<Stance, { label: string; text: string; bar: string; chip: string }> = {
  supports: { label: 'Supports', text: 'text-accent-700', bar: 'bg-accent-500', chip: 'border-accent-200 bg-accent-50 text-accent-700' },
  context: { label: 'Context', text: 'text-ink-600', bar: 'bg-ink-300', chip: 'border-line-strong bg-white text-ink-600' },
  contradicts: { label: 'Contradicts', text: 'text-[#9C3A5E]', bar: 'bg-signal-rose', chip: 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]' },
}

/* ------------------------------------------------------------ Drawer shell */

export function Inspector({ selection, onSelect, onClose }: { selection: Selection | null; onSelect: (s: Selection) => void; onClose: () => void }) {
  const [history, setHistory] = useState<Selection[]>([])
  const [current, setCurrent] = useState<Selection | null>(selection)

  useEffect(() => {
    // External selection changes reset the drill-down trail; internal navigation does not.
    setCurrent((cur) => {
      if (JSON.stringify(cur) === JSON.stringify(selection)) return cur
      setHistory([])
      return selection
    })
  }, [selection])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  if (!current) return null
  const meta = kindMeta[current.kind]
  const go = (s: Selection) => {
    setHistory((h) => [...h, current])
    setCurrent(s)
    onSelect(s)
  }
  const back = () => {
    const prev = history[history.length - 1]
    if (!prev) return
    setHistory((h) => h.slice(0, -1))
    setCurrent(prev)
    onSelect(prev)
  }

  return (
    <aside
      key={JSON.stringify(current)}
      className="no-print fixed bottom-0 right-0 top-[52px] z-40 flex w-[440px] max-w-[100vw] animate-drawer-in flex-col border-l border-line bg-white shadow-[-16px_0_40px_-16px_rgba(11,21,40,0.18)]"
      role="dialog"
      aria-label={meta.label}
    >
      <div className="flex h-11 shrink-0 items-center gap-2 border-b border-line-soft px-4">
        {history.length > 0 && (
          <button onClick={back} className="-ml-1 rounded p-1 text-ink-500 hover:bg-canvas hover:text-ink-900" aria-label="Back">
            <ArrowLeft className="size-4" />
          </button>
        )}
        <meta.icon className="size-3.5 text-ink-400" />
        <span className="eyebrow">{meta.label}</span>
        <button onClick={onClose} className="ml-auto rounded p-1 text-ink-400 hover:bg-canvas hover:text-ink-800" aria-label="Close panel">
          <X className="size-4" />
        </button>
      </div>
      <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
        <InspectorBody s={current} go={go} />
      </div>
    </aside>
  )
}

/* ------------------------------------------------------------ Building blocks */

function Section({ title, children, aside }: { title: string; children: ReactNode; aside?: ReactNode }) {
  return (
    <section className="border-t border-line-soft px-5 py-4 first:border-t-0">
      <div className="mb-2 flex items-center justify-between">
        <h4 className="eyebrow">{title}</h4>
        {aside}
      </div>
      {children}
    </section>
  )
}

function Head({ id, title, children }: { id?: string; title: string; children?: ReactNode }) {
  return (
    <div className="px-5 pb-4 pt-4">
      {id && <div className="mb-1 font-mono text-2xs text-ink-400">{id}</div>}
      <h3 className="text-[17px] font-semibold leading-snug tracking-[-0.01em] text-ink-900">{title}</h3>
      {children && <div className="mt-2.5 flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  )
}

/** Level 3 — exact source evidence, revealed on demand. */
export function Disclosure({ label, count, children, defaultOpen = false }: { label: string; count?: number; children: ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  return (
    <div className="border-t border-line-soft">
      <button onClick={() => setOpen((o) => !o)} className="flex w-full items-center gap-2 px-5 py-3 text-left hover:bg-canvas/60" aria-expanded={open}>
        <FileText className="size-3.5 text-ink-400" />
        <span className="text-sm font-medium text-ink-800">{label}</span>
        {count !== undefined && <span className="tnum rounded bg-ink-900/[0.06] px-1.5 text-2xs font-semibold text-ink-600">{count}</span>}
        <ChevronDown className={cn('ml-auto size-3.5 text-ink-400 transition-transform', open && 'rotate-180')} />
      </button>
      {open && <div className="animate-fade-in space-y-2.5 px-5 pb-4">{children}</div>}
    </div>
  )
}

export function Quote({ excerpt, stance }: { excerpt: Excerpt; stance?: Stance }) {
  const { project } = useWorkspace()
  const s = indexProject(project).sourceById.get(excerpt.sourceId)
  return (
    <figure className={cn('rounded-md border bg-white p-3', stance ? stanceMeta[stance].chip.split(' ')[0] : 'border-line')}>
      <figcaption className="mb-1.5 flex items-center gap-2 text-2xs">
        {stance && <span className={cn('font-semibold uppercase tracking-wide', stanceMeta[stance].text)}>{stanceMeta[stance].label}</span>}
        <span className="truncate text-ink-500">
          {s?.publisher} · {excerpt.location}
        </span>
        <span className="ml-auto font-mono text-ink-400">{excerpt.id}</span>
      </figcaption>
      {excerpt.match && (
        <div className="mb-1 text-[10.5px] text-accent-700" title="The highlighted words were found in the extracted source text. This does not confirm the claim is correct.">
          ✓ Quotation found in source text{excerpt.passageId ? ` (passage ${excerpt.passageId})` : ''}
        </div>
      )}
      <blockquote className="font-serif text-[13.5px] leading-relaxed text-ink-800">
        “<ExcerptText text={excerpt.text} highlight={excerpt.highlight} contra={stance === 'contradicts'} />”
      </blockquote>
    </figure>
  )
}

function RowLink({ onClick, id, children, right }: { onClick: () => void; id?: string; children: ReactNode; right?: ReactNode }) {
  return (
    <button onClick={onClick} className="group flex w-full items-center gap-2.5 rounded-md border border-line bg-white px-3 py-2 text-left transition-colors hover:border-line-strong hover:bg-canvas/50">
      {id && <span className="font-mono text-2xs text-ink-400">{id}</span>}
      <span className="min-w-0 flex-1 truncate text-sm text-ink-800">{children}</span>
      {right}
      <ArrowRight className="size-3 shrink-0 text-ink-300 group-hover:text-ink-600" />
    </button>
  )
}

function InterpretationNote({ children }: { children: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-signal-indigo/40 bg-[#F6F7FD] px-3 py-2.5">
      <div className="mb-1 text-2xs font-semibold uppercase tracking-wide text-signal-indigo">AI interpretation</div>
      <p className="text-sm leading-relaxed text-ink-700">{children}</p>
    </div>
  )
}

/** Visual supports / context / contradicts balance for a finding. */
export function EvidenceBalance({ findingId, compact }: { findingId: string; compact?: boolean }) {
  const { project } = useWorkspace()
  const f = project.findings.find((x) => x.id === findingId)
  if (!f) return null
  const order: Stance[] = ['supports', 'context', 'contradicts']
  return (
    <div>
      <div className="flex h-2 gap-[2px] overflow-hidden rounded-full">
        {order.flatMap((st) => f.evidence.filter((e) => e.stance === st).map((e) => <span key={e.excerptId} className={cn('flex-1', stanceMeta[st].bar)} />))}
      </div>
      {!compact && (
        <div className="mt-2 flex gap-4 text-xs">
          {order.map((st) => {
            const n = f.evidence.filter((e) => e.stance === st).length
            return (
              <span key={st} className={cn('flex items-center gap-1.5', n ? 'text-ink-700' : 'text-ink-400')}>
                <span className={cn('size-2 rounded-sm', stanceMeta[st].bar)} />
                <span className="tnum font-semibold">{n}</span> {stanceMeta[st].label.toLowerCase()}
              </span>
            )
          })}
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------ Bodies */

function InspectorBody({ s, go }: { s: Selection; go: (s: Selection) => void }) {
  const { project, verification } = useWorkspace()
  const { excerptById, sourceById } = indexProject(project)

  if (s.kind === 'finding') {
    const f = project.findings.find((x) => x.id === s.id)
    if (!f) return <Missing />
    const comps = findingCompetitors(project, f)
    const imps = project.implications.filter((i) => i.findingIds.includes(f.id))
    const conflicts = project.contradictions.filter((c) => f.evidence.some((e) => e.excerptId === c.claimA.excerptId || e.excerptId === c.claimB.excerptId))
    return (
      <>
        <Head id={f.id} title={f.title}>
          <CategoryTag category={f.category} />
          <VerificationPill status={verification(f.id).status} />
          <EvidenceStatusBadge status={f.evidenceStatus} />
        </Head>
        {f.evidenceStatus === 'insufficient' && (
          <div className="mx-5 mb-3 rounded-md border border-[#F2D3DF] bg-[#FBEEF3] px-3 py-2 text-xs text-[#9C3A5E]">
            No supporting quotation for this finding could be found in the uploaded sources. Treat it as unsupported unless an analyst finds evidence.
          </div>
        )}
        {!!f.rejectedCitations && f.evidenceStatus !== 'insufficient' && (
          <div className="mx-5 mb-3 rounded-md bg-[#FBF3E3] px-3 py-2 text-xs text-[#8A5D0A]">
            {f.rejectedCitations} quotation{f.rejectedCitations > 1 ? 's' : ''} cited by the AI could not be found in the source text and {f.rejectedCitations > 1 ? 'were' : 'was'} discarded.
          </div>
        )}
        <div className="mx-5 mb-4 grid grid-cols-3 gap-px overflow-hidden rounded-md border border-line bg-line">
          <Metric label={f.confidenceScore === undefined ? 'Evidence basis' : 'Confidence'}>
            <ConfidenceMeter score={f.confidenceScore} level={f.confidence} compact />
          </Metric>
          <Metric label="Impact">
            <LevelText tone="neutral" level={f.impact} />
          </Metric>
          <Metric label="Sources">
            <span className="tnum text-sm font-semibold text-ink-900">{findingSourceIds(f).length}</span>
          </Metric>
        </div>
        <Section title={project.mode === 'live' ? 'What the sources state' : 'What it means'}>
          <p className="text-sm leading-relaxed text-ink-700">{f.statement}</p>
        </Section>
        <Section title="Evidence balance">
          <EvidenceBalance findingId={f.id} />
          {conflicts.map((c) => (
            <button key={c.id} onClick={() => go({ kind: 'contradiction', id: c.id })} className="mt-2.5 flex w-full items-center gap-2 rounded-md bg-[#FBEEF3] px-3 py-2 text-left text-xs text-[#9C3A5E] hover:bg-[#F7E3EB]">
              <TriangleAlert className="size-3.5" /> Potential conflict: {c.title}
              <ArrowRight className="ml-auto size-3" />
            </button>
          ))}
        </Section>
        {imps.length > 0 && (
          <Section title="Why it matters">
            <div className="space-y-1.5">
              {imps.map((i) => (
                <RowLink key={i.id} onClick={() => go({ kind: 'implication', id: i.id })} right={<Badge tone="outline">{i.label}</Badge>}>
                  {i.title}
                </RowLink>
              ))}
            </div>
          </Section>
        )}
        {comps.length > 0 && (
          <Section title="Companies involved">
            <div className="flex flex-wrap gap-1.5">
              {comps.map((c) => (
                <button key={c.id} onClick={() => go({ kind: 'competitor', id: c.id })} className="inline-flex items-center gap-1.5 rounded-md border border-line bg-white px-2 py-1 text-xs font-medium text-ink-700 hover:border-line-strong">
                  <Building2 className="size-3 text-ink-400" /> {c.name}
                </button>
              ))}
            </div>
          </Section>
        )}
        <Disclosure label="Source evidence" count={f.evidence.length}>
          {f.evidence.map((e) => {
            const ex = excerptById.get(e.excerptId)
            return ex ? <Quote key={e.excerptId} excerpt={ex} stance={e.stance} /> : null
          })}
          <div className="rounded-md bg-canvas px-3 py-2 text-xs text-ink-600">
            <span className="font-semibold text-ink-800">{project.mode === 'live' ? 'AI interpretation · ' : 'Engine rationale · '}</span>
            {f.rationale}
          </div>
        </Disclosure>
        <Footer to={`/evidence?f=${f.id}`} label="Verify in Evidence Review" />
      </>
    )
  }

  if (s.kind === 'source') {
    const src = sourceById.get(s.id)
    if (!src) return <Missing />
    const cited = project.findings.filter((f) => f.evidence.some((e) => e.excerptId.startsWith(src.id + '-')))
    const links = project.connections.filter((k) => k.from.sourceId === src.id || k.to.sourceId === src.id)
    const conflicts = project.contradictions.filter((c) => [c.claimA.excerptId, c.claimB.excerptId].some((x) => x.startsWith(src.id + '-')))
    return (
      <>
        <div className="flex items-start gap-3 px-5 pt-4">
          <SourceIcon type={src.type} className="size-9" />
          <div className="min-w-0">
            <div className="font-mono text-2xs text-ink-400">
              {src.id} · {src.type}
            </div>
            <h3 className="text-[16px] font-semibold leading-snug text-ink-900">{src.title}</h3>
            <div className="mt-1 flex items-center gap-2 text-xs text-ink-500">
              {src.publisher} · {src.date} <ReliabilityDots level={src.reliability} />
            </div>
          </div>
        </div>
        <Section title="Summary">
          <p className="text-sm text-ink-700">{src.summary}</p>
        </Section>
        <Section title={`Cited in ${cited.length} finding${cited.length === 1 ? '' : 's'}`}>
          <div className="space-y-1.5">
            {cited.length === 0 && <div className="text-xs text-ink-500">Not yet cited by any finding.</div>}
            {cited.map((f) => {
              const st = f.evidence.find((e) => e.excerptId.startsWith(src.id + '-'))!.stance
              return (
                <RowLink key={f.id} id={f.id} onClick={() => go({ kind: 'finding', id: f.id })} right={<span className={cn('text-2xs font-semibold', stanceMeta[st].text)}>{stanceMeta[st].label}</span>}>
                  {f.title}
                </RowLink>
              )
            })}
          </div>
        </Section>
        {(links.length > 0 || conflicts.length > 0) && (
          <Section title="Relationships with other sources">
            <div className="space-y-1.5">
              {links.map((k) => (
                <RowLink key={k.id} id={k.id} onClick={() => go({ kind: 'connection', id: k.id })}>
                  {k.title}
                </RowLink>
              ))}
              {conflicts.map((c) => (
                <RowLink key={c.id} id={c.id} onClick={() => go({ kind: 'contradiction', id: c.id })} right={<Badge tone="rose">Conflict</Badge>}>
                  {c.title}
                </RowLink>
              ))}
            </div>
          </Section>
        )}
        <Disclosure label="Extracted passages" count={src.excerpts.length}>
          {src.excerpts.length === 0 ? <div className="text-xs text-ink-500">Extraction pending.</div> : src.excerpts.map((ex) => <Quote key={ex.id} excerpt={ex} />)}
        </Disclosure>
        <Footer to={`/sources?s=${src.id}`} label="Open in Source Intelligence" />
      </>
    )
  }

  if (s.kind === 'theme') {
    const fs = project.findings.filter((f) => f.category === s.id)
    const srcCount = new Set(fs.flatMap(findingSourceIds)).size
    return (
      <>
        <Head title={s.id}>
          <Badge tone="outline">
            {fs.length} findings · {srcCount} sources
          </Badge>
        </Head>
        <Section title="Findings in this theme">
          <div className="space-y-1.5">
            {fs.map((f) => (
              <RowLink key={f.id} id={f.id} onClick={() => go({ kind: 'finding', id: f.id })} right={<StatusDot status={verification(f.id).status} />}>
                {f.title}
              </RowLink>
            ))}
          </div>
        </Section>
      </>
    )
  }

  if (s.kind === 'competitor') {
    const c = project.competitors.find((x) => x.id === s.id)
    if (!c) return <Missing />
    const fs = findingsForCompetitor(project, c)
    const mentions = sourcesMentioning(project, c)
    const row = project.matrix[c.id] ?? {}
    return (
      <>
        <Head title={c.name}>
          <Badge tone="outline">{c.segment}</Badge>
          <span className="text-xs text-ink-500">{c.hq}</span>
        </Head>
        <Section title="Profile">
          <InterpretationNote>{c.summary}</InterpretationNote>
        </Section>
        <Section title="Relative position by theme">
          <div className="space-y-1">
            {project.themes.map((t) => {
              const cell = row[t]
              if (!cell) return null
              const p = positionOf(cell)
              return (
                <div key={t} className="flex items-center gap-2.5 text-xs">
                  <span className={cn('size-2 rounded-full', positionStyle[p].dot)} />
                  <span className="w-[110px] truncate text-ink-500">{t}</span>
                  <span className="flex-1 truncate font-medium text-ink-800">{cell.label}</span>
                  <span className={cn('text-2xs', cell.sourceIds.length ? 'text-ink-500' : 'italic text-ink-400')}>{cell.sourceIds.length ? `${cell.sourceIds.length} src` : 'inferred'}</span>
                </div>
              )
            })}
          </div>
        </Section>
        <Section title={`Referenced in ${fs.length} finding${fs.length === 1 ? '' : 's'}`}>
          <div className="space-y-1.5">
            {fs.length === 0 && <div className="text-xs text-ink-500">No findings reference this company.</div>}
            {fs.map((f) => (
              <RowLink key={f.id} id={f.id} onClick={() => go({ kind: 'finding', id: f.id })}>
                {f.title}
              </RowLink>
            ))}
          </div>
        </Section>
        <Disclosure label="Sources mentioning this company" count={mentions.length}>
          {mentions.map((m) => (
            <RowLink key={m.id} id={m.id} onClick={() => go({ kind: 'source', id: m.id })}>
              {m.title}
            </RowLink>
          ))}
        </Disclosure>
        {c.evidence && c.evidence.length > 0 && (
          <Disclosure label="Quoted passages for this profile" count={c.evidence.length}>
            {c.evidence.map((id) => excerptById.get(id)).map((ex) => ex && <Quote key={ex.id} excerpt={ex} />)}
          </Disclosure>
        )}
        <Footer to={`/landscape?c=${c.id}`} label="Open in Competitive Landscape" />
      </>
    )
  }

  if (s.kind === 'implication') {
    const im = project.implications.find((x) => x.id === s.id)
    if (!im) return <Missing />
    const fs = project.findings.filter((f) => im.findingIds.includes(f.id))
    return (
      <>
        <Head id={im.id} title={im.title}>
          <Badge tone="navy">{im.label}</Badge>
          <Badge tone="outline">{im.horizon}</Badge>
        </Head>
        <Section title="Documented basis">
          <div className="space-y-2">
            {fs.map((f) => (
              <button key={f.id} onClick={() => go({ kind: 'finding', id: f.id })} className="block w-full rounded-md border border-line bg-white p-3 text-left hover:border-line-strong">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-2xs text-ink-400">{f.id}</span>
                  <VerificationPill status={verification(f.id).status} />
                  <span className="ml-auto text-2xs text-ink-500">{findingSourceIds(f).length} sources</span>
                </div>
                <div className="mt-1 text-sm font-medium text-ink-900">{f.title}</div>
              </button>
            ))}
          </div>
        </Section>
        <Section title="Reasoning">
          <InterpretationNote>{im.description}</InterpretationNote>
        </Section>
        <Disclosure label="Underlying source evidence" count={fs.reduce((a, f) => a + f.evidence.length, 0)}>
          {fs.flatMap((f) =>
            f.evidence.map((e) => {
              const ex = excerptById.get(e.excerptId)
              return ex ? <Quote key={f.id + e.excerptId} excerpt={ex} stance={e.stance} /> : null
            }),
          )}
        </Disclosure>
      </>
    )
  }

  if (s.kind === 'trend') {
    const t = project.trends.find((x) => x.id === s.id)
    if (!t) return <Missing />
    const srcs = t.sourceIds.map((id) => sourceById.get(id)).filter(Boolean) as NonNullable<ReturnType<typeof sourceById.get>>[]
    return (
      <>
        <Head id={t.id} title={t.title}>
          <Badge tone={t.direction === 'Accelerating' ? 'accent' : t.direction === 'Emerging' ? 'indigo' : 'neutral'}>{t.direction}</Badge>
          <Badge tone="outline">{t.horizon}</Badge>
        </Head>
        <Section title="Pattern">
          <InterpretationNote>{t.description}</InterpretationNote>
        </Section>
        <Section title={`Observed in ${srcs.length} sources`}>
          <div className="space-y-1.5">
            {srcs.map((src) => (
              <RowLink key={src.id} id={src.id} onClick={() => go({ kind: 'source', id: src.id })} right={<span className="text-2xs text-ink-500">{src.date}</span>}>
                {src.title}
              </RowLink>
            ))}
          </div>
        </Section>
        {t.evidence ? (
          <Disclosure label="Source passages" count={t.evidence.length}>
            {t.evidence.map((id) => excerptById.get(id)).map((ex) => ex && <Quote key={ex.id} excerpt={ex} />)}
          </Disclosure>
        ) : (
          <Disclosure label="Source passages" count={srcs.reduce((a, x) => a + x.excerpts.length, 0)}>
            {srcs.flatMap((x) => x.excerpts.map((ex) => <Quote key={ex.id} excerpt={ex} />))}
          </Disclosure>
        )}
      </>
    )
  }

  if (s.kind === 'contradiction') {
    const c = project.contradictions.find((x) => x.id === s.id)
    if (!c) return <Missing />
    const a = excerptById.get(c.claimA.excerptId)
    const b = excerptById.get(c.claimB.excerptId)
    return (
      <>
        <Head id={c.id} title={c.title}>
          <Badge tone="rose">
            <TriangleAlert /> Potential conflict
          </Badge>
          {c.comparability === 'unclear' && <Badge tone="amber">Analyst review required</Badge>}
          <LevelText level={c.severity} label={`${c.severity} severity`} />
          <Badge tone="outline">{c.resolution}</Badge>
        </Head>
        <div className="mx-5 mb-4 grid grid-cols-2 gap-2">
          {[
            { claim: c.claimA, ex: a, tag: 'A' },
            { claim: c.claimB, ex: b, tag: 'B' },
          ].map(({ claim, ex, tag }) => (
            <button
              key={tag}
              onClick={() => ex && go({ kind: 'source', id: ex.sourceId })}
              className={cn('rounded-md border p-3 text-left hover:shadow-sm', tag === 'A' ? 'border-line bg-canvas/60' : 'border-[#F2D3DF] bg-[#FBEEF3]/50')}
            >
              <div className="mb-1 text-2xs font-semibold uppercase tracking-wide text-ink-500">Claim {tag}</div>
              <div className="text-sm font-medium leading-snug text-ink-900">{claim.text}</div>
              <div className="mt-2 truncate text-2xs text-ink-500">
                <span className="font-mono">{ex?.sourceId}</span> · {ex && sourceById.get(ex.sourceId)?.publisher}
              </div>
            </button>
          ))}
        </div>
        <Section title="Engine assessment">
          <InterpretationNote>{c.assessment}</InterpretationNote>
          <p className="mt-2 text-2xs text-ink-500">
            {c.comparability === 'unclear'
              ? 'Potential contradiction — analyst review required. The engine could not establish whether both claims cover the same period, place and definition.'
              : 'Flagged automatically. An analyst must confirm whether the sources genuinely conflict.'}
          </p>
        </Section>
        {c.scopeCheck && (
          <Section title="Date, place and definition check (AI)">
            <InterpretationNote>{c.scopeCheck}</InterpretationNote>
          </Section>
        )}
        {project.mode === 'live' && (
          <Section title="Analyst decision">
            {c.review ? (
              <div className="rounded-r border-l-2 border-accent-500 bg-accent-50/50 px-3 py-2 text-xs text-ink-700">
                <div className="font-semibold text-accent-700">
                  {c.review.status === 'Under review' ? 'Reviewing' : c.review.status} · {c.review.by} · {new Date(c.review.updatedAt).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })}
                  {c.review.carriedFrom && ` · carried from ${c.review.carriedFrom}`}
                </div>
                <p className="mt-0.5">{c.review.note || 'No justification recorded.'}</p>
              </div>
            ) : (
              <p className="text-xs text-ink-500">No analyst decision yet. Set the status and justification on the Conflicts tab.</p>
            )}
          </Section>
        )}
        <Disclosure label="Exact quotations" count={2}>
          {a && <Quote excerpt={a} />}
          {b && <Quote excerpt={b} stance="contradicts" />}
        </Disclosure>
      </>
    )
  }

  if (s.kind === 'connection') {
    const k = project.connections.find((x) => x.id === s.id)
    if (!k) return <Missing />
    const fa = sourceById.get(k.from.sourceId)
    const fb = sourceById.get(k.to.sourceId)
    return (
      <>
        <Head id={k.id} title={k.title}>
          <Badge tone={k.strength === 'High' ? 'accent' : k.strength === 'Medium' ? 'indigo' : 'neutral'}>{k.strength} strength</Badge>
          {k.strength === 'Low' && project.mode !== 'live' && <Badge tone="outline">Inferred link</Badge>}
        </Head>
        <div className="mx-5 mb-4 flex items-stretch gap-2">
          <button onClick={() => go({ kind: 'source', id: k.from.sourceId })} className="flex-1 rounded-md border border-line bg-canvas/60 p-2.5 text-left hover:border-line-strong">
            <div className="font-mono text-2xs text-ink-400">{k.from.sourceId}</div>
            <div className="text-sm font-medium leading-snug text-ink-900">{k.from.label}</div>
          </button>
          <div className="flex flex-col items-center justify-center px-1 text-2xs font-semibold text-signal-indigo">
            {k.relation}
            <ArrowRight className="size-3.5" />
          </div>
          <button onClick={() => go({ kind: 'source', id: k.to.sourceId })} className="flex-1 rounded-md border border-line bg-canvas/60 p-2.5 text-left hover:border-line-strong">
            <div className="font-mono text-2xs text-ink-400">{k.to.sourceId}</div>
            <div className="text-sm font-medium leading-snug text-ink-900">{k.to.label}</div>
          </button>
        </div>
        <Section title="Why it matters">
          <InterpretationNote>{k.description}</InterpretationNote>
        </Section>
        {k.from.excerptId && k.to.excerptId ? (
          <Disclosure label="Quoted passages" count={2} defaultOpen>
            {[k.from.excerptId, k.to.excerptId].map((id) => excerptById.get(id)).map((ex) => ex && <Quote key={ex.id} excerpt={ex} />)}
          </Disclosure>
        ) : (
          <Disclosure label="Passages from both sources" count={(fa?.excerpts.length ?? 0) + (fb?.excerpts.length ?? 0)}>
            {[...(fa?.excerpts ?? []), ...(fb?.excerpts ?? [])].map((ex) => (
              <Quote key={ex.id} excerpt={ex} />
            ))}
          </Disclosure>
        )}
      </>
    )
  }

  if (s.kind === 'evidence') {
    const f = project.findings.find((x) => x.id === s.findingId)
    const ex = excerptById.get(s.excerptId)
    const link = f?.evidence.find((e) => e.excerptId === s.excerptId)
    if (!f || !ex || !link) return <Missing />
    const src = sourceById.get(ex.sourceId)!
    return (
      <>
        <Head title={`${src.publisher} ${link.stance === 'supports' ? 'supports' : link.stance === 'contradicts' ? 'contradicts' : 'adds context to'} ${f.id}`}>
          <span className={cn('rounded border px-1.5 py-0.5 text-2xs font-semibold', stanceMeta[link.stance].chip)}>{stanceMeta[link.stance].label}</span>
          <ReliabilityDots level={src.reliability} />
        </Head>
        <div className="mx-5 mb-4 space-y-1.5">
          <RowLink id={src.id} onClick={() => go({ kind: 'source', id: src.id })}>
            {src.title}
          </RowLink>
          <RowLink id={f.id} onClick={() => go({ kind: 'finding', id: f.id })}>
            {f.title}
          </RowLink>
        </div>
        <Section title="Exact quotation">
          <Quote excerpt={ex} stance={link.stance} />
        </Section>
      </>
    )
  }

  if (s.kind === 'cell') {
    const c = project.competitors.find((x) => x.id === s.competitorId)
    const cell = project.matrix[s.competitorId]?.[s.theme]
    if (!c || !cell) return <Missing />
    const p = positionOf(cell)
    const srcs = cell.sourceIds.map((id) => sourceById.get(id)).filter(Boolean) as NonNullable<ReturnType<typeof sourceById.get>>[]
    return (
      <>
        <Head title={`${c.name} · ${s.theme}`}>
          <span className={cn('inline-flex items-center gap-1.5 rounded px-1.5 py-0.5 text-2xs font-semibold ring-1 ring-inset', positionStyle[p].cell, positionStyle[p].text)}>
            <span className={cn('size-1.5 rounded-full', positionStyle[p].dot)} /> {positionStyle[p].label}
          </span>
          <Badge tone="outline">{cell.label}</Badge>
          {cell.trend && <span className="text-2xs text-ink-500">{cell.trend === 'up' ? 'Improving' : cell.trend === 'down' ? 'Weakening' : 'Stable'}</span>}
        </Head>
        <Section title="Assessment">
          <InterpretationNote>{cell.signal}</InterpretationNote>
          <p className="mt-2 text-2xs text-ink-500">
            {project.mode === 'live' ? 'Relative position is assessed by AI from the quoted passages, within this peer set. It is not a measured score.' : 'Relative position is analyst-coded within this peer set. It is not a measured score.'}
          </p>
        </Section>
        <Section title="Evidence basis">
          {srcs.length === 0 ? (
            <div className="rounded-md border border-dashed border-signal-amber/50 bg-[#FBF3E3]/60 px-3 py-2 text-xs text-[#8A5D0A]">No direct source — analyst inference. Treat with caution.</div>
          ) : (
            <div className="space-y-1.5">
              {srcs.map((x) => (
                <RowLink key={x.id} id={x.id} onClick={() => go({ kind: 'source', id: x.id })}>
                  {x.title}
                </RowLink>
              ))}
            </div>
          )}
        </Section>
        {cell.evidence ? (
          <Disclosure label="Quoted passages" count={cell.evidence.length}>
            {cell.evidence.map((id) => excerptById.get(id)).map((ex) => ex && <Quote key={ex.id} excerpt={ex} />)}
          </Disclosure>
        ) : (
          srcs.length > 0 && (
            <Disclosure label="Source passages" count={srcs.reduce((a, x) => a + x.excerpts.length, 0)}>
              {srcs.flatMap((x) => x.excerpts.map((ex) => <Quote key={ex.id} excerpt={ex} />))}
            </Disclosure>
          )
        )}
        <div className="border-t border-line-soft px-5 py-3">
          <button onClick={() => go({ kind: 'competitor', id: c.id })} className="text-xs font-medium text-accent-700 hover:underline">
            View full {c.name} profile →
          </button>
        </div>
      </>
    )
  }

  if (s.kind === 'relation') {
    const f = project.findings.find((x) => x.id === s.findingId)
    if (!f) return <Missing />
    const target =
      s.target === 'theme'
        ? { name: s.id, text: `The synthesis engine classified ${f.id} under the “${s.id}” theme.`, sel: { kind: 'theme', id: s.id } as Selection }
        : s.target === 'competitor'
          ? (() => {
              const c = project.competitors.find((x) => x.id === s.id) ?? competitorFor(project, s.id)
              return { name: c?.name ?? s.id, text: `${f.id} explicitly references ${c?.name}, based on entities extracted from its evidence.`, sel: { kind: 'competitor', id: c?.id ?? s.id } as Selection }
            })()
          : (() => {
              const im = project.implications.find((x) => x.id === s.id)
              return { name: im?.title ?? s.id, text: `Implication ${s.id} is derived from ${im?.findingIds.join(', ')} — including ${f.id}.`, sel: { kind: 'implication', id: s.id } as Selection }
            })()
    return (
      <>
        <Head title={target.text} />
        <div className="mx-5 mb-4 space-y-1.5">
          <RowLink id={f.id} onClick={() => go({ kind: 'finding', id: f.id })}>
            {f.title}
          </RowLink>
          <RowLink onClick={() => go(target.sel)}>{target.name}</RowLink>
        </div>
      </>
    )
  }

  return <Missing />
}

function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="bg-white px-3 py-2">
      <div className="mb-1 text-2xs text-ink-500">{label}</div>
      {children}
    </div>
  )
}

export function StatusDot({ status }: { status: string }) {
  return (
    <span
      className={cn(
        'size-1.5 shrink-0 rounded-full',
        status === 'verified' && 'bg-accent-500',
        status === 'pending' && 'bg-ink-300',
        status === 'flagged' && 'bg-signal-amber',
        status === 'rejected' && 'bg-signal-rose',
      )}
    />
  )
}

function Footer({ to, label }: { to: string; label: string }) {
  return (
    <div className="sticky bottom-0 border-t border-line bg-white/95 px-5 py-3 backdrop-blur">
      <Link to={to} className="flex items-center justify-center gap-2 rounded-md bg-navy-900 px-3 py-2 text-sm font-medium text-white hover:bg-navy-800">
        <BookOpenCheck className="size-3.5 text-accent-400" /> {label}
      </Link>
    </div>
  )
}

function Missing() {
  return <div className="px-5 py-10 text-center text-sm text-ink-500">This item is not part of the current project.</div>
}
