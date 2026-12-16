// The version line at the bottom of Settings.
import { useQuery } from '@tanstack/react-query'

import { api, unwrap } from '../api/client.ts'

interface Versions {
  /** What the API reports at /api/health: the release tag, or its dev version. Null until known. */
  server: string | null
  /** The version this app build was made with (__APP_VERSION__). */
  app: string
  /** Whether this app build came from a release (APP_VERSION was set). */
  release: boolean
}

/**
 * The server's version, which is what is deployed. The app's own version is added only when it
 * differs (a phone still running an older service worker); "(dev)" marks a build made outside a
 * release (just dev, just phone, just e2e).
 */
export function versionLabel({ server, app, release }: Versions): string {
  const shown = server ?? app
  const dev = release ? '' : ' (dev)'
  const stale = server !== null && server !== app ? ` · app ${app}` : ''
  return `AI PM ${shown}${dev}${stale}`
}

export function useServerVersion(): string | null {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => unwrap(api.GET('/api/health')),
    staleTime: 60_000,
  })
  return health.data?.version ?? null
}
