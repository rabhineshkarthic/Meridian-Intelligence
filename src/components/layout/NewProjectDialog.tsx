import * as Dialog from '@radix-ui/react-dialog'
import { Loader2, X } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { shortDate, useWorkspace } from '@/state/workspace'
import { nameKey } from '@/components/shared/ProjectPicker'
import { Button, Input } from '@/components/ui/primitives'

/** Creates an empty live project, independent of the synthetic demonstration data. */
export function NewProjectDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const { createProject, backend, projects, setProjectId } = useWorkspace()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [client, setClient] = useState('')
  const [objective, setObjective] = useState('')
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [separate, setSeparate] = useState(false)
  // A name already in use: offer the existing project, and create a separate one only on explicit confirmation.
  const twins = name.trim().length >= 2 ? projects.filter((p) => p.mode === 'live' && nameKey(p.name) === nameKey(name)) : []

  const submit = async () => {
    setBusy(true)
    try {
      await createProject({ name: name.trim(), client: client.trim(), objective: objective.trim(), question: question.trim() || undefined, allowDuplicateName: twins.length > 0 && separate })
      onOpenChange(false)
      setName('')
      setClient('')
      setObjective('')
      setQuestion('')
      setSeparate(false)
      navigate('/sources')
    } catch {
      /* surfaced as a notice */
    } finally {
      setBusy(false)
    }
  }

  const field = 'mt-1.5 w-full rounded-md border border-line-strong bg-white px-2.5 py-1.5 text-sm text-ink-900 placeholder:text-ink-400 focus:border-accent-400 focus:outline-none focus:ring-2 focus:ring-accent-400/20'
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-navy-950/40 backdrop-blur-[2px] animate-fade-in" />
        <Dialog.Content className="fixed left-1/2 top-[12vh] z-50 w-[min(560px,calc(100vw-32px))] -translate-x-1/2 rounded-xl border border-line bg-white shadow-pop animate-fade-in">
          <div className="flex items-start justify-between border-b border-line-soft px-5 py-4">
            <div>
              <Dialog.Title className="text-base font-semibold text-ink-900">New research project</Dialog.Title>
              <Dialog.Description className="mt-0.5 text-sm text-ink-500">Starts empty. Upload your own documents and run a live analysis.</Dialog.Description>
            </div>
            <Dialog.Close className="rounded p-1 text-ink-400 hover:bg-canvas hover:text-ink-700" aria-label="Close">
              <X className="size-4" />
            </Dialog.Close>
          </div>
          <div className="space-y-3.5 px-5 py-4">
            {backend.online === false && <p className="rounded-md bg-[#FBEEF3] p-2.5 text-xs text-[#9C3A5E]">The backend is not running, so projects cannot be created.</p>}
            <label className="block">
              <span className="eyebrow">Project name</span>
              <Input autoFocus value={name} onChange={(e) => {
                  setName(e.target.value)
                  setSeparate(false)
                }} placeholder="e.g. Nordic heat pump competition" className="mt-1.5" />
            </label>
            {twins.length > 0 && (
              <div className="rounded-md border border-[#F0DDB4] bg-[#FBF3E3] p-2.5 text-xs text-[#8A5D0A]" data-duplicate-warning>
                <p>A project with this name already exists. Open it instead to add documents and analyses to it:</p>
                <ul className="mt-1 space-y-0.5">
                  {twins.map((p) => (
                    <li key={p.id}>
                      <button
                        type="button"
                        className="font-medium underline"
                        onClick={() => {
                          setProjectId(p.id)
                          onOpenChange(false)
                        }}
                      >
                        {p.code} · created {p.createdAt ? shortDate(p.createdAt) : '—'} · {p.analyses ?? 0} analyses
                      </button>
                    </li>
                  ))}
                </ul>
                <label className="mt-1.5 flex items-start gap-2 text-ink-700">
                  <input type="checkbox" className="mt-0.5 accent-[#14917F]" checked={separate} onChange={(e) => setSeparate(e.target.checked)} />
                  I want a separate new project with the same name.
                </label>
              </div>
            )}
            <label className="block">
              <span className="eyebrow">Client (optional)</span>
              <Input value={client} onChange={(e) => setClient(e.target.value)} placeholder="Who the brief is for" className="mt-1.5" />
            </label>
            <label className="block">
              <span className="eyebrow">Objective (optional)</span>
              <textarea value={objective} onChange={(e) => setObjective(e.target.value)} rows={2} className={field} placeholder="What decision will this intelligence support?" />
            </label>
            <label className="block">
              <span className="eyebrow">Strategic research question</span>
              <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} className={field} placeholder="e.g. How is competition changing, and what should our client do about it?" />
            </label>
          </div>
          <div className="flex justify-end gap-2 border-t border-line-soft px-5 py-3">
            <Dialog.Close asChild>
              <Button variant="ghost">Cancel</Button>
            </Dialog.Close>
            <Button variant="primary" disabled={busy || name.trim().length < 2 || backend.online === false || (twins.length > 0 && !separate)} onClick={submit}>
              {busy && <Loader2 className="animate-spin" />} Create project
            </Button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
