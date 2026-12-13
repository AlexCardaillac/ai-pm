import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Navigate, useNavigate, useSearchParams } from 'react-router'

import { ApiError, api, isNetworkError, unwrap } from '../api/client.ts'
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
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-end gap-6 px-6 pb-[calc(3rem+env(safe-area-inset-bottom))] pt-[env(safe-area-inset-top)]">
      <h1 className="text-3xl font-bold">AI PM</h1>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label htmlFor="password" className="text-sm font-medium">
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
          className="min-h-12 rounded-xl border border-zinc-300 bg-white px-4 text-base dark:border-zinc-700 dark:bg-zinc-900"
        />
        {error && (
          <p role="alert" className="text-sm text-red-600 dark:text-red-400">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy || !password}
          className="min-h-12 rounded-xl bg-sky-600 font-semibold text-white disabled:opacity-50"
        >
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </main>
  )
}
