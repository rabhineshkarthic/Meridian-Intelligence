// Searchable project selector: choose an existing project (its ID decides where an analysis is saved) or, where allowed,
// create a new one. Projects that share a name are told apart by code, creation date, creator and ID, and a new
// project with an existing name needs explicit confirmation: a name is never treated as a project's identity.
import { AlertTriangle, Check, ChevronDown, FolderOpen, Plus, Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { cn } from '@/lib/utils'
import { shortDate, useWorkspace, type ProjectEntry } from '@/state/workspace'

export type ProjectChoice = { kind: 'existing'; id: string } | { kind: 'new'; name: string; confirmedDuplicate: boolean }

/** Comparison form of a project name, as the server's (case, spacing and dash style ignored). */
export const nameKey = (s: string) =>
  s.normalize('NFKC').toLowerCase().replace(/[‐-―−-]/g, '-').replace(/\s+/g, ' ').trim()

/** The new project can be created: a name, and confirmation when another project already has it. */
export function choiceReady(choice: ProjectChoice | null, projects: ProjectEntry[]) {
  if (!choice) return false
  if (choice.kind === 'existing') return projects.some((p) => p.id === choice.id)
  const n = choice.name.trim()
  return n.length >= 2 && (choice.confirmedDuplicate || !projects.some((p) => nameKey(p.name) === nameKey(n)))
}

export function ProjectPicker({
  value,
  onChange,
  allowCreate = true,
  disabled,
  placeholder = 'Search projects or type a new name',
  selectedNote = 'Existing project · new analyses are saved here',
}: {
  value: ProjectChoice | null
  onChange: (c: ProjectChoice | null) => void
  allowCreate?: boolean
  disabled?: boolean
  placeholder?: string
  selectedNote?: string
}) {
  const { projects: all } = useWorkspace()
  const projects = useMemo(() => all.filter((p) => p.mode === 'live'), [all])
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const box = useRef<HTMLDivElement>(null)

  const names = useMemo(() => {
    const m = new Map<string, number>()
    projects.forEach((p) => m.set(nameKey(p.name), (m.get(nameKey(p.name)) ?? 0) + 1))
    return m
  }, [projects])
  const q = nameKey(query)
  const shown = useMemo(
    () => projects.filter((p) => !q || nameKey(p.name).includes(q) || p.code.toLowerCase().includes(q) || p.id.toLowerCase().includes(q)),
    [projects, q],
  )
  const typed = query.trim()
  const offerNew = allowCreate && typed.length >= 2
  const options = shown.length + (offerNew ? 1 : 0)

  useEffect(() => {
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])
  useEffect(() => setActive(0), [q])

  const pick = (i: number) => {
    if (i < shown.length) onChange({ kind: 'existing', id: shown[i].id })
    else if (offerNew) onChange({ kind: 'new', name: typed, confirmedDuplicate: false })
    setQuery('')
    setOpen(false)
  }

  const selected = value?.kind === 'existing' ? projects.find((p) => p.id === value.id) ?? null : null
  const twinsOfNew = value?.kind === 'new' ? projects.filter((p) => nameKey(p.name) === nameKey(value.name)) : []

  return (
    <div className="space-y-2" data-project-picker>
      <div ref={box} className="relative">
        <div className={cn('flex items-center gap-2 rounded-lg border bg-white px-3', disabled ? 'border-paper-line bg-paper' : 'border-paper-line focus-within:border-accent-400 focus-within:ring-2 focus-within:ring-accent-400/20')}>
          <Search className="size-4 shrink-0 text-ink-400" />
          <input
            role="combobox"
            aria-expanded={open}
            aria-controls="project-options"
            aria-label="Project"
            data-project-search
            disabled={disabled}
            value={query}
            placeholder={value ? 'Change project…' : placeholder}
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              setQuery(e.target.value)
              setOpen(true)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Escape') return setOpen(false)
              if (!['ArrowDown', 'ArrowUp', 'Enter'].includes(e.key)) return
              e.preventDefault()
              if (e.key === 'ArrowDown') {
                setOpen(true)
                setActive((a) => Math.min(a + 1, options - 1))
              } else if (e.key === 'ArrowUp') setActive((a) => Math.max(a - 1, 0))
              else if (open && options) pick(active)
            }}
            className="h-10 min-w-0 flex-1 border-0 bg-transparent p-0 text-[16px] text-ink-900 shadow-none outline-none ring-0 placeholder:text-ink-400 focus:outline-none focus:ring-0 disabled:cursor-not-allowed sm:text-sm"
          />
          <ChevronDown className="size-4 shrink-0 text-ink-400" />
        </div>
        {open && !disabled && (
          <ul id="project-options" role="listbox" className="absolute left-0 right-0 z-30 mt-1 max-h-[320px] overflow-y-auto rounded-lg border border-line bg-white p-1 shadow-pop" data-project-options>
            {shown.length === 0 && !offerNew && (
              <li className="px-2.5 py-2 text-xs text-ink-500">{projects.length ? 'No project matches.' : 'No projects yet.'}{allowCreate ? ' Type a name to create one.' : ''}</li>
            )}
            {shown.map((p, i) => {
              const dup = (names.get(nameKey(p.name)) ?? 0) > 1
              return (
                <li
                  key={p.id}
                  role="option"
                  aria-selected={i === active}
                  data-project-option={p.id}
                  onMouseEnter={() => setActive(i)}
                  onMouseDown={(e) => {
                    e.preventDefault()
                    pick(i)
                  }}
                  className={cn('flex cursor-pointer items-start gap-2.5 rounded-md px-2.5 py-2', i === active && 'bg-canvas')}
                >
                  <FolderOpen className="mt-0.5 size-4 shrink-0 text-navy-500" />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-ink-900">{p.name}</span>
                    <ProjectFacts p={p} withId={dup} />
                    {dup && <span className="mt-0.5 block text-[11px] text-[#8A5D0A]">Another project has the same name: check the code and date.</span>}
                  </span>
                  {value?.kind === 'existing' && value.id === p.id && <Check className="mt-1 size-3.5 text-accent-600" />}
                </li>
              )
            })}
            {offerNew && (
              <li
                role="option"
                aria-selected={active === shown.length}
                data-project-create
                onMouseEnter={() => setActive(shown.length)}
                onMouseDown={(e) => {
                  e.preventDefault()
                  pick(shown.length)
                }}
                className={cn('flex cursor-pointer items-center gap-2.5 rounded-md border-t border-line-soft px-2.5 py-2 text-sm', active === shown.length && 'bg-canvas')}
              >
                <Plus className="size-4 shrink-0 text-accent-600" />
                <span className="min-w-0 flex-1 truncate">
                  Create new project <span className="font-semibold text-ink-900">“{typed}”</span>
                </span>
              </li>
            )}
          </ul>
        )}
      </div>

      {selected && (
        <div className="rounded-lg border border-accent-300 bg-accent-50/50 px-3 py-2" data-project-selected={selected.id}>
          <div className="text-[10.5px] font-semibold uppercase tracking-wide text-accent-700">{selectedNote}</div>
          <div className="mt-0.5 text-sm font-semibold text-navy-900">{selected.name}</div>
          <ProjectFacts p={selected} withId />
          {(names.get(nameKey(selected.name)) ?? 0) > 1 && (
            <p className="mt-1 flex gap-1.5 text-[11px] text-[#8A5D0A]" data-duplicate-warning>
              <AlertTriangle className="mt-px size-3.5 shrink-0" /> {(names.get(nameKey(selected.name)) ?? 1) - 1} other project(s) share this name. They are separate projects; only this one ({selected.code}) is used.
            </p>
          )}
        </div>
      )}

      {value?.kind === 'new' && (
        <div className={cn('rounded-lg border px-3 py-2', twinsOfNew.length ? 'border-[#F0DDB4] bg-[#FBF3E3]' : 'border-paper-line bg-white')} data-project-new>
          <div className="text-[10.5px] font-semibold uppercase tracking-wide text-accent-700">New project · created when you continue</div>
          <div className="mt-0.5 text-sm font-semibold text-navy-900">{value.name}</div>
          {twinsOfNew.length > 0 && (
            <div className="mt-1 text-[11.5px] text-[#8A5D0A]" data-duplicate-warning>
              <p className="flex gap-1.5">
                <AlertTriangle className="mt-px size-3.5 shrink-0" />
                {twinsOfNew.length === 1 ? 'A project with this name already exists' : `${twinsOfNew.length} projects with this name already exist`}:{' '}
                {twinsOfNew.map((p) => `${p.code} (created ${p.createdAt ? shortDate(p.createdAt) : '—'})`).join(', ')}. To add this analysis to it, select it above instead.
              </p>
              <label className="mt-1.5 flex items-start gap-2 text-ink-700">
                <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={value.confirmedDuplicate} onChange={(e) => onChange({ ...value, confirmedDuplicate: e.target.checked })} data-confirm-duplicate />
                I want a separate new project with the same name.
              </label>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function ProjectFacts({ p, withId }: { p: ProjectEntry; withId?: boolean }) {
  return (
    <span className="block text-[11px] text-ink-500">
      <span className="font-mono">{p.code}</span>
      {p.createdAt && ` · created ${shortDate(p.createdAt)}, ${new Date(p.createdAt).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`}
      {p.createdBy && ` · by ${p.createdBy}`}
      {` · ${p.analyses ?? 0} ${p.analyses === 1 ? 'analysis' : 'analyses'} · ${p.sourceCount} documents`}
      {withId && <span className="font-mono"> · ID {p.id}</span>}
    </span>
  )
}
