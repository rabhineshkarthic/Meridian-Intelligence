import * as Dropdown from '@radix-ui/react-dropdown-menu'
import {
  BookOpenCheck,
  Check,
  ChevronDown,
  ChevronsUpDown,
  GitCompareArrows,
  FileStack,
  FolderKanban,
  LayoutDashboard,
  Library,
  Lock,
  LogOut,
  Rocket,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  ScrollText,
  Settings,
  Timer,
  Waypoints,
  Swords,
  type LucideIcon, Combine } from 'lucide-react'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
import { cn, initials } from '@/lib/utils'
import { useWorkspace } from '@/state/workspace'
import { Tip } from '@/components/ui/primitives'
import { useState } from 'react'
import { NewProjectDialog } from './NewProjectDialog'
import { useAuth } from './AuthGate'

interface NavItem {
  to: string
  label: string
  icon: LucideIcon
  badge?: number
  badgeTone?: 'accent' | 'muted'
}

export function Logo({ collapsed }: { collapsed?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="relative inline-flex size-7 items-center justify-center rounded-[7px] bg-gradient-to-br from-navy-700 to-navy-850 ring-1 ring-white/10">
        <svg viewBox="0 0 32 32" className="size-5">
          <circle cx="16" cy="16" r="10.5" fill="none" stroke="#2BB3A3" strokeOpacity="0.45" strokeWidth="1.8" />
          <circle cx="16" cy="16" r="5.5" fill="none" stroke="#2BB3A3" strokeOpacity="0.7" strokeWidth="1.8" />
          <path d="M16 16 L23.4 8.6" stroke="#2BB3A3" strokeWidth="2.4" strokeLinecap="round" />
          <circle cx="20.6" cy="19.4" r="2" fill="#2BB3A3" />
        </svg>
      </span>
      {!collapsed && (
        <div className="leading-none">
          <div className="text-[13.5px] font-semibold tracking-[-0.01em] text-white">Meridian Intelligence</div>
          <div className="mt-0.5 text-[10px] font-medium uppercase tracking-[0.12em] text-navy-400">Decision support</div>
        </div>
      )}
    </div>
  )
}

function ProjectSwitcher({ collapsed }: { collapsed: boolean }) {
  const { projects, project, setProjectId, backend, readOnly } = useWorkspace()
  const [creating, setCreating] = useState(false)
  const groups = [
    { label: 'Live projects', items: projects.filter((p) => p.mode === 'live') },
    { label: 'Demonstration · synthetic data', items: projects.filter((p) => p.mode === 'synthetic') },
  ]
  return (
    <>
    <NewProjectDialog open={creating} onOpenChange={setCreating} />
    <Dropdown.Root>
      <Dropdown.Trigger asChild>
        <button
          className={cn(
            'group flex w-full items-center gap-2.5 rounded-md border border-white/[0.07] bg-white/[0.035] text-left transition-colors hover:bg-white/[0.06]',
            collapsed ? 'justify-center p-1.5' : 'px-2.5 py-2',
          )}
        >
          <span className="inline-flex size-6 shrink-0 items-center justify-center rounded bg-accent-500/15 font-mono text-[9.5px] font-semibold text-accent-400">
            {project.code.split('-')[0]}
          </span>
          {!collapsed && (
            <>
              <div className="min-w-0 flex-1">
                <div className="truncate text-[12.5px] font-medium text-white">{project.shortName}</div>
                <div className="flex items-center gap-1 truncate text-[10.5px] text-navy-400">
                  {readOnly ? (
                    <>
                      <Lock className="size-2.5 shrink-0" /> {project.analysis?.run?.label} · saved earlier · read-only
                    </>
                  ) : (
                    <>
                      {project.code} · {project.status}
                    </>
                  )}
                </div>
              </div>
              <ChevronsUpDown className="size-3.5 text-navy-400 group-hover:text-navy-300" />
            </>
          )}
        </button>
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content
          align="start"
          side={collapsed ? 'right' : 'bottom'}
          sideOffset={6}
          className="z-50 w-[300px] rounded-lg border border-line bg-white p-1 shadow-pop animate-fade-in"
        >
          {groups.map((g) => (
            <div key={g.label}>
          <div className="eyebrow px-2 pb-1 pt-1.5">{g.label}</div>
          {g.label === 'Live projects' && g.items.length === 0 && (
            <div className="px-2 pb-1.5 text-xs text-ink-400">{backend.online === false ? 'Backend offline' : 'None yet'}</div>
          )}
          {g.items.map((p) => (
            <Dropdown.Item
              key={p.id}
              onSelect={() => setProjectId(p.id)}
              className="flex cursor-pointer items-start gap-2.5 rounded-md px-2 py-2 outline-none data-[highlighted]:bg-canvas"
            >
              <span className="mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded bg-navy-900 font-mono text-[9.5px] font-semibold text-accent-400">
                {p.code.split('-')[0]}
              </span>
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium text-ink-900">{p.name}</div>
                <div className="text-xs text-ink-500">{p.detail}</div>
              </div>
              {p.id === project.id && <Check className="mt-1 size-3.5 text-accent-500" />}
            </Dropdown.Item>
          ))}
            </div>
          ))}
          <Dropdown.Separator className="my-1 h-px bg-line" />
          <Dropdown.Item
            disabled={backend.online === false || !!backend.config?.demoMode}
            onSelect={() => setCreating(true)}
            className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm text-ink-800 outline-none data-[disabled]:cursor-default data-[disabled]:text-ink-400 data-[highlighted]:bg-canvas"
          >
            <Plus className="size-3.5" /> New project
            {backend.online === false && <span className="ml-auto text-2xs">Backend offline</span>}
            {backend.config?.demoMode && <span className="ml-auto text-2xs">Disabled in demo</span>}
          </Dropdown.Item>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
    </>
  )
}

function MaybeTip({ show, content, children }: { show: boolean; content: string; children: React.ReactElement }) {
  return show ? (
    <Tip content={content} side="right">
      {children}
    </Tip>
  ) : (
    children
  )
}

export function Sidebar({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  const { project, verification, activeRun } = useWorkspace()
  const { auth, signOut } = useAuth()
  const friend = auth.mode === 'friends' ? auth.user : null
  const pending = project.findings.filter((f) => verification(f.id).status === 'pending').length
  const run = project.analysis?.run
  const processing = project.sources.filter((s) => s.status === 'Processing' || s.status === 'Queued' || s.status === 'Unreadable').length

  const navigate = useNavigate()
  const { pathname } = useLocation()
  const tools: NavItem[] = [
    { to: '/command-center', label: 'Command Center', icon: LayoutDashboard },
    { to: '/canvas', label: 'Intelligence Canvas', icon: Waypoints },
    { to: '/landscape', label: 'Competitive Landscape', icon: Swords },
    { to: '/evidence', label: 'Evidence Review', icon: BookOpenCheck, badge: pending || undefined, badgeTone: 'muted' },
    { to: '/source-catalogue', label: 'Source Intelligence', icon: FileStack, badge: processing || undefined, badgeTone: 'muted' },
    { to: '/workspace', label: 'Research Workspace', icon: FolderKanban },
    { to: '/evaluation', label: 'Evaluation', icon: Timer },
  ]
  const [toolsOpen, setToolsOpen] = useState(() => tools.some((t) => pathname.startsWith(t.to)))
  const groups: { label: string; items: NavItem[]; dossier?: boolean; collapsible?: boolean }[] = [
    {
      label: 'Studio',
      items: [{ to: '/', label: 'Research Launchpad', icon: Rocket }],
    },
    {
      label: 'Research',
      dossier: true,
      items: [
        { to: '/sources', label: 'Source Integration', icon: FileStack },
        { to: '/analysis', label: 'Cross-Source Analysis', icon: GitCompareArrows },
        { to: '/brief', label: 'Intelligence Brief', icon: ScrollText },
        { to: '/combine', label: 'Combine Analyses', icon: Combine },
        { to: '/library', label: 'Intelligence Library', icon: Library },
      ],
    },
    { label: 'Additional tools', items: tools, collapsible: true },
  ]

  return (
    <aside
      className={cn(
        'no-print relative flex h-full shrink-0 flex-col bg-navy-900 text-navy-300 transition-[width] duration-200',
        collapsed ? 'w-[60px]' : 'w-[244px]',
      )}
    >
      <div className={cn('flex h-[52px] items-center', collapsed ? 'justify-center' : 'justify-between px-4')}>
        <Logo collapsed={collapsed} />
        {!collapsed && (
          <button onClick={onToggle} className="rounded p-1 text-navy-400 hover:bg-white/5 hover:text-white" aria-label="Collapse sidebar">
            <PanelLeftClose className="size-4" />
          </button>
        )}
      </div>

      <div className={cn('pb-2', collapsed ? 'px-2' : 'px-3')}>
        <MaybeTip show={collapsed} content="New analysis">
          <button
            onClick={() => navigate('/', { state: { fresh: Date.now() } })}
            className={cn(
              'flex h-9 w-full items-center gap-2 rounded-md bg-accent-500 text-[13px] font-semibold text-white shadow-sm transition-colors hover:bg-accent-400',
              collapsed ? 'justify-center' : 'px-3',
            )}
            aria-label="New analysis"
          >
            <Plus className="size-4" />
            {!collapsed && 'New analysis'}
          </button>
        </MaybeTip>
      </div>

      {activeRun && !collapsed && !pathname.startsWith('/run') && (
        <NavLink to={`/run/${activeRun.id}`} className="mx-3 mb-1 flex items-center gap-2 rounded-md border border-white/10 px-2.5 py-1.5 text-[12px] text-navy-300 hover:bg-white/5 hover:text-white" data-run-indicator>
          <span className="size-1.5 shrink-0 rounded-full bg-accent-400 motion-safe:animate-pulse-dot" aria-hidden />
          <span className="min-w-0 flex-1 truncate">
            {activeRun.label} · {activeRun.status === 'queued' ? 'Queued' : activeRun.stage}
          </span>
          <span className="shrink-0 font-medium text-accent-400">View</span>
        </NavLink>
      )}
      <nav className="scroll-dark flex-1 space-y-4 overflow-y-auto px-2 pt-2">
        {groups.map((g) => (
          <div key={g.label}>
            {!collapsed &&
              (g.collapsible ? (
                <button
                  onClick={() => setToolsOpen((v) => !v)}
                  aria-expanded={toolsOpen}
                  className="mb-1 flex w-full items-center gap-1 px-2.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-navy-500 hover:text-navy-300"
                >
                  {g.label}
                  <ChevronDown className={cn('size-3 transition-transform', toolsOpen && 'rotate-180')} />
                </button>
              ) : (
                <div className="mb-1 px-2.5 text-[10px] font-semibold uppercase tracking-[0.12em] text-navy-500">{g.label}</div>
              ))}
            {g.dossier && (
              <div className={cn('mb-1.5', collapsed ? 'px-0' : 'px-1')}>
                <ProjectSwitcher collapsed={collapsed} />
              </div>
            )}
            {(!g.collapsible || toolsOpen || collapsed) && (
            <ul className="space-y-px" data-testid={g.collapsible ? 'additional-tools' : undefined}>
              {g.items.map((item) => {
                const link = (
                  <NavLink
                    to={item.to}
                    end={item.to === '/'}
                    className={({ isActive }) =>
                      cn(
                        'group relative flex h-8 items-center gap-2.5 rounded-md text-[13px] font-medium transition-colors',
                        collapsed ? 'justify-center' : 'px-2.5',
                        isActive ? 'bg-white/[0.08] text-white' : 'text-navy-300 hover:bg-white/[0.04] hover:text-white',
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && <span className="absolute -left-2 top-1.5 bottom-1.5 w-[3px] rounded-r bg-accent-400" />}
                        <item.icon className={cn('size-4 shrink-0', isActive ? 'text-accent-400' : 'text-navy-400 group-hover:text-navy-300')} />
                        {!collapsed && <span className="flex-1 truncate">{item.label}</span>}
                        {!collapsed && item.badge !== undefined && (
                          <span
                            className={cn(
                              'tnum rounded px-1.5 text-[10.5px] font-semibold leading-[17px]',
                              item.badgeTone === 'accent' ? 'bg-accent-500/20 text-accent-400' : 'bg-white/[0.07] text-navy-300',
                            )}
                          >
                            {item.badge}
                          </span>
                        )}
                        {collapsed && item.badge !== undefined && <span className="absolute right-2 top-1.5 size-1.5 rounded-full bg-accent-400" />}
                      </>
                    )}
                  </NavLink>
                )
                return (
                  <li key={item.to}>
                    {collapsed ? (
                      <Tip content={item.label} side="right">
                        {link}
                      </Tip>
                    ) : (
                      link
                    )}
                  </li>
                )
              })}
            </ul>
            )}
          </div>
        ))}
      </nav>

      <div className={cn('border-t border-white/[0.06] p-3', collapsed && 'px-2')}>
        {!collapsed && (
          <div className="mb-3 rounded-md border border-white/[0.06] bg-white/[0.025] p-2.5">
            {project.mode === 'live' ? (
              <>
                <div className="flex items-center justify-between text-[10.5px]">
                  <span className="font-medium text-navy-300">Documents analysed</span>
                  <span className="tnum font-semibold text-white">
                    {run ? run.sourceIds.length : 0} of {project.sources.length}
                  </span>
                </div>
                <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-white/[0.07]">
                  <div className="h-full rounded-full bg-accent-400" style={{ width: `${project.sources.length ? ((run?.sourceIds.length ?? 0) / project.sources.length) * 100 : 0}%` }} />
                </div>
                <div className="mt-1.5 text-[10.5px] text-navy-400">
                  {run ? `${run.label} · ${new Date(run.completedAt ?? run.startedAt).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}` : 'Not analysed yet'}
                </div>
              </>
            ) : (
              <>
                <div className="flex items-center justify-between text-[10.5px]">
                  <span className="font-medium text-navy-300">Synthesis coverage</span>
                  <span className="tnum font-semibold text-white">{project.synthesisRun.coverage}%</span>
                </div>
                <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-white/[0.07]">
                  <div className="h-full rounded-full bg-accent-400" style={{ width: `${project.synthesisRun.coverage}%` }} />
                </div>
                <div className="mt-1.5 text-[10.5px] text-navy-400">Demonstration project</div>
              </>
            )}
          </div>
        )}
        <div className={cn('flex items-center gap-2.5', collapsed && 'flex-col')}>
          <span className="inline-flex size-7 items-center justify-center rounded-full bg-navy-700 text-[10.5px] font-semibold text-white ring-1 ring-white/10">
            {initials(project.owner)}
          </span>
          {!collapsed && (
            <div className="min-w-0 flex-1 leading-tight">
              {friend ? (
                <>
                  <div className="truncate text-[12.5px] font-medium text-white">{friend.name || friend.email}</div>
                  <div className="truncate text-[10.5px] text-navy-400">{friend.isAdmin ? 'Workspace administrator' : friend.team ? 'Team member' : friend.email}</div>
                </>
              ) : (
                <>
                  <div className="truncate text-[12.5px] font-medium text-white">A. Karthic</div>
                  <div className="truncate text-[10.5px] text-navy-400">SKEMA · MI Analyst</div>
                </>
              )}
            </div>
          )}
          {collapsed && friend && (
            <Tip content="Sign out" side="right">
              <button onClick={signOut} className="rounded p-1.5 text-navy-400 hover:bg-white/5 hover:text-white" aria-label="Sign out">
                <LogOut className="size-4" />
              </button>
            </Tip>
          )}
          {collapsed ? (
            <button onClick={onToggle} className="rounded p-1 text-navy-400 hover:bg-white/5 hover:text-white" aria-label="Expand sidebar">
              <PanelLeftOpen className="size-4" />
            </button>
          ) : friend ? (
            <Tip content="Sign out">
              <button onClick={signOut} className="rounded p-1 text-navy-400 hover:bg-white/5 hover:text-white" aria-label="Sign out">
                <LogOut className="size-4" />
              </button>
            </Tip>
          ) : (
            <button className="rounded p-1 text-navy-400 hover:bg-white/5 hover:text-white" aria-label="Settings">
              <Settings className="size-4" />
            </button>
          )}
        </div>
      </div>
    </aside>
  )
}
