// The service worker (vite-plugin-pwa injectManifest). It precaches the app shell so the
// app opens with no signal, and answers the list endpoints network-first with a cache
// fallback. Push and notification clicks arrive in M4.
import type { WorkboxPlugin } from 'workbox-core'
import { type PrecacheEntry, cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { NetworkFirst } from 'workbox-strategies'

import { FETCHED_AT_HEADER, FROM_CACHE_HEADER } from './lib/cacheHeaders.ts'

declare const self: ServiceWorkerGlobalScope & { __WB_MANIFEST: (PrecacheEntry | string)[] }

export const API_CACHE = 'api'
const CACHED_API_PATHS = new Set(['/api/views/today', '/api/tasks', '/api/projects'])

precacheAndRoute(self.__WB_MANIFEST)
cleanupOutdatedCaches()

// Every page URL (/today, /tasks/12, ...) gets the precached app shell; /api never does.
registerRoute(new NavigationRoute(createHandlerBoundToURL('index.html'), { denylist: [/^\/api\//] }))

async function withHeader(response: Response, name: string, value: string): Promise<Response> {
  const headers = new Headers(response.headers)
  headers.set(name, value)
  return new Response(await response.blob(), {
    status: response.status,
    statusText: response.statusText,
    headers,
  })
}

/** Stamp cached answers with their fetch time, and mark answers served from the cache. */
const markCached: WorkboxPlugin = {
  cacheWillUpdate: async ({ response }) =>
    response.ok ? withHeader(response, FETCHED_AT_HEADER, new Date().toISOString()) : null,
  cachedResponseWillBeUsed: async ({ cachedResponse }) =>
    cachedResponse ? withHeader(cachedResponse, FROM_CACHE_HEADER, '1') : null,
}

registerRoute(
  ({ url, request }) =>
    request.method === 'GET' &&
    url.origin === self.location.origin &&
    CACHED_API_PATHS.has(url.pathname),
  new NetworkFirst({ cacheName: API_CACHE, networkTimeoutSeconds: 5, plugins: [markCached] }),
)

// "New version, tap to reload" (src/shell/UpdateToast.tsx) asks the waiting worker to take over.
self.addEventListener('message', (event) => {
  if ((event.data as { type?: string } | null)?.type === 'SKIP_WAITING') void self.skipWaiting()
})
