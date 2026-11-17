import { Link2, Loader2, MailCheck } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, setCsrfToken, type AuthState, type PendingSignIn } from '@/lib/api'
import { Button } from '@/components/ui/primitives'

const LOCAL: AuthState = { mode: 'local', authenticated: true, user: null }
const AuthContext = createContext<{ auth: AuthState; signOut: () => void }>({ auth: LOCAL, signOut: () => undefined })

export const useAuth = () => useContext(AuthContext)

// Set by the backend when a personal link (/i/<code>) could not sign the visitor in. The code itself is never in it.
const LINK_ERRORS: Record<string, string> = {
  invalid: 'It may have expired or been replaced. Ask the person who invited you to send you a new link.',
  busy: 'Too many sign-in attempts just now. Wait a minute, then tap your link again.',
}

function takeLinkError(): string | null {
  const params = new URLSearchParams(window.location.search)
  const reason = params.get('signin')
  if (!reason) return null
  params.delete('signin')
  const rest = params.toString()
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''))
  return LINK_ERRORS[reason] ?? LINK_ERRORS.invalid
}
const linkError = takeLinkError() // read once at load (React may run state initialisers twice)

/** Friends mode: nothing loads until the backend confirms a signed-in session. Other modes pass straight through. */
export function AuthGate({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<AuthState | null>(null)
  const [error, setError] = useState<string | null>(linkError)
  const [accessExpired, setAccessExpired] = useState(false)
  // A session that ended while Meridian Intelligence was open (inactivity, 24-hour limit or sign-out elsewhere).
  const [ended, setEnded] = useState(false)

  const accept = (s: AuthState) => {
    setCsrfToken(s.csrf ?? null)
    setAuth(s)
  }

  const redeem = useCallback(async (code: string) => {
    setError(null)
    try {
      accept(await api.redeem(code))
    } catch (e) {
      if (e instanceof ApiError && e.accessExpired) return setAccessExpired(true)
      setError(e instanceof ApiError && e.status === 401 ? LINK_ERRORS.invalid : e instanceof Error ? e.message : String(e))
      setAuth({ mode: 'friends', authenticated: false, user: null })
    }
  }, [])

  useEffect(() => {
    // Personal links are /i/<code> and are handled by the backend before this page loads. Older #invite= links
    // still work once the visitor has passed the tunnel's email check (which drops the fragment on a first visit).
    const fromHash = () => {
      const m = window.location.hash.match(/invite=([\w-]+)/)
      if (!m) return false
      window.history.replaceState(null, '', window.location.pathname + window.location.search)
      redeem(m[1])
      return true
    }
    if (!fromHash())
      api
        .authMe()
        .then(accept)
        .catch((e) => (e instanceof ApiError && e.accessExpired ? setAccessExpired(true) : accept(LOCAL))) // older or unreachable backend: the workspace reports it
    window.addEventListener('hashchange', fromHash) // link pasted into an already-open tab
    return () => window.removeEventListener('hashchange', fromHash)
  }, [redeem])

  useEffect(() => {
    const onSignedOut = () => {
      setCsrfToken(null)
      setAuth((a) => (a?.mode === 'friends' ? { mode: 'friends', authenticated: false, user: null, signIn: a.signIn, pending: null } : a))
      setEnded(true)
    }
    const onAccessExpired = () => setAccessExpired(true)
    window.addEventListener('meridian:signed-out', onSignedOut)
    window.addEventListener('meridian:access-expired', onAccessExpired)
    return () => {
      window.removeEventListener('meridian:signed-out', onSignedOut)
      window.removeEventListener('meridian:access-expired', onAccessExpired)
    }
  }, [])

  const signOut = useCallback(() => {
    api
      .logout()
      .then(() => {
        setCsrfToken(null)
        setAuth({ mode: 'friends', authenticated: false, user: null })
      })
      .catch((e) => {
        if (e instanceof ApiError && e.accessExpired) return // the "confirm your email" screen is already showing
        setCsrfToken(null)
        setAuth({ mode: 'friends', authenticated: false, user: null })
      })
  }, [])

  if (accessExpired) return <ConfirmEmailAgain />
  if (!auth)
    return (
      <div className="flex h-screen items-center justify-center bg-canvas text-ink-400">
        <Loader2 className="size-5 animate-spin" />
      </div>
    )
  if (auth.mode === 'friends' && !auth.authenticated && auth.pending)
    return (
      <EmailCode
        pending={auth.pending}
        onPending={(pending) => setAuth((a) => (a ? { ...a, pending } : a))}
        onSignedIn={(s) => {
          setEnded(false)
          accept(s)
        }}
        onRestart={() => setAuth((a) => (a ? { ...a, pending: null } : a))}
      />
    )
  if (auth.mode === 'friends' && !auth.authenticated) return <SignIn error={error} email={auth.signIn === 'email'} ended={ended} />
  return <AuthContext.Provider value={{ auth, signOut }}>{children}</AuthContext.Provider>
}

function Card({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-[100dvh] items-center justify-center bg-navy-950 px-4 py-8">
      <div className="w-full max-w-[420px] rounded-xl border border-line bg-white p-6 shadow-xl">
        <div className="mb-5">
          <div className="text-[15px] font-semibold text-ink-900">Meridian Intelligence</div>
          <div className="text-xs text-ink-500">Invite-only access</div>
        </div>
        {children}
      </div>
    </div>
  )
}

/** The tunnel's email check expired (after a few hours, or when sharing restarted). Reloading goes through it again. */
function ConfirmEmailAgain() {
  return (
    <Card>
      <div className="flex items-start gap-3">
        <MailCheck className="mt-0.5 size-5 shrink-0 text-accent-600" />
        <div>
          <div className="text-sm font-semibold text-ink-900">Please confirm your email again</div>
          <p className="mt-1 text-sm leading-relaxed text-ink-600">
            For your security, Meridian Intelligence asks you to confirm your email every few hours. Your projects and analyses are safe.
          </p>
        </div>
      </div>
      <Button variant="primary" className="mt-5 h-11 w-full text-sm" onClick={() => window.location.reload()}>
        Confirm my email
      </Button>
      <p className="mt-4 text-xs leading-relaxed text-ink-500">
        You'll get a new 6-digit code by email, and Meridian Intelligence opens again where you left off.
      </p>
    </Card>
  )
}

/** Shown only when a friend opens Meridian Intelligence without a valid session. Sign-in itself happens by opening the personal link. */
function SignIn({ error, email, ended }: { error: string | null; email?: boolean; ended?: boolean }) {
  return (
    <Card>
      <div className="flex items-start gap-3">
        <Link2 className="mt-0.5 size-5 shrink-0 text-accent-600" />
        <div>
          <div className="text-sm font-semibold text-ink-900">
            {error ? 'This link no longer works' : ended ? 'Your session has ended' : 'Open your personal link to sign in'}
          </div>
          <p className="mt-1 text-sm leading-relaxed text-ink-600">
            {error ??
              (email
                ? `${ended ? 'For your security, sessions end after 8 hours without use or 24 hours in total. ' : ''}Open the personal Meridian Intelligence link you received. Meridian Intelligence then emails you a 6-digit code to confirm it's you.`
                : 'Tap the Meridian Intelligence link you received on WhatsApp (or by message). It signs you in automatically, with nothing to type.')}
          </p>
        </div>
      </div>
      <p className="mt-5 text-xs leading-relaxed text-ink-500">
        Meridian Intelligence is your team's shared research workspace: every invited member sees the same projects, documents and analyses. Each
        member can run up to five AI analyses with Claude Haiku 5.5.
      </p>
    </Card>
  )
}

/** Email sign-in: the code is emailed to the address registered for this personal link, then entered here once. */
function EmailCode({
  pending,
  onPending,
  onSignedIn,
  onRestart,
}: {
  pending: PendingSignIn
  onPending: (p: PendingSignIn) => void
  onSignedIn: (s: AuthState) => void
  onRestart: () => void
}) {
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<{ tone: 'error' | 'info'; text: string } | null>(null)
  const [wait, setWait] = useState(pending.resendInSeconds)
  const asked = useRef(false)

  useEffect(() => setWait(pending.resendInSeconds), [pending.resendInSeconds])
  useEffect(() => {
    if (wait <= 0) return
    const t = window.setTimeout(() => setWait((w) => w - 1), 1000)
    return () => window.clearTimeout(t)
  }, [wait])

  const send = useCallback(async () => {
    setBusy(true)
    setMessage(null)
    try {
      const r = await api.sendCode()
      onPending(r.pending)
      setCode('')
      setMessage({ tone: 'info', text: `We sent a 6-digit code to ${r.pending.email}. It expires in 10 minutes.` })
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return onRestart()
      setMessage({ tone: 'error', text: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusy(false)
    }
  }, [onPending, onRestart])

  // The page (not the link) asks for the first code, so link previews and scanners never trigger an email.
  useEffect(() => {
    if (pending.codeSent || asked.current) return
    asked.current = true
    send()
  }, [pending.codeSent, send])

  const verify = async (value: string) => {
    if (busy || !/^\d{6}$/.test(value)) return
    setBusy(true)
    setMessage(null)
    try {
      onSignedIn(await api.verifyCode(value))
    } catch (e) {
      setCode('')
      if (e instanceof ApiError && e.status === 410) onPending({ ...pending, codeSent: false, resendInSeconds: 0 })
      if (e instanceof ApiError && e.status === 401 && /expired\. Open/.test(e.message)) return onRestart()
      setMessage({ tone: 'error', text: e instanceof Error ? e.message : String(e) })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <div className="flex items-start gap-3">
        <MailCheck className="mt-0.5 size-5 shrink-0 text-accent-600" />
        <div>
          <div className="text-sm font-semibold text-ink-900">Check your email</div>
          <p className="mt-1 text-sm leading-relaxed text-ink-600">
            Enter the 6-digit code we sent to <span className="font-medium text-ink-900">{pending.email}</span> to open Meridian Intelligence.
          </p>
          <p className="mt-1 text-xs leading-relaxed text-ink-500" data-signin-hint>
            Enter it in this browser. Each new code replaces the previous one, so use the most recent email.
          </p>
        </div>
      </div>
      <form
        className="mt-5"
        onSubmit={(e) => {
          e.preventDefault()
          verify(code)
        }}
      >
        <label htmlFor="signin-code" className="text-xs font-medium text-ink-700">
          Sign-in code
        </label>
        <input
          id="signin-code"
          data-signin-code
          value={code}
          onChange={(e) => {
            const v = e.target.value.replace(/\D/g, '').slice(0, 6)
            setCode(v)
            if (v.length === 6) verify(v)
          }}
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]*"
          maxLength={6}
          autoFocus
          disabled={busy}
          placeholder="••••••"
          className="mt-1.5 h-12 w-full rounded-md border border-line-strong bg-white text-center font-mono text-[22px] tracking-[0.5em] text-ink-900 outline-none focus:border-accent-500 focus:ring-2 focus:ring-accent-200"
        />
        <Button type="submit" variant="primary" className="mt-3 h-11 w-full text-sm" disabled={busy || code.length !== 6}>
          {busy ? <Loader2 className="animate-spin" /> : null} Verify and open Meridian Intelligence
        </Button>
      </form>
      {message && (
        <p role={message.tone === 'error' ? 'alert' : 'status'} data-signin-message={message.tone} className={message.tone === 'error' ? 'mt-3 text-sm text-[#9C3A5E]' : 'mt-3 text-sm text-ink-600'}>
          {message.text}
        </p>
      )}
      <div className="mt-4 flex items-center justify-between gap-3 text-xs text-ink-500">
        <span>No email within 2 minutes? Check spam, junk or quarantine.</span>
        <button type="button" onClick={send} disabled={busy || wait > 0} className="font-medium text-accent-700 hover:underline disabled:text-ink-400 disabled:no-underline" data-resend>
          {wait > 0 ? `Send a new code (${wait}s)` : 'Send a new code'}
        </button>
      </div>
    </Card>
  )
}
