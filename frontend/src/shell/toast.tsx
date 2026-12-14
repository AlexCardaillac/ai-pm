import { type ReactNode, useCallback, useMemo, useState } from 'react'

import { Icon } from '../ui/Icon.tsx'
import { type Toast, ToastContext } from './useToast.ts'

let nextId = 1

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
  }, [])

  const show = useCallback(
    (toast: Omit<Toast, 'id'>) => {
      const id = nextId++
      setToasts((current) => [...current, { ...toast, id }])
      const duration = toast.duration ?? 4000
      if (duration > 0) setTimeout(() => dismiss(id), duration)
    },
    [dismiss],
  )

  const value = useMemo(() => ({ show }), [show])

  return (
    <ToastContext value={value}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-50 flex flex-col items-center gap-2 px-4"
      >
        {toasts.map((toast) => (
          <div
            key={toast.id}
            role="status"
            className="pointer-events-auto flex w-full max-w-md items-center gap-2 rounded-3xl bg-ink py-1.5 pr-1.5 pl-5 text-sm text-canvas shadow-float"
          >
            <span className="flex-1">{toast.message}</span>
            {toast.action && (
              <button
                type="button"
                className="min-h-11 rounded-full bg-canvas/15 px-4 font-semibold"
                onClick={() => {
                  toast.action?.run()
                  dismiss(toast.id)
                }}
              >
                {toast.action.label}
              </button>
            )}
            <button
              type="button"
              aria-label="Dismiss"
              className="flex min-h-11 min-w-11 items-center justify-center rounded-full opacity-70"
              onClick={() => dismiss(toast.id)}
            >
              <Icon name="close" className="size-5" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext>
  )
}
