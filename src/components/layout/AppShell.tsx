import { ChevronRight, Lock, Search } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useWorkspace } from '@/state/workspace'
import { Kbd, TooltipProvider } from '@/components/ui/primitives'
import { ProvenanceTag } from '@/components/shared/intel'
import { DemoBanner, NoticeToast } from '@/components/shared/live'
import { CommandPalette } from './CommandPalette'
import { Sidebar } from './Sidebar'
import { RecoverableRunBanner } from '@/components/visual/workflow'

const titles: Record<string, string> = {
  '/': 'Research Launchpad',
  '/sources': 'Source Integration',
  '/analysis': 'Cross-Source Analysis',
  '/analysis/stress-test': 'Evidence Stress Test',
  '/brief': 'Intelligence Brief',
  '/library': 'Intelligence Library',
  '/command-center': 'Command Center',
  '/canvas': 'Intelligence Canvas',
  '/landscape': 'Competitive Landscape',
  '/evidence': 'Evidence Review',
  '/source-catalogue': 'Source Intelligence',
  '/workspace': 'Research Workspace',
  '/evaluation': 'Evaluation',
}

export function AppShell() {
  const { project, readOnly, backend } = useWorkspace()
  const location = useLocation()
  const studio = location.pathname === '/' || location.pathname === '/library'
  // Phones start with the compact icon rail so the page keeps most of the screen.
  const [collapsed, setCollapsed] = useState(() => typeof window !== 'undefined' && window.innerWidth < 768)
  const [paletteOpen, setPaletteOpen] = useState(false)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((v) => !v)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    document.getElementById('main-scroll')?.scrollTo({ top: 0 })
  }, [location.pathname])

  return (
    <TooltipProvider delayDuration={250}>
      <div className="print-shell flex h-screen overflow-hidden">
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="no-print flex h-[52px] shrink-0 items-center gap-4 border-b border-line bg-white px-6">
            <nav className="flex min-w-0 items-center gap-1.5 text-sm">
              <span className="truncate text-ink-500">{studio ? 'Meridian Intelligence Studio' : project.shortName}</span>
              {!studio && readOnly && <span className="hidden shrink-0 font-mono text-2xs text-ink-400 sm:inline">{project.analysis?.run?.label}</span>}
              <ChevronRight className="size-3.5 shrink-0 text-ink-300" />
              <span className="truncate font-medium text-ink-900">{titles[location.pathname] ?? (location.pathname.startsWith('/run') ? 'Analysis' : '')}</span>
            </nav>
            <div className="flex-1" />
            <button
              onClick={() => setPaletteOpen(true)}
              className="hidden h-8 w-[300px] items-center gap-2 rounded-md border border-line bg-canvas px-2.5 text-sm text-ink-400 transition-colors hover:border-line-strong hover:bg-white md:flex"
            >
              <Search className="size-3.5" />
              <span className="flex-1 text-left">Search intelligence…</span>
              <Kbd>⌘K</Kbd>
            </button>
            {!studio && <ProvenanceTag />}
          </header>
          <DemoBanner />
          {backend.config?.sandbox && (
            <div className="no-print border-b border-[#F0DDB4] bg-[#FBF3E3] px-6 py-1.5 text-xs text-[#8A5D0A]" role="status">
              <strong className="font-semibold">Development sandbox</strong> · offline simulator only, no paid AI requests. Real team research lives in the shared team workspace.
            </div>
          )}
          {!studio && readOnly && <HistoricalBanner />}
          {!location.pathname.startsWith('/run') && <RecoverableRunBanner />}
          <main id="main-scroll" className="scroll-thin min-h-0 flex-1 overflow-y-auto">
            <Outlet />
          </main>
        </div>
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <NoticeToast />
    </TooltipProvider>
  )
}

/** Shown on Intelligence Workspace pages while an earlier saved analysis is open. */
function HistoricalBanner() {
  const { project, openDossier } = useWorkspace()
  const navigate = useNavigate()
  const run = project.analysis?.run
  const latest = project.analysis?.latestRun
  const when = run?.completedAt ? new Date(run.completedAt).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
  return (
    <div className="no-print flex flex-wrap items-center gap-x-3 gap-y-1.5 border-b border-paper-line bg-paper px-6 py-2 text-xs text-ink-700" role="status">
      <Lock className="size-3.5 shrink-0 text-paper-ink" />
      <span className="min-w-0 flex-1">
        <strong className="font-semibold text-navy-900">Saved dossier {run?.label}</strong>
        {when && ` · ${when}`} · read-only. You are viewing this analysis exactly as it was saved, with its own review decisions.
      </span>
      <button onClick={() => navigate('/library')} className="font-medium text-ink-600 hover:text-ink-900 hover:underline">
        Library
      </button>
      <button onClick={() => openDossier(project.id, null)} className="rounded-md border border-navy-900 px-2.5 py-1 font-medium text-navy-900 hover:bg-navy-900 hover:text-white">
        Open latest analysis{latest?.status === 'completed' ? ` (${latest.label})` : ''}
      </button>
    </div>
  )
}
