// Server state and helpers for the Google panel in Settings.
import { useQuery } from '@tanstack/react-query'

import { type Schemas, api, unwrap } from '../../api/client.ts'

export type GoogleStatus = Schemas['GoogleStatus']
export type WorkingHours = Schemas['WorkingHours']

export const googleKeys = {
  status: ['google', 'status'] as const,
  hours: ['google', 'settings'] as const,
}

export function useGoogleStatus() {
  // Connecting finishes on Google's page, maybe in another tab: check again on every focus.
  return useQuery({ queryKey: googleKeys.status, queryFn: () => unwrap(api.GET('/api/google/status')), staleTime: 0 })
}

export function useWorkingHours() {
  return useQuery({ queryKey: googleKeys.hours, queryFn: () => unwrap(api.GET('/api/google/settings')) })
}

/** Ask the server for Google's consent page, then go there. */
export async function startConnect(go: (url: string) => void = (url) => globalThis.location.assign(url)): Promise<void> {
  const { authorization_url } = await unwrap(api.POST('/api/google/connect'))
  go(authorization_url)
}

export function saveWorkingHours(hours: WorkingHours): Promise<WorkingHours> {
  return unwrap(api.PUT('/api/google/settings', { body: hours }))
}

export const STATUS_TEXT: Record<GoogleStatus['status'], string> = {
  connected: 'Connected',
  not_connected: 'Not connected',
  needs_reconnect: 'Needs reconnecting',
  not_configured: 'Not set up on the server',
}

/** The toast for `/settings?google=<outcome>`, where Google's redirect ends. */
export function outcomeMessage(outcome: string | null): string | null {
  switch (outcome) {
    case null:
      return null
    case 'connected':
      return 'Google Calendar is connected.'
    case 'denied':
      return 'Google access was not granted.'
    default:
      return "Google didn't connect. Try Connect Google again."
  }
}

/** Monday = 0, as the server counts. */
export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const

export function toggleDay(days: number[], day: number): number[] {
  return days.includes(day) ? days.filter((d) => d !== day) : [...days, day].toSorted((a, b) => a - b)
}
