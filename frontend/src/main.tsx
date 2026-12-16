import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router'

import './index.css'
import { queryClient } from './shell/queryClient.ts'
import { applyTheme, storedTheme } from './shell/theme.ts'
import { createRouter } from './shell/router.tsx'
import { ToastProvider } from './shell/toast.tsx'
import { UpdateToast } from './shell/UpdateToast.tsx'

// public/theme.js already set data-theme; this also sets the browser bar colour.
applyTheme(storedTheme())

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <RouterProvider router={createRouter()} />
        <UpdateToast />
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
)
