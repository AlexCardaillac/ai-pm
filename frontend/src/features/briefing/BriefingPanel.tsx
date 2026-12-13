import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, unwrap } from '../../api/client.ts'
import { hhmm } from '../../shell/notifications.ts'
import { useToast } from '../../shell/useToast.ts'
import { briefingKeys, useBriefingSettings } from './briefing.ts'

const button = 'min-h-12 rounded-xl border border-zinc-300 px-4 text-sm font-semibold disabled:opacity-50 dark:border-zinc-700'
const primary = 'min-h-12 rounded-xl bg-sky-600 px-4 text-sm font-semibold text-white disabled:opacity-50'

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

/** Settings section: the briefing time, and "Send briefing now". */
export function BriefingPanel() {
  const settings = useBriefingSettings()
  return (
    <section aria-labelledby="briefing-settings-heading" className="flex flex-col gap-3 text-sm">
      <h2 id="briefing-settings-heading" className="font-semibold">
        Morning briefing
      </h2>
      <p className="text-zinc-500">
        Monday to Friday, a short summary of your day as a push and a card on Today. If the
        server was off at that time, it is still sent until 11:00. Switch it off under
        Notifications.
      </p>
      {settings.isError && <p className="text-red-600">Couldn't load the briefing time. {settings.error.message}</p>}
      {settings.data && <TimeForm key={settings.data.time} saved={hhmm(settings.data.time)} />}
      <SendNow />
    </section>
  )
}

function TimeForm({ saved }: { saved: string }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [value, setValue] = useState(saved)
  const [saving, setSaving] = useState(false)
  const valid = value >= '05:00' && value <= '10:30'

  async function save() {
    setSaving(true)
    try {
      const updated = await unwrap(api.PUT('/api/briefing/settings', { body: { time: value } }))
      queryClient.setQueryData(briefingKeys.settings, updated)
      toast.show({ message: `The briefing comes at ${value} on weekdays.` })
    } catch (caught) {
      toast.show({ message: `Not saved: ${message(caught)}`, duration: 0 })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <label className="flex items-center gap-2">
        Time
        <input
          type="time"
          aria-label="Briefing time"
          min="05:00"
          max="10:30"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          className="min-h-11 rounded-lg border border-zinc-300 px-2 dark:border-zinc-700 dark:bg-zinc-900"
        />
      </label>
      {value !== saved && (
        <button type="button" className={primary} disabled={saving || !valid} onClick={() => void save()}>
          Save briefing time
        </button>
      )}
      {!valid && <p className="text-red-600">Pick a time between 05:00 and 10:30.</p>}
    </div>
  )
}

function SendNow() {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [busy, setBusy] = useState(false)

  async function send() {
    setBusy(true)
    try {
      await unwrap(api.POST('/api/briefing/send'))
      toast.show({ message: "Briefing sent. It's also on Today." })
    } catch (caught) {
      toast.show({ message: `Not sent: ${message(caught)}`, duration: 0 })
    } finally {
      setBusy(false)
      await queryClient.invalidateQueries({ queryKey: briefingKeys.today })
      await queryClient.invalidateQueries({ queryKey: ['notifications'] })
    }
  }

  return (
    <div>
      <button type="button" className={button} disabled={busy} onClick={() => void send()}>
        {busy ? 'Writing the briefing…' : 'Send briefing now'}
      </button>
    </div>
  )
}
