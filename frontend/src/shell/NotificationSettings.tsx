import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { ApiError, api, unwrap } from '../api/client.ts'
import {
  type AppSettings,
  hhmm,
  notificationKeys,
  patchSettings,
  useAppSettings,
  usePushDevices,
  useThisDevice,
} from './notifications.ts'
import { button as buttonClass, field } from '../ui/styles.ts'
import { PushSetupError, disablePush, enablePush, pushSupport } from './push.ts'
import { useToast } from './useToast.ts'

const button = buttonClass('secondary', { small: true })
const primary = buttonClass('primary', { small: true })

function message(error: unknown): string {
  if (error instanceof ApiError || error instanceof PushSetupError) return error.message
  if (error instanceof Error) return `The browser refused: ${error.message}`
  return 'Something went wrong.'
}

/** Settings section: push on this device, the test push, quiet hours and the rule switches. */
export function NotificationSettings() {
  const settings = useAppSettings()
  return (
    <section aria-labelledby="notifications-heading" className="flex flex-col gap-4 text-sm">
      <h2 id="notifications-heading" className="font-display text-2xl font-normal">
        Notifications
      </h2>
      <PushControls />
      {settings.isError && <p className="text-danger">Couldn't load settings. {settings.error.message}</p>}
      {settings.data && (
        <>
          <QuietHoursForm settings={settings.data} />
          <RuleSwitches settings={settings.data} />
          <p className="text-muted">
            Times are in {settings.data.timezone} (set by TIMEZONE in .env).
          </p>
        </>
      )}
    </section>
  )
}

function PushControls() {
  const support = pushSupport()
  const thisDevice = useThisDevice()
  const devices = usePushDevices()
  const queryClient = useQueryClient()
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<string>) {
    setBusy(true)
    setError(null)
    try {
      toast.show({ message: await action() })
    } catch (caught) {
      setError(message(caught))
    } finally {
      setBusy(false)
      await queryClient.invalidateQueries({ queryKey: ['push'] })
      await queryClient.invalidateQueries({ queryKey: notificationKeys.history })
    }
  }

  const deviceCount = devices.data?.length ?? 0
  const on = thisDevice.data === true
  const denied = !on && support === 'supported' && Notification.permission === 'denied'

  return (
    <div className="flex flex-col gap-2">
      {support === 'needs-install' && (
        <p data-testid="push-install-hint">
          On iPhone, notifications work only in the app on your Home Screen: open this page in
          Safari, tap Share, then Add to Home Screen, and open AI PM from there.
        </p>
      )}
      {support === 'unsupported' && <p>This browser can't receive push notifications.</p>}
      {denied && (
        <p>
          Notifications are blocked for this app. Allow them in the browser or phone settings, then
          come back.
        </p>
      )}
      {support === 'supported' && !denied && (
        <p data-testid="push-state">{on ? 'Push is on for this device.' : 'Push is off for this device.'}</p>
      )}
      <div className="flex flex-wrap gap-2">
        {support === 'supported' && !on && !denied && (
          <button
            type="button"
            className={primary}
            disabled={busy || thisDevice.isPending}
            onClick={() =>
              void run(async () => {
                await enablePush()
                return 'Push is on for this device.'
              })
            }
          >
            Enable push
          </button>
        )}
        {deviceCount > 0 && (
          <button
            type="button"
            className={button}
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const result = await unwrap(api.POST('/api/push/test'))
                if (result.sent === 0) throw new PushSetupError('No device accepted the test push.')
                return `Test push sent to ${result.sent} ${result.sent === 1 ? 'device' : 'devices'}.`
              })
            }
          >
            Send test push
          </button>
        )}
        {on && (
          <button
            type="button"
            className={button}
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await disablePush()
                return 'Push is off for this device.'
              })
            }
          >
            Turn off
          </button>
        )}
      </div>
      {deviceCount > 0 && (
        <p className="text-muted">
          {deviceCount} {deviceCount === 1 ? 'device receives' : 'devices receive'} pushes.
        </p>
      )}
      {error && (
        <p role="alert" className="rounded-2xl bg-danger-soft p-3 text-danger">
          {error}
        </p>
      )}
    </div>
  )
}

function QuietHoursForm({ settings }: { settings: AppSettings }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  const saved = { start: hhmm(settings.quiet_hours.start), end: hhmm(settings.quiet_hours.end) }
  const [start, setStart] = useState(saved.start)
  const [end, setEnd] = useState(saved.end)
  const [saving, setSaving] = useState(false)
  const dirty = start !== saved.start || end !== saved.end

  async function save() {
    setSaving(true)
    try {
      const updated = await patchSettings({ quiet_hours: { start, end } })
      queryClient.setQueryData(notificationKeys.settings, updated)
      toast.show({ message: start === end ? 'Quiet hours are off.' : `Quiet from ${start} to ${end}.` })
    } catch (caught) {
      toast.show({ message: `Not saved: ${message(caught)}`, duration: 0 })
    } finally {
      setSaving(false)
    }
  }

  return (
    <fieldset className="flex flex-col gap-2 border-t border-line pt-4">
      <legend className="float-left mb-1 font-semibold">Quiet hours</legend>
      <div className="flex items-center gap-2">
        <label className="flex items-center gap-2">
          From
          <input
            type="time"
            aria-label="Quiet hours start"
            value={start}
            onChange={(event) => setStart(event.target.value)}
            className={`${field} w-auto px-3`}
          />
        </label>
        <label className="flex items-center gap-2">
          to
          <input
            type="time"
            aria-label="Quiet hours end"
            value={end}
            onChange={(event) => setEnd(event.target.value)}
            className={`${field} w-auto px-3`}
          />
        </label>
      </div>
      <p className="text-muted">
        Pushes wait until quiet hours end, then arrive as one summary. The same start and end
        turns quiet hours off.
      </p>
      {dirty && (
        <button type="button" className={primary} disabled={saving || !start || !end} onClick={() => void save()}>
          Save quiet hours
        </button>
      )}
    </fieldset>
  )
}

function RuleSwitches({ settings }: { settings: AppSettings }) {
  return (
    <fieldset className="flex flex-col gap-1 border-t border-line pt-4">
      <legend className="float-left mb-1 font-semibold">Send me a push when</legend>
      {settings.rules.map((rule) => (
        // Keyed by the saved value, so the server's answer resets the local state.
        <RuleSwitch key={`${rule.name}:${rule.enabled}`} rule={rule} />
      ))}
    </fieldset>
  )
}

function RuleSwitch({ rule }: { rule: AppSettings['rules'][number] }) {
  const queryClient = useQueryClient()
  const toast = useToast()
  // Local state: the switch flips at once, before the query cache re-renders.
  const [checked, setChecked] = useState(rule.enabled)

  async function toggle(enabled: boolean) {
    setChecked(enabled)
    try {
      queryClient.setQueryData(notificationKeys.settings, await patchSettings({ rules: { [rule.name]: enabled } }))
    } catch (caught) {
      setChecked(!enabled)
      toast.show({ message: `Not saved: ${message(caught)}`, duration: 0 })
    }
  }

  return (
    <label className="flex min-h-11 items-center justify-between gap-3">
      <span>{rule.label}</span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(event) => void toggle(event.target.checked)}
        className="relative h-7 w-12 shrink-0 cursor-pointer appearance-none rounded-full bg-surface-2 ring-1 ring-line transition before:absolute before:top-0.5 before:left-0.5 before:size-6 before:rounded-full before:bg-white before:shadow-card before:transition checked:bg-accent checked:before:translate-x-5 focus-visible:outline-2 focus-visible:outline-accent"
      />
    </label>
  )
}
