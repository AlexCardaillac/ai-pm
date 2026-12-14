import { useState } from 'react'
import { useRegisterSW } from 'virtual:pwa-register/react'

import { applyUpdate } from '../lib/applyUpdate.ts'
import { Icon } from '../ui/Icon.tsx'

/** Check for a new version when the app comes back to the foreground (it can stay open for days). */
function checkOnVisible(registration: ServiceWorkerRegistration | undefined): void {
  if (!registration) return
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void registration.update()
  })
}

/**
 * "New version, tap to reload". Never reloads on its own: a reload during a chat or while
 * typing would lose work (docs/PLAN.md, Offline behaviour). The tap applies the update itself
 * (src/lib/applyUpdate.ts) and always ends in a reload.
 */
export function UpdateToast() {
  const {
    needRefresh: [needRefresh, setNeedRefresh],
  } = useRegisterSW({ onRegisteredSW: (_url, registration) => checkOnVisible(registration) })
  const [updating, setUpdating] = useState(false)

  function update(): void {
    if (updating) return
    setUpdating(true)
    void applyUpdate(navigator.serviceWorker, () => window.location.reload())
  }

  if (!needRefresh) return null
  return (
    <div
      role="status"
      className="fixed inset-x-0 top-[calc(0.5rem+env(safe-area-inset-top))] z-50 flex justify-center px-4"
    >
      <div className="flex w-full max-w-md items-center gap-2 rounded-full bg-ink pl-2 text-canvas shadow-float">
        <button
          type="button"
          className="flex min-h-12 flex-1 items-center gap-2 px-3 text-left font-semibold"
          aria-busy={updating}
          onClick={update}
        >
          <span aria-hidden="true" className="size-2 rounded-full bg-coral" />
          {updating ? 'Updating\u2026' : 'New version, tap to reload'}
        </button>
        <button
          type="button"
          aria-label="Later"
          className="flex min-h-12 min-w-12 items-center justify-center opacity-70"
          onClick={() => setNeedRefresh(false)}
        >
          <Icon name="close" className="size-5" />
        </button>
      </div>
    </div>
  )
}
