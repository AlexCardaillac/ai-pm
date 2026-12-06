// Server state for the Notifications part of Settings.
import { useQuery } from '@tanstack/react-query'

import { type Schemas, api, unwrap } from '../api/client.ts'
import { currentSubscription } from './push.ts'

export type AppSettings = Schemas['SettingsOut']
export type SettingsPatch = Schemas['SettingsPatch']
export type NotificationItem = Schemas['NotificationOut']

export const notificationKeys = {
  settings: ['settings'] as const,
  history: ['notifications'] as const,
  devices: ['push', 'subscriptions'] as const,
  thisDevice: ['push', 'this-device'] as const,
}

export function useAppSettings() {
  return useQuery({ queryKey: notificationKeys.settings, queryFn: () => unwrap(api.GET('/api/settings')) })
}

export function useNotificationHistory() {
  return useQuery({
    queryKey: notificationKeys.history,
    queryFn: () => unwrap(api.GET('/api/notifications', { params: { query: { limit: 20 } } })),
    staleTime: 0,
  })
}

export function usePushDevices() {
  return useQuery({ queryKey: notificationKeys.devices, queryFn: () => unwrap(api.GET('/api/push/subscriptions')) })
}

/** Whether this browser has push on. */
export function useThisDevice() {
  return useQuery({
    queryKey: notificationKeys.thisDevice,
    queryFn: async () => (await currentSubscription()) !== null,
    staleTime: 0,
  })
}

export function patchSettings(patch: SettingsPatch): Promise<AppSettings> {
  return unwrap(api.PATCH('/api/settings', { body: patch }))
}

/** "21:30:00" -> "21:30" for <input type="time">. */
export function hhmm(value: string): string {
  return value.slice(0, 5)
}

export function statusLabel(item: Pick<NotificationItem, 'status' | 'hold_reason' | 'error'>): string {
  switch (item.status) {
    case 'sent':
      return 'Sent'
    case 'queued':
      return 'Sending…'
    case 'summarized':
      return item.hold_reason === 'daily_limit' ? 'Sent in the briefing' : 'Sent in a summary'
    case 'suppressed':
      return 'Not sent: switched off'
    case 'failed':
      return `Failed: ${item.error ?? 'unknown error'}`
    case 'pending':
      return item.hold_reason === 'daily_limit' ? 'Held for the briefing (daily limit)' : 'Held: quiet hours'
  }
}
