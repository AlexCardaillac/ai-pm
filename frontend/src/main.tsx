import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router'

import './index.css'
import { queryClient } from './shell/queryClient.ts'
import { createRouter } from './shell/router.tsx'
import { ToastProvider } from './shell/toast.tsx'
import { UpdateToast } from './shell/UpdateToast.tsx'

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
