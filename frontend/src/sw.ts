// The service worker (vite-plugin-pwa injectManifest). It precaches the app shell so the
// app opens with no signal, answers the list endpoints network-first with a cache
// fallback, shows pushes, and opens the right screen when one is tapped.
import type { WorkboxPlugin } from 'workbox-core'
import { type PrecacheEntry, cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from 'workbox-precaching'
import { NavigationRoute, registerRoute } from 'workbox-routing'
import { NetworkFirst } from 'workbox-strategies'

import { FETCHED_AT_HEADER, FROM_CACHE_HEADER } from './lib/cacheHeaders.ts'
import { OPEN_URL_MESSAGE, type OpenUrlMessage, parsePushPayload, pickWindow, safePath } from './lib/pushMessage.ts'

declare const self: ServiceWorkerGlobalScope & { __WB_MANIFEST: (PrecacheEntry | string)[] }

export const API_CACHE = 'api'
// /api/features too, so the app offline still shows only the server's features.
const CACHED_API_PATHS = new Set(['/api/views/today', '/api/tasks', '/api/projects', '/api/features'])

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

// "New version, tap to reload" (src/lib/applyUpdate.ts) asks the waiting worker to take over.
// waitUntil keeps this worker alive until it has (phones stop idle workers quickly).
self.addEventListener('message', (event) => {
  if ((event.data as { type?: string } | null)?.type === 'SKIP_WAITING') event.waitUntil(self.skipWaiting())
})

// A push from the backend's notification pipeline. Every push must show a notification.
self.addEventListener('push', (event) => {
  const payload = parsePushPayload(event.data?.text())
  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag, // a newer push of the same kind replaces the older one
      data: { url: payload.url },
      icon: '/pwa-192x192.png',
    }),
  )
})

// A tap: bring an open window forward and route it (no reload), or open a new one.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const data: unknown = event.notification.data
  const path = safePath(typeof data === 'object' && data !== null ? (data as { url?: unknown }).url : null)
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const target = pickWindow(windows, self.location.origin)
      if (target) {
        const message: OpenUrlMessage = { type: OPEN_URL_MESSAGE, url: path }
        target.postMessage(message)
        await target.focus()
      } else {
        await self.clients.openWindow(path)
      }
    })(),
  )
})
