import { useQuery } from '@tanstack/react-query'

import { ApiError, api, unwrap } from '../api/client.ts'

const TIMEZONE_KEY = 'aipm.timezone'

/** "offline": the server couldn't be asked, so the app opens on cached data. */
export type AuthState = 'checking' | 'signed-in' | 'signed-out' | 'offline'

/** The owner's timezone from the last /auth/me, kept for offline starts. */
export function ownerTimezone(): string {
  return localStorage.getItem(TIMEZONE_KEY) ?? Intl.DateTimeFormat().resolvedOptions().timeZone
}

export const meQueryKey = ['auth', 'me'] as const

/** Who is signed in. Only a real 401 counts as signed out. */
export function useAuth(): AuthState {
  const me = useQuery({
    queryKey: meQueryKey,
    queryFn: async () => {
      const result = await unwrap(api.GET('/api/auth/me'))
      localStorage.setItem(TIMEZONE_KEY, result.timezone)
      return result
    },
    networkMode: 'always', // offline, fail fast instead of pausing
    retry: false,
    staleTime: 5 * 60_000,
  })
  if (me.data) return 'signed-in'
  if (me.error instanceof ApiError && me.error.status === 401) return 'signed-out'
  if (me.error) return 'offline'
  return 'checking'
}
