import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'

import { ApiError, api, isNetworkError, unwrap } from '../api/client.ts'
import { button, field } from '../ui/styles.ts'
import { meQueryKey, useAuth } from './auth.ts'

const MESSAGES: Record<string, string> = {
  wrong_password: 'Wrong password.',
  rate_limited: 'Too many attempts. Wait a minute and try again.',
  auth_not_configured: 'No password is set on the server yet (APP_PASSWORD_HASH).',
}

/** Only same-app paths, so a crafted ?next= can't send the user to another site. */
function safeNext(next: string | null): string {
  return next?.startsWith('/') && !next.startsWith('//') ? next : '/today'
}

export default function Login() {
  const auth = useAuth()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const next = safeNext(params.get('next'))

  if (auth === 'signed-in') return <Navigate to={next} replace />

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await unwrap(api.POST('/api/auth/login', { body: { password } }))
      await queryClient.invalidateQueries({ queryKey: meQueryKey })
      await navigate(next, { replace: true })
    } catch (caught) {
      if (caught instanceof ApiError) setError(MESSAGES[caught.code] ?? caught.message)
      else if (isNetworkError(caught)) setError("You're offline. Connect to sign in.")
      else throw caught
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-dvh bg-linear-to-b from-accent-soft to-canvas to-60%">
      <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-end gap-8 px-6 pb-[calc(3rem+env(safe-area-inset-bottom))] pt-[env(safe-area-inset-top)]">
        <div className="flex flex-col gap-2">
          <span aria-hidden="true" className="size-3 rounded-full bg-coral" />
          <h1 className="font-display text-6xl leading-none font-normal tracking-tight">AI PM</h1>
          <p className="text-muted">Your tasks, plans and reminders.</p>
        </div>
        <form onSubmit={submit} className="flex flex-col gap-3">
          <label htmlFor="password" className="text-sm font-medium text-muted">
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            autoFocus
            required
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            className={field}
          />
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={busy || !password}
            className={button('primary')}
          >
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </main>
    </div>
  )
}
