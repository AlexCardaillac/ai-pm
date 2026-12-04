import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useState } from 'react'

import { ApiError } from '../../api/client.ts'
import { refreshAfterRun } from './queries.ts'
import { type LiveRun, applyEvent, chatEvents, endRun, startRun } from './run.ts'

type OpenStream = () => Promise<ReadableStream<Uint8Array> | null | undefined>

/**
 * Drives one run at a time: opens the stream, applies its events, then refreshes the thread
 * from the server. A finished run is cleared (the history now holds it); an error or a lost
 * connection stays, so the screen can explain it.
 */
export function useChatRun() {
  const queryClient = useQueryClient()
  const [run, setRun] = useState<LiveRun | null>(null)

  const execute = useCallback(
    async (userText: string | null, open: OpenStream): Promise<LiveRun> => {
      let current = startRun(userText)
      setRun(current)
      try {
        const stream = await open()
        if (stream) {
          for await (const event of chatEvents(stream)) {
            current = applyEvent(current, event)
            setRun(current)
          }
        }
        current = endRun(current)
      } catch (error) {
        current =
          error instanceof ApiError
            ? { ...current, status: 'error', error: { code: error.code, message: error.message } }
            : { ...current, status: 'disconnected' }
      }
      setRun(current)
      await refreshAfterRun(queryClient, current.tools.length > 0)
      setRun(current.status === 'error' || current.status === 'disconnected' ? current : null)
      return current
    },
    [queryClient],
  )

  const clear = useCallback(() => setRun(null), [])

  return { run, busy: run?.status === 'streaming', execute, clear }
}
