/** The message src/sw.ts answers with skipWaiting(). */
export const SKIP_WAITING = { type: 'SKIP_WAITING' } as const

type Container = Pick<ServiceWorkerContainer, 'getRegistration' | 'addEventListener' | 'removeEventListener'>

/**
 * "New version, tap to reload": activate the waiting service worker, then reload into it.
 *
 * Done here rather than through vite-plugin-pwa's updateServiceWorker(), which only reloads
 * when workbox-window saw the page start under a service worker and tracked the waiting one.
 * On a phone the installed app resumes from the background, finds updates there, and can miss
 * both, so a tap did nothing. Here a tap always ends in a reload: after the new worker takes
 * control, or after `timeoutMs` if that event never comes. With no waiting worker (already
 * activated by another tab), it reloads at once.
 */
export async function applyUpdate(
  container: Container,
  reload: () => void,
  timeoutMs = 3000,
): Promise<void> {
  const waiting = (await container.getRegistration())?.waiting ?? null
  if (waiting) {
    await new Promise<void>((resolve) => {
      const done = (): void => {
        clearTimeout(timer)
        container.removeEventListener('controllerchange', done)
        resolve()
      }
      const timer = setTimeout(done, timeoutMs)
      container.addEventListener('controllerchange', done)
      waiting.postMessage(SKIP_WAITING)
    })
  }
  reload()
}
