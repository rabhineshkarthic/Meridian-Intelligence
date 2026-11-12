import { Check, ChevronDown, ChevronUp, ExternalLink, FileText, Flag, History, RotateCcw, ShieldCheck, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import type { Stance, VerificationStatus } from '@/data/types'
import { indexProject } from '@/lib/project'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Badge, Button, Kbd, Segmented } from '@/components/ui/primitives'
import { ExcerptText } from '@/components/shared/ExcerptText'
import { CategoryTag, CompanyChip, ConfidenceMeter, EvidenceStatusBadge, LevelText, ReliabilityDots, SourceIcon, VerificationPill } from '@/components/shared/intel'
import { AnalysisGate, usePhaseTimer } from '@/components/shared/live'

type QueueFilter = 'all' | VerificationStatus

const stanceStyle: Record<Stance, { label: string; text: string; border: string; bg: string }> = {
  supports: { label: 'Supports', text: 'text-accent-700', border: 'border-accent-400', bg: 'bg-accent-50' },
  contradicts: { label: 'Contradicts', text: 'text-[#9C3A5E]', border: 'border-signal-rose', bg: 'bg-[#FBEEF3]' },
  context: { label: 'Context', text: 'text-ink-600', border: 'border-ink-400', bg: 'bg-canvas' },
}

export default function EvidenceReview() {
  const { project } = useWorkspace()
  return (
    <AnalysisGate page="Evidence Review">
      {project.findings.length === 0 ? (
        <div className="px-6 py-16 text-center text-sm text-ink-500">The latest analysis produced no findings to review.</div>
      ) : (
        <EvidenceReviewInner />
      )}
    </AnalysisGate>
  )
}

function EvidenceReviewInner() {
  const { project, verification, setVerification, resetVerification, isLive } = useWorkspace()
  usePhaseTimer('verification', isLive)
  const [params, setParams] = useSearchParams()
  const [filter, setFilter] = useState<QueueFilter>('all')
  const { excerptById, sourceById } = indexProject(project)

  const queue = useMemo(
    () => project.findings.filter((f) => filter === 'all' || verification(f.id).status === filter),
    [project, filter, verification],
  )
  const fid = params.get('f')
  const finding = project.findings.find((f) => f.id === fid) ?? queue[0] ?? project.findings[0]
  const record = verification(finding.id)

  const [excerptId, setExcerptId] = useState<string | undefined>(finding.evidence[0]?.excerptId)
  const [note, setNote] = useState(record.note)
  useEffect(() => {
    setExcerptId(finding.evidence[0]?.excerptId)
    setNote(verification(finding.id).note)
  }, [finding.id, project.id])

  const excerpt = excerptId ? excerptById.get(excerptId) : undefined
  const source = excerpt ? sourceById.get(excerpt.sourceId) : undefined
  const citedSourceIds = Array.from(new Set(finding.evidence.map((e) => e.excerptId.split('-')[0])))

  const select = (id: string) => setParams({ f: id }, { replace: true })
  const idx = queue.findIndex((f) => f.id === finding.id)
  const step = (d: number) => {
    const next = queue[Math.min(Math.max((idx < 0 ? 0 : idx) + d, 0), queue.length - 1)]
    if (next) select(next.id)
  }
  const decide = (s: VerificationStatus) => {
    setVerification(finding.id, s, note)
    if (s !== 'pending' && filter === 'all') setTimeout(() => step(1), 220)
  }

  // Keyboard shortcuts: j/k navigate, v/f/r decide.
  const decideRef = useRef(decide)
  const stepRef = useRef(step)
  decideRef.current = decide
  stepRef.current = step
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || e.metaKey || e.ctrlKey) return
      if (e.key === 'j') stepRef.current(1)
      else if (e.key === 'k') stepRef.current(-1)
      else if (e.key === 'v') decideRef.current('verified')
      else if (e.key === 'f') decideRef.current('flagged')
      else if (e.key === 'r') decideRef.current('rejected')
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const docRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    docRef.current?.querySelector(`[data-ex="${excerptId}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [excerptId])

  const counts = (s: VerificationStatus) => project.findings.filter((f) => verification(f.id).status === s).length
  const reviewed = project.findings.length - counts('pending')

  return (
    <div className="flex h-full flex-col">
      {/* Review header */}
      <div className="flex shrink-0 items-center gap-4 border-b border-line bg-white px-6 py-3">
        <div className="min-w-0">
          <div className="eyebrow">Research · Analyst verification</div>
          <h1 className="text-[17px] font-semibold tracking-[-0.01em] text-ink-900">Evidence Review</h1>
        </div>
        <div className="ml-6 hidden flex-1 items-center gap-3 md:flex">
          <div className="flex h-1.5 w-56 gap-[2px] overflow-hidden rounded-full bg-ink-900/[0.06]">
            {(['verified', 'flagged', 'rejected'] as const).map((s) =>
              counts(s) ? (
                <div
                  key={s}
                  style={{ width: `${(counts(s) / project.findings.length) * 100}%` }}
                  className={cn(s === 'verified' && 'bg-accent-500', s === 'flagged' && 'bg-signal-amber', s === 'rejected' && 'bg-signal-rose')}
                />
              ) : null,
            )}
          </div>
          <span className="tnum text-xs text-ink-600">
            <span className="font-semibold text-ink-900">{reviewed}</span> of {project.findings.length} reviewed
          </span>
        </div>
        <div className="flex items-center gap-3 text-2xs text-ink-500">
          <span className="hidden items-center gap-1 lg:flex">
            <Kbd>J</Kbd>
            <Kbd>K</Kbd> navigate
          </span>
          <span className="hidden items-center gap-1 lg:flex">
            <Kbd>V</Kbd> verify <Kbd>F</Kbd> flag <Kbd>R</Kbd> reject
          </span>
          <Button size="xs" variant="ghost" onClick={() => (!isLive || window.confirm('Clear all review decisions for the current analysis?')) && resetVerification()}>
            <RotateCcw /> {isLive ? 'Reset reviews' : 'Reset demo'}
          </Button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        {/* Queue */}
        <aside className="flex w-[268px] shrink-0 flex-col border-r border-line bg-white">
          <div className="border-b border-line-soft p-2">
            <Segmented
              size="xs"
              className="w-full [&>button]:flex-1 [&>button]:justify-center"
              value={filter}
              onChange={setFilter}
              options={[
                { value: 'all', label: 'All' },
                { value: 'pending', label: 'Open', count: counts('pending') },
                { value: 'verified', label: 'Done', count: counts('verified') },
                { value: 'flagged', label: 'Flag', count: counts('flagged') },
              ]}
            />
          </div>
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto">
            {queue.length === 0 && <div className="px-4 py-8 text-center text-xs text-ink-500">No findings in this state.</div>}
            {queue.map((f) => {
              const st = verification(f.id).status
              const on = f.id === finding.id
              return (
                <button
                  key={f.id}
                  onClick={() => select(f.id)}
                  className={cn('relative block w-full border-b border-line-soft px-3.5 py-2.5 text-left transition-colors', on ? 'bg-accent-50/60' : 'hover:bg-canvas/70')}
                >
                  {on && <span className="absolute inset-y-0 left-0 w-[3px] bg-accent-500" />}
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-2xs text-ink-400">{f.id}</span>
                    <span
                      className={cn(
                        'size-1.5 rounded-full',
                        st === 'verified' && 'bg-accent-500',
                        st === 'pending' && 'bg-ink-300',
                        st === 'flagged' && 'bg-signal-amber',
                        st === 'rejected' && 'bg-signal-rose',
                      )}
                    />
                    <span className="ml-auto text-2xs text-ink-400">{f.evidence.length} refs</span>
                  </div>
                  <div className={cn('mt-0.5 line-clamp-2 text-xs leading-snug', on ? 'font-semibold text-ink-900' : 'font-medium text-ink-700')}>{f.title}</div>
                </button>
              )
            })}
          </div>
        </aside>

        {/* Finding */}
        <section className="flex min-w-0 flex-1 flex-col border-r border-line bg-canvas">
          <div className="scroll-thin min-h-0 flex-1 overflow-y-auto px-6 py-5">
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-medium text-ink-500">{finding.id}</span>
              <CategoryTag category={finding.category} />
              <VerificationPill status={record.status} />
              <EvidenceStatusBadge status={finding.evidenceStatus} />
              <div className="ml-auto flex items-center gap-0.5">
                <Button size="icon" variant="ghost" onClick={() => step(-1)} aria-label="Previous">
                  <ChevronUp />
                </Button>
                <Button size="icon" variant="ghost" onClick={() => step(1)} aria-label="Next">
                  <ChevronDown />
                </Button>
              </div>
            </div>
            <h2 className="mt-2 text-[18px] font-semibold leading-snug tracking-[-0.01em] text-ink-900">{finding.title}</h2>
            <p className="mt-2 text-[14px] leading-relaxed text-ink-700">{finding.statement}</p>
            {finding.evidenceStatus === 'insufficient' && (
              <div className="mt-3 rounded-md border border-[#F2D3DF] bg-[#FBEEF3] px-3 py-2 text-xs text-[#9C3A5E]">
                No supporting quotation could be verified in the sources. Reject this finding or flag it unless you can locate evidence yourself.
              </div>
            )}
            {!!finding.rejectedCitations && finding.evidenceStatus !== 'insufficient' && (
              <div className="mt-3 rounded-md bg-[#FBF3E3] px-3 py-2 text-xs text-[#8A5D0A]">
                {finding.rejectedCitations} cited quotation(s) were not found in the source text and were removed from the evidence chain.
              </div>
            )}

            <div className="mt-4 grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-line bg-line">
              <div className="bg-white px-3 py-2.5">
                <div className="text-2xs text-ink-500">{finding.confidenceScore === undefined ? 'Evidence basis' : 'Model confidence'}</div>
                <div className="mt-1">
                  <ConfidenceMeter score={finding.confidenceScore} level={finding.confidence} />
                </div>
              </div>
              <div className="bg-white px-3 py-2.5">
                <div className="text-2xs text-ink-500">Business impact</div>
                <div className="mt-1">
                  <LevelText tone="neutral" level={finding.impact} />
                </div>
              </div>
              <div className="bg-white px-3 py-2.5">
                <div className="text-2xs text-ink-500">Independent sources</div>
                <div className="tnum mt-0.5 text-sm font-semibold text-ink-900">{citedSourceIds.length}</div>
              </div>
            </div>

            {finding.companies.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-1">
                <span className="mr-1 text-2xs text-ink-500">Entities</span>
                {finding.companies.map((c) => (
                  <CompanyChip key={c} name={c} />
                ))}
              </div>
            )}

            <div className="mt-5">
              <div className="eyebrow mb-2">Evidence chain · select to inspect source</div>
              <div className="space-y-2">
                {finding.evidence.map((e) => {
                  const ex = excerptById.get(e.excerptId)
                  const src = ex && sourceById.get(ex.sourceId)
                  if (!ex || !src) return null
                  const st = stanceStyle[e.stance]
                  const on = e.excerptId === excerptId
                  return (
                    <button
                      key={e.excerptId}
                      onClick={() => setExcerptId(e.excerptId)}
                      className={cn(
                        'block w-full rounded-lg border-l-[3px] bg-white px-3.5 py-2.5 text-left shadow-panel transition-all',
                        st.border,
                        on ? 'ring-1 ring-navy-900' : 'hover:shadow-[0_2px_6px_rgba(16,24,40,0.06)]',
                      )}
                    >
                      <div className="flex items-center gap-2 text-2xs">
                        <span className={cn('font-semibold uppercase tracking-wide', st.text)}>{st.label}</span>
                        <span className="text-ink-300">·</span>
                        <span className="truncate text-ink-500">
                          {src.publisher} · {ex.location}
                        </span>
                        <ReliabilityDots level={src.reliability} />
                        <span className="ml-auto font-mono text-ink-400">{ex.id}</span>
                      </div>
                      <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-ink-700">{ex.text}</p>
                    </button>
                  )
                })}
              </div>
            </div>

            <div className="mt-4 rounded-lg border border-line bg-white px-3.5 py-2.5">
              <div className="eyebrow mb-1">{isLive ? 'AI interpretation' : 'Engine rationale'}</div>
              <p className="text-xs leading-relaxed text-ink-600">{finding.rationale}</p>
            </div>

            {record.updatedAt && (
              <div className="mt-3 flex items-center gap-1.5 text-2xs text-ink-500">
                <History className="size-3" /> Last decision by {record.by} · {record.updatedAt}
                {record.carriedFrom && <span> · carried over from {record.carriedFrom} (statement, interpretation and evidence unchanged)</span>}
              </div>
            )}
          </div>

          {/* Decision bar */}
          <div className="shrink-0 border-t border-line bg-white px-6 py-3">
            <div className="mb-1.5 flex items-center justify-between">
              <span className="eyebrow">Analyst decision</span>
              <span className="flex items-center gap-1 text-2xs text-ink-500">
                <ShieldCheck className="size-3.5 text-accent-600" /> {isLive ? 'Unverified findings are marked as drafts in the brief' : 'Only verified findings enter the brief by default'}
              </span>
            </div>
            {isLive && (
              <p className="mb-1.5 text-2xs text-ink-500">
                A matched quotation shows only that the words appear in the source. Your decision records whether the finding and its interpretation are correct.
              </p>
            )}
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={2}
              placeholder="Analyst note — reasoning, caveats or follow-up required…"
              className="w-full resize-none rounded-md border border-line-strong bg-white px-2.5 py-1.5 text-sm text-ink-900 placeholder:text-ink-400 focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-400/20"
            />
            <div className="mt-2 flex items-center gap-2">
              <Button variant="accent" size="md" onClick={() => decide('verified')} className={cn(record.status === 'verified' && 'ring-2 ring-accent-200')}>
                <Check /> Verify finding
              </Button>
              <Button size="md" onClick={() => decide('flagged')} className={cn(record.status === 'flagged' && 'border-signal-amber bg-[#FBF3E3] text-[#8A5D0A]')}>
                <Flag /> Flag for follow-up
              </Button>
              <Button size="md" variant="ghost" onClick={() => decide('rejected')} className={cn('text-signal-rose hover:bg-[#FBEEF3] hover:text-[#9C3A5E]', record.status === 'rejected' && 'bg-[#FBEEF3]')}>
                <X /> Reject
              </Button>
              {record.status !== 'pending' && (
                <button onClick={() => decide('pending')} className="ml-1 text-xs text-ink-500 hover:text-ink-800">
                  Undo
                </button>
              )}
            </div>
          </div>
        </section>

        {/* Source document */}
        <section className="flex w-[44%] max-w-[640px] shrink-0 flex-col bg-white">
          <div className="flex items-center gap-1 overflow-x-auto border-b border-line px-3 pt-2">
            {citedSourceIds.map((sid) => {
              const s = sourceById.get(sid)
              const on = source?.id === sid
              const stance = finding.evidence.find((e) => e.excerptId.startsWith(sid + '-'))?.stance
              return (
                <button
                  key={sid}
                  onClick={() => setExcerptId(finding.evidence.find((e) => e.excerptId.startsWith(sid + '-'))?.excerptId)}
                  className={cn(
                    '-mb-px flex max-w-[180px] items-center gap-1.5 rounded-t-md border border-b-0 px-2.5 py-1.5 text-xs transition-colors',
                    on ? 'border-line bg-white font-medium text-ink-900' : 'border-transparent text-ink-500 hover:text-ink-800',
                  )}
                >
                  <span className={cn('size-1.5 shrink-0 rounded-full', stance === 'contradicts' ? 'bg-signal-rose' : stance === 'context' ? 'bg-ink-400' : 'bg-accent-500')} />
                  <span className="font-mono text-2xs">{sid}</span>
                  <span className="truncate">{s?.publisher}</span>
                </button>
              )
            })}
          </div>
          {source ? (
            <>
              <div className="flex items-start gap-3 border-b border-line-soft px-5 py-3">
                <SourceIcon type={source.type} className="size-8" />
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-semibold leading-snug text-ink-900">{source.title}</div>
                  <div className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
                    <span>{source.publisher}</span>
                    <span>{source.date}</span>
                    <span>{source.type}</span>
                    <span className="flex items-center gap-1">
                      Reliability <ReliabilityDots level={source.reliability} />
                    </span>
                  </div>
                </div>
                <Link to={`/sources?s=${source.id}`} className="rounded p-1 text-ink-400 hover:bg-canvas hover:text-ink-700" aria-label="Open source">
                  <ExternalLink className="size-3.5" />
                </Link>
              </div>
              <div ref={docRef} className="scroll-thin dot-grid min-h-0 flex-1 overflow-y-auto px-5 py-5">
                <article className="mx-auto max-w-[520px] rounded-md border border-line bg-white px-7 py-6 shadow-panel">
                  <div className="eyebrow mb-1">{source.publisher}</div>
                  <h3 className="font-serif text-[19px] font-semibold leading-snug text-ink-900">{source.title}</h3>
                  <div className="mt-1 text-xs text-ink-500">
                    {source.date}{source.pages ? ` · ${source.pages} pp` : ''} · {source.region}
                  </div>
                  <p className="mt-4 border-l-2 border-line-strong pl-3 font-serif text-[13.5px] italic leading-relaxed text-ink-600">{source.summary}</p>
                  <div className="mt-5 space-y-4">
                    {source.excerpts.map((ex) => {
                      const link = finding.evidence.find((e) => e.excerptId === ex.id)
                      const on = ex.id === excerptId
                      return (
                        <div key={ex.id} data-ex={ex.id}>
                          <div className="mb-1 flex items-center gap-2 text-2xs text-ink-400">
                            <span className="font-mono">{ex.location}</span>
                            <span className="h-px flex-1 bg-line-soft" />
                            {link && <Badge tone={link.stance === 'contradicts' ? 'rose' : link.stance === 'context' ? 'outline' : 'accent'}>{stanceStyle[link.stance].label}</Badge>}
                          </div>
                          <p
                            onClick={() => link && setExcerptId(ex.id)}
                            className={cn(
                              'rounded-md font-serif text-[14.5px] leading-[1.7] transition-colors',
                              on ? cn('-mx-2 px-2 py-1', stanceStyle[link?.stance ?? 'supports'].bg) : link ? 'cursor-pointer text-ink-800 hover:bg-canvas' : 'text-ink-500',
                            )}
                          >
                            {on ? <ExcerptText text={ex.text} highlight={ex.highlight} contra={link?.stance === 'contradicts'} /> : ex.text}
                          </p>
                        </div>
                      )
                    })}
                  </div>
                  <div className="mt-6 flex items-center gap-2 border-t border-line-soft pt-3 text-2xs text-ink-400">
                    <FileText className="size-3" />
                    {isLive ? (
                      <span>
                        Showing passages cited in this analysis. The full extracted text is in <Link to={`/sources?s=${source.id}`} className="text-accent-700 hover:underline">Source Intelligence</Link>.
                      </span>
                    ) : (
                      'Showing extracted passages only. Full-document view will be available once the ingestion backend is connected.'
                    )}
                  </div>
                </article>
              </div>
            </>
          ) : (
            <div className="flex flex-1 items-center justify-center text-sm text-ink-500">Select evidence to view its source.</div>
          )}
        </section>
      </div>
    </div>
  )
}
