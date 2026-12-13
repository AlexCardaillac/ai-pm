import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, unwrap } from '../../api/client.ts'
import { useToast } from '../../shell/useToast.ts'
import { briefingKeys, sourceLabel, useBriefingToday, visibleBriefing } from './briefing.ts'

/** Today's morning briefing, at the top of Today until dismissed. */
export function BriefingCard() {
  const today = useBriefingToday()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const briefing = visibleBriefing(today.data)
  if (!briefing) return null

  async function dismiss() {
    setBusy(true)
    try {
      await unwrap(api.POST('/api/briefing/today/dismiss'))
      await queryClient.invalidateQueries({ queryKey: briefingKeys.today })
    } catch (caught) {
      toast.show({ message: `Not dismissed: ${caught instanceof Error ? caught.message : 'error'}` })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section
      aria-labelledby="briefing-heading"
      className="flex flex-col gap-2 rounded-2xl bg-sky-50 p-4 text-sm dark:bg-sky-950"
    >
      <div className="flex items-start justify-between gap-2">
        <h2 id="briefing-heading" className="font-semibold">
          Morning briefing
        </h2>
        <button
          type="button"
          aria-label="Dismiss briefing"
          disabled={busy}
          onClick={() => void dismiss()}
          className="-m-2 min-h-11 min-w-11 rounded-full text-lg text-zinc-500 disabled:opacity-50"
        >
          ×
        </button>
      </div>
      <p className="whitespace-pre-line" data-testid="briefing-text">
        {briefing.text}
      </p>
      <p className="text-xs text-zinc-500">{sourceLabel(briefing)}</p>
    </section>
  )
}
