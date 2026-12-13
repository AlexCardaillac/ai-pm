import { useRegisterSW } from 'virtual:pwa-register/react'

/** Check for a new version when the app comes back to the foreground (it can stay open for days). */
function checkOnVisible(registration: ServiceWorkerRegistration | undefined): void {
  if (!registration) return
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void registration.update()
  })
}

/**
 * "New version, tap to reload". Never reloads on its own: a reload during a chat or while
 * typing would lose work (docs/PLAN.md, Offline behaviour).
 */
export function UpdateToast() {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
    updateServiceWorker,
  } = useRegisterSW({ onRegisteredSW: (_url, registration) => checkOnVisible(registration) })

  if (!needRefresh) return null
  return (
    <div
      role="status"
      className="fixed inset-x-0 top-[calc(0.5rem+env(safe-area-inset-top))] z-50 flex justify-center px-4"
    >
      <div className="flex w-full max-w-md items-center gap-2 rounded-xl bg-sky-600 text-white shadow-lg">
        <button
          type="button"
          className="min-h-12 flex-1 px-4 text-left font-semibold"
          onClick={() => void updateServiceWorker()}
        >
          New version, tap to reload
        </button>
        <button
          type="button"
          aria-label="Later"
          className="min-h-12 min-w-12"
          onClick={() => setNeedRefresh(false)}
        >
          ✕
        </button>
      </div>
    </div>
  )
}
