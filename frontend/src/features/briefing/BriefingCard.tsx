import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, unwrap } from '../../api/client.ts'
import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { card } from '../../ui/styles.ts'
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
      className={`${card} flex flex-col gap-3 p-5`}
    >
      <div className="flex items-start justify-between gap-2">
        <h2 id="briefing-heading" className="flex items-center gap-2 text-sm font-semibold">
          <span className="flex size-8 items-center justify-center rounded-full bg-accent-soft text-accent">
            <Icon name="sparkle" className="size-4" />
          </span>
          Morning briefing
        </h2>
        <button
          type="button"
          aria-label="Dismiss briefing"
          disabled={busy}
          onClick={() => void dismiss()}
          className="-m-2 flex min-h-11 min-w-11 items-center justify-center rounded-full text-muted disabled:opacity-50"
        >
          <Icon name="close" className="size-5" />
        </button>
      </div>
      <p className="font-display text-xl leading-snug whitespace-pre-line" data-testid="briefing-text">
        {briefing.text}
      </p>
      <p className="text-xs text-muted">{sourceLabel(briefing)}</p>
    </section>
  )
}
