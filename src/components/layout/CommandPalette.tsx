import * as Dialog from '@radix-ui/react-dialog'
import { ArrowRight, Building2, CornerDownLeft, FileText, Lightbulb, Navigation, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { cn } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Kbd } from '@/components/ui/primitives'

interface Item {
  id: string
  group: 'Navigate' | 'Findings' | 'Sources' | 'Companies'
  label: string
  hint?: string
  to: string
}

const pages: Item[] = [
  { id: 'nav-launch', group: 'Navigate', label: 'Research Launchpad · new analysis', to: '/' },
  { id: 'nav-src', group: 'Navigate', label: 'Source Integration', to: '/sources' },
  { id: 'nav-csa', group: 'Navigate', label: 'Cross-Source Analysis', to: '/analysis' },
  { id: 'nav-stress', group: 'Navigate', label: 'Evidence Stress Test', to: '/analysis/stress-test' },
  { id: 'nav-br', group: 'Navigate', label: 'Intelligence Brief', to: '/brief' },
  { id: 'nav-library', group: 'Navigate', label: 'Intelligence Library', to: '/library' },
  { id: 'nav-cc', group: 'Navigate', label: 'Command Center', to: '/command-center' },
  { id: 'nav-syn', group: 'Navigate', label: 'Intelligence Canvas', to: '/canvas' },
  { id: 'nav-cl', group: 'Navigate', label: 'Competitive Landscape', to: '/landscape' },
  { id: 'nav-ev', group: 'Navigate', label: 'Evidence Review', to: '/evidence' },
  { id: 'nav-si', group: 'Navigate', label: 'Source Intelligence', to: '/source-catalogue' },
  { id: 'nav-ws', group: 'Navigate', label: 'Research Workspace', to: '/workspace' },
  { id: 'nav-eval', group: 'Navigate', label: 'Evaluation', to: '/evaluation' },
]

const groupIcon = { Navigate: Navigation, Findings: Lightbulb, Sources: FileText, Companies: Building2 }

export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const { project } = useWorkspace()
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [active, setActive] = useState(0)
  const listRef = useRef<HTMLDivElement>(null)

  const items = useMemo<Item[]>(() => {
    const all: Item[] = [
      ...pages,
      ...project.findings.map((f) => ({ id: f.id, group: 'Findings' as const, label: f.title, hint: f.id, to: `/evidence?f=${f.id}` })),
      ...project.trends.map((t) => ({ id: t.id, group: 'Navigate' as const, label: `Trend: ${t.title}`, hint: t.id, to: '/canvas?view=trends' })),
      ...project.sources.map((s) => ({ id: s.id, group: 'Sources' as const, label: s.title, hint: s.publisher, to: `/sources?s=${s.id}` })),
      ...project.competitors.map((c) => ({ id: c.id, group: 'Companies' as const, label: c.name, hint: c.segment, to: `/landscape?c=${c.id}` })),
    ]
    const term = q.trim().toLowerCase()
    if (!term) return all.filter((i) => i.group === 'Navigate' || i.group === 'Findings').slice(0, 14)
    return all.filter((i) => `${i.label} ${i.hint ?? ''} ${i.id}`.toLowerCase().includes(term)).slice(0, 20)
  }, [q, project])

  useEffect(() => setActive(0), [q, open])
  useEffect(() => {
    if (!open) setQ('')
  }, [open])
  useEffect(() => {
    listRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [active])

  const go = (item?: Item) => {
    if (!item) return
    navigate(item.to)
    onOpenChange(false)
  }

  let lastGroup = ''
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-navy-950/40 backdrop-blur-[2px] animate-fade-in" />
        <Dialog.Content
          className="fixed left-1/2 top-[14vh] z-50 w-[620px] max-w-[calc(100vw-32px)] -translate-x-1/2 overflow-hidden rounded-xl border border-line bg-white shadow-pop animate-fade-in"
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault()
              setActive((a) => Math.min(a + 1, items.length - 1))
            } else if (e.key === 'ArrowUp') {
              e.preventDefault()
              setActive((a) => Math.max(a - 1, 0))
            } else if (e.key === 'Enter') {
              e.preventDefault()
              go(items[active])
            }
          }}
        >
          <Dialog.Title className="sr-only">Search</Dialog.Title>
          <Dialog.Description className="sr-only">Search pages, findings, sources and companies</Dialog.Description>
          <div className="flex items-center gap-2.5 border-b border-line px-4">
            <Search className="size-4 text-ink-400" />
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={`Search ${project.shortName} — findings, sources, companies…`}
              className="h-12 flex-1 bg-transparent text-[14px] text-ink-900 placeholder:text-ink-400 focus:outline-none"
            />
            <Kbd>esc</Kbd>
          </div>
          <div ref={listRef} className="scroll-thin max-h-[380px] overflow-y-auto p-1.5">
            {items.length === 0 && <div className="px-3 py-8 text-center text-sm text-ink-500">No results for “{q}”</div>}
            {items.map((item, idx) => {
              const header = item.group !== lastGroup ? item.group : null
              lastGroup = item.group
              const Icon = groupIcon[item.group]
              return (
                <div key={`${item.group}-${item.id}`}>
                  {header && <div className="eyebrow px-2.5 pb-1 pt-2.5">{header}</div>}
                  <button
                    data-idx={idx}
                    onMouseMove={() => setActive(idx)}
                    onClick={() => go(item)}
                    className={cn('flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left', idx === active ? 'bg-canvas' : '')}
                  >
                    <Icon className="size-3.5 shrink-0 text-ink-400" />
                    <span className="flex-1 truncate text-sm text-ink-800">{item.label}</span>
                    {item.hint && <span className="max-w-[160px] truncate text-xs text-ink-400">{item.hint}</span>}
                    {idx === active && <ArrowRight className="size-3.5 text-ink-400" />}
                  </button>
                </div>
              )
            })}
          </div>
          <div className="flex items-center gap-4 border-t border-line bg-canvas px-4 py-2 text-2xs text-ink-500">
            <span className="flex items-center gap-1">
              <Kbd>↑</Kbd>
              <Kbd>↓</Kbd> navigate
            </span>
            <span className="flex items-center gap-1">
              <Kbd>
                <CornerDownLeft className="size-2.5" />
              </Kbd>{' '}
              open
            </span>
            <span className="ml-auto">Scoped to {project.code}</span>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
