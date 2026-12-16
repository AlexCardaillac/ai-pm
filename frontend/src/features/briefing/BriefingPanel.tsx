import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { api, unwrap } from '../../api/client.ts'
import { hhmm } from '../../shell/notifications.ts'
import { useToast } from '../../shell/useToast.ts'
import { button as buttonClass, field } from '../../ui/styles.ts'
import { briefingKeys, useBriefingSettings } from './briefing.ts'

const button = buttonClass('secondary', { small: true })
const primary = buttonClass('primary', { small: true })

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

/** Settings section: the briefing time, and "Send briefing now". */
export function BriefingPanel() {
  const settings = useBriefingSettings()
  return (
    <section aria-labelledby="briefing-settings-heading" className="flex flex-col gap-3 text-sm">
      <h2 id="briefing-settings-heading" className="font-display text-2xl font-normal">
        Morning briefing
      </h2>
      <p className="text-muted">
        Monday to Friday, a short summary of your day as a push and a card on Today. If the
        server was off at that time, it is still sent until 11:00. Switch it off under
        Notifications.
      </p>
      {settings.isError && <p className="text-danger">Couldn't load the briefing time. {settings.error.message}</p>}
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
          className={`${field} w-auto px-3`}
        />
      </label>
      {value !== saved && (
        <button type="button" className={primary} disabled={saving || !valid} onClick={() => void save()}>
          Save briefing time
        </button>
      )}
      {!valid && <p className="text-danger">Pick a time between 05:00 and 10:30.</p>}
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
