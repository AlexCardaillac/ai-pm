import { createContext, use } from 'react'

export interface Toast {
  id: number
  message: string
  action?: { label: string; run: () => void }
  /** Milliseconds; 0 keeps it until dismissed or acted on. */
  duration?: number
}

export interface ToastApi {
  show: (toast: Omit<Toast, 'id'>) => void
}

export const ToastContext = createContext<ToastApi | null>(null)

/** Show a short message at the bottom of the screen (rendered by <ToastProvider>). */
export function useToast(): ToastApi {
  const toast = use(ToastContext)
  if (!toast) throw new Error('useToast must be used inside <ToastProvider>')
  return toast
}
