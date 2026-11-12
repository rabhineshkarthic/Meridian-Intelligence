// Source Integration summary: extraction quality, and how much of the indexed text the viewed analysis actually sent to
// the AI and cited. Indexed, AI-processed and cited material are always shown as separate counts.
import { AlertTriangle } from 'lucide-react'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { coverageRows } from '@/components/charts/evidence'
import { HATCH, StackedBar } from './blocks'

export function SourceCoverageSummary({ onOpen }: { onOpen: (id: string) => void }) {
  const { project } = useWorkspace()
  const run = project.analysis?.run
  const rows = coverageRows(project)
  const indexed = rows.reduce((a, r) => a + r.indexed, 0)
  if (project.sources.length === 0 || indexed === 0) return null
  const inRun = rows.filter((r) => r.inRun)
  const sent = inRun.reduce((a, r) => a + (r.selected ?? 0), 0)
  const cited = inRun.reduce((a, r) => a + r.cited, 0)
  const words = project.sources.reduce((a, s) => a + (s.wordCount ?? 0), 0)
  const c = run?.coverage
  const wordsRead = !run ? 0 : c ? c.wordsSelected : inRun.reduce((a, r) => a + (r.source.wordCount ?? 0), 0)
  const pctRead = words ? Math.round((1000 * wordsRead) / words) / 10 : 0
  const n = (st: string) => project.sources.filter((s) => s.status === st).length
  const problems = project.sources.filter((s) => s.status === 'Partial' || s.status === 'Unreadable')

  const stages = [
    { key: 'indexed', label: 'Indexed passages', sub: 'extracted and searchable', n: indexed, color: '#D3D8E0' },
    { key: 'sent', label: 'Sent to the AI', sub: run ? `in ${run.label}${run.isMock ? ' (mock provider)' : ''}` : 'no analysis yet', n: sent, color: '#2BB3A3' },
    { key: 'cited', label: 'Cited passages', sub: 'distinct passages quoted by the analysis', n: cited, color: '#0C6156' },
  ]

  return (
    <div className="grid gap-5 border-b border-line-soft p-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]" data-coverage-summary>
      <div>
        <div className="text-[11.5px] font-medium text-ink-700">Extraction quality · {project.sources.length} documents</div>
        <StackedBar
          className="mt-2"
          label="Extraction quality"
          unit="documents"
          height={12}
          segments={[
            { key: 'full', label: 'Full text', n: n('Processed'), color: '#14917F' },
            { key: 'partial', label: 'Partial text', n: n('Partial'), color: '#B97E12' },
            { key: 'none', label: 'No readable text', n: n('Unreadable'), color: '#C2547A' },
            { key: 'other', label: 'Processing', n: project.sources.length - n('Processed') - n('Partial') - n('Unreadable'), color: HATCH },
          ].filter((s) => s.key !== 'other' || s.n > 0)}
        />
        {problems.length > 0 ? (
          <>
          <ul className="mt-3 flex flex-wrap gap-1.5" data-extraction-warnings>
            {problems.map((s) => {
              const pages = s.warnings?.map((w) => w.match(/(\d+) of (\d+) pages?/i)).find(Boolean)
              return (
                <li key={s.id}>
                  <button
                    type="button"
                    onClick={() => onOpen(s.id)}
                    title={s.warnings?.join(' ')}
                    className={cn('inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[11px]', s.status === 'Unreadable' ? 'border-[#F2D3DF] bg-[#FBEEF3] text-[#9C3A5E]' : 'border-[#F0DDB4] bg-[#FBF3E3] text-[#8A5D0A] hover:border-[#E2C88E]')}
                  >
                    <AlertTriangle className="size-3 shrink-0" aria-hidden />
                    <span className="font-mono font-semibold">{s.id}</span>
                    {s.status === 'Unreadable' ? 'no readable text' : pages ? `${pages[1]} of ${pages[2]} pages without text` : 'partly extracted'}
                  </button>
                </li>
              )
            })}
          </ul>
          <p className="mt-1.5 text-[11px] text-ink-500">Text on pages without extractable text (often scanned images) was never indexed, so the AI could not read it. Select a document for details.</p>
          </>
        ) : (
          <p className="mt-3 text-[11.5px] text-ink-500">Every document&rsquo;s text was fully extracted.</p>
        )}
        {words > 0 && (
          <p className="mt-3 text-[11.5px] text-ink-600">
            <span className="tnum font-semibold text-ink-900">{words.toLocaleString()}</span> extracted words in the project
            {run && (
              <>
                {' '}
                · <span className="tnum font-semibold text-ink-900">{pctRead}%</span> read by the AI in {run.label}
                {c?.mode === 'focused' ? ' (focused reading)' : ''}
              </>
            )}
          </p>
        )}
      </div>
      <div>
        <div className="text-[11.5px] font-medium text-ink-700">From indexed text to cited evidence · passages</div>
        <ul className="mt-2 space-y-2" data-coverage-funnel>
          {stages.map((s) => (
            <li key={s.key} className="grid grid-cols-[112px_minmax(0,1fr)_56px] items-center gap-2.5" data-stage={s.key}>
              <span className="text-[11.5px] leading-tight text-ink-800">
                {s.label}
                <span className="block text-[10.5px] text-ink-500">{s.sub}</span>
              </span>
              <span className="relative block h-4">
                <span className="absolute inset-0 rounded-r-[4px] bg-ink-900/[0.03]" />
                {s.n > 0 && <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `max(4px, ${(s.n / indexed) * 100}%)`, background: s.color }} />}
              </span>
              <span className="tnum text-right text-[12px] font-semibold text-ink-900">{s.n.toLocaleString()}</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
          {run
            ? `Indexed is not analysed: only passages sent to the AI were read. ${inRun.length} of ${rows.length} documents were part of ${run.label}.`
            : 'Nothing has been sent to the AI yet: indexed documents are not analysed until you confirm an analysis.'}
        </p>
      </div>
    </div>
  )
}
