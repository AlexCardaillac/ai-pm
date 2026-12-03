import { QueryClient } from '@tanstack/react-query'

/** The app's one QueryClient. Features may import it for work outside React (outbox senders). */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // Try the network even when the browser says offline: the service worker answers
      // from its cache, so the app opens with the last data it saw.
      networkMode: 'offlineFirst',
      staleTime: 30_000,
    },
  },
})
