import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'

import { ApiError, api, unwrap } from '../../api/client.ts'
import { hhmm } from '../../shell/notifications.ts'
import { useToast } from '../../shell/useToast.ts'
import {
  type GoogleStatus,
  STATUS_TEXT,
  WEEKDAYS,
  type WorkingHours,
  googleKeys,
  outcomeMessage,
  saveWorkingHours,
  startConnect,
  toggleDay,
  useGoogleStatus,
  useWorkingHours,
} from './google.ts'

const button = 'min-h-12 rounded-xl border border-zinc-300 px-4 text-sm font-semibold disabled:opacity-50 dark:border-zinc-700'
const primary = 'min-h-12 rounded-xl bg-sky-600 px-4 text-sm font-semibold text-white disabled:opacity-50'
const timeInput = 'min-h-11 rounded-lg border border-zinc-300 px-2 dark:border-zinc-700 dark:bg-zinc-900'

function message(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}

/** Settings section: connect Google Calendar, and the working hours free slots use. */
export function GooglePanel() {
  const status = useGoogleStatus()
  useOutcomeToast()
  return (
    <section aria-labelledby="google-heading" className="flex flex-col gap-4 text-sm">
      <h2 id="google-heading" className="font-semibold">
        Google Calendar
      </h2>
      {status.isError && <p className="text-red-600">Couldn't load the Google status. {status.error.message}</p>}
      {status.data && <Connection status={status.data} />}
      <WorkingHoursSection />
    </section>
  )
}

/** Google's redirect lands on /settings?google=<outcome>: say how it went, then drop the parameter. */
function useOutcomeToast() {
  const [params, setParams] = useSearchParams()
  const toast = useToast()
  const queryClient = useQueryClient()
  const outcome = params.get('google')
  const shown = useRef<string | null>(null)

  useEffect(() => {
    const text = outcomeMessage(outcome)
    if (!text || shown.current === outcome) return // StrictMode runs effects twice in dev
    shown.current = outcome
    toast.show(outcome === 'connected' ? { message: text } : { message: text, duration: 0 })
    void queryClient.invalidateQueries({ queryKey: googleKeys.status })
    setParams(
      (current) => {
        current.delete('google')
        return current
      },
      { replace: true },
    )
  }, [outcome, toast, queryClient, setParams])
}

function Connection({ status }: { status: GoogleStatus }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [busy, setBusy] = useState(false)

  async function connect() {
    setBusy(true)
    try {
      await startConnect()
    } catch (caught) {
      toast.show({ message: `Can't connect: ${message(caught)}`, duration: 0 })
      setBusy(false)
    }
  }

  async function disconnect() {
    setBusy(true)
    try {
      await unwrap(api.POST('/api/google/disconnect'))
      toast.show({ message: 'Google Calendar is disconnected.' })
    } catch (caught) {
      toast.show({ message: `Not disconnected: ${message(caught)}`, duration: 0 })
    } finally {
      setBusy(false)
      await queryClient.invalidateQueries({ queryKey: googleKeys.status })
    }
  }

  const connected = status.status === 'connected'
  return (
    <div className="flex flex-col gap-2">
      <p>
        Status: <strong data-testid="google-status">{STATUS_TEXT[status.status]}</strong>
      </p>
      {status.status === 'not_configured' && (
        <p className="text-zinc-500">
          Add GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and TOKEN_ENCRYPTION_KEY to the server's .env.
        </p>
      )}
      {status.error && (
        <p role="alert" className="rounded-xl bg-amber-50 p-3 text-amber-900 dark:bg-amber-950 dark:text-amber-100">
          {status.error}
        </p>
      )}
      {status.status !== 'not_configured' && (
        <p className="text-zinc-500">
          The assistant can read your calendar, find free time and book events you approve. It
          can't read or send email.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {status.status !== 'not_configured' && !connected && (
          <button type="button" className={primary} disabled={busy} onClick={() => void connect()}>
            {status.status === 'needs_reconnect' ? 'Reconnect Google' : 'Connect Google'}
          </button>
        )}
        {status.status !== 'not_configured' && status.status !== 'not_connected' && (
          <button type="button" className={button} disabled={busy} onClick={() => void disconnect()}>
            Disconnect
          </button>
        )}
      </div>
    </div>
  )
}

function WorkingHoursSection() {
  const hours = useWorkingHours()
  if (hours.isError) return <p className="text-red-600">Couldn't load working hours. {hours.error.message}</p>
  if (!hours.data) return null
  // Keyed by the saved value, so saving resets the form to what the server kept.
  return <WorkingHoursForm key={JSON.stringify(hours.data)} saved={hours.data} />
}

function WorkingHoursForm({ saved }: { saved: WorkingHours }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const [start, setStart] = useState(hhmm(saved.work_start))
  const [end, setEnd] = useState(hhmm(saved.work_end))
  const [days, setDays] = useState<number[]>(saved.work_days)
  const [saving, setSaving] = useState(false)
  const dirty =
    start !== hhmm(saved.work_start) || end !== hhmm(saved.work_end) || days.join() !== saved.work_days.join()
  const valid = Boolean(start && end) && start < end && days.length > 0

  async function save() {
    setSaving(true)
    try {
      const updated = await saveWorkingHours({ work_start: start, work_end: end, work_days: days })
      queryClient.setQueryData(googleKeys.hours, updated)
      toast.show({ message: 'Working hours saved.' })
    } catch (caught) {
      const text = caught instanceof ApiError ? caught.message : message(caught)
      toast.show({ message: `Not saved: ${text}`, duration: 0 })
    } finally {
      setSaving(false)
    }
  }

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 font-semibold">Working hours</legend>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-2">
          From
          <input
            type="time"
            aria-label="Working hours start"
            value={start}
            onChange={(event) => setStart(event.target.value)}
            className={timeInput}
          />
        </label>
        <label className="flex items-center gap-2">
          to
          <input
            type="time"
            aria-label="Working hours end"
            value={end}
            onChange={(event) => setEnd(event.target.value)}
            className={timeInput}
          />
        </label>
      </div>
      <div className="flex flex-wrap gap-1" role="group" aria-label="Working days">
        {WEEKDAYS.map((label, day) => {
          const on = days.includes(day)
          return (
            <button
              key={label}
              type="button"
              aria-pressed={on}
              onClick={() => setDays(toggleDay(days, day))}
              className={`min-h-11 min-w-11 rounded-lg border px-2 font-semibold ${
                on ? 'border-sky-600 bg-sky-600 text-white' : 'border-zinc-300 dark:border-zinc-700'
              }`}
            >
              {label}
            </button>
          )
        })}
      </div>
      <p className="text-zinc-500">
        The assistant offers free slots only in these hours, outside quiet hours.
      </p>
      {dirty && (
        <button type="button" className={primary} disabled={saving || !valid} onClick={() => void save()}>
          Save working hours
        </button>
      )}
      {dirty && !valid && <p className="text-red-600">Pick at least one day, and end after the start.</p>}
    </fieldset>
  )
}
