// Quick add always goes through the outbox, online or not: the entry is saved first, so a
// lost connection mid-request can't lose the task, and client_id makes the replay safe.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'

import { type QuickAddIn, api, unwrap } from '../../api/client.ts'
import { enqueue, listOutbox, onOutboxChange, registerSender } from '../../lib/outbox.ts'
import { queryClient } from '../../shell/queryClient.ts'
import { invalidateTasks } from './queries.ts'

export const QUICK_ADD = 'tasks.quick_add'
const pendingKey = ['outbox', QUICK_ADD] as const

// Refresh the lists before the outbox drops the entry, so the task never vanishes in between.
registerSender(QUICK_ADD, async (payload) => {
  await unwrap(api.POST('/api/tasks/quick', { body: payload as QuickAddIn }))
  await invalidateTasks(queryClient)
})

/** Save the text for sending; returns once it is stored on the device. */
export function quickAdd(text: string): Promise<void> {
  const body: QuickAddIn = {
    client_id: crypto.randomUUID(),
    text,
    typed_at: new Date().toISOString(),
  }
  return enqueue(QUICK_ADD, body.client_id, body)
}

/** Quick adds not yet accepted by the server, oldest first. */
export function usePendingQuickAdds(): QuickAddIn[] {
  const client = useQueryClient()
  const pending = useQuery({
    queryKey: pendingKey,
    queryFn: async () => (await listOutbox(QUICK_ADD)).map((entry) => entry.payload as QuickAddIn),
    networkMode: 'always',
    staleTime: Infinity,
  })

  useEffect(
    () => onOutboxChange(() => void client.invalidateQueries({ queryKey: pendingKey })),
    [client],
  )

  return pending.data ?? []
}
