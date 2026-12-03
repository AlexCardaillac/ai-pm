import { ownerTimezone } from '../../shell/auth.ts'
import { dateInZone } from './quickParse.ts'

/** The owner's date today, YYYY-MM-DD. */
export function ownerToday(now: Date = new Date()): string {
  return dateInZone(now, ownerTimezone())
}

export function addDays(iso: string, days: number): string {
  const day = new Date(`${iso}T00:00:00Z`)
  day.setUTCDate(day.getUTCDate() + days)
  return day.toISOString().slice(0, 10)
}

/** "Today", "Tomorrow", "Yesterday", or a short date like "Fri 4 Dec". */
export function dueLabel(iso: string, today: string = ownerToday()): string {
  if (iso === today) return 'Today'
  if (iso === addDays(today, 1)) return 'Tomorrow'
  if (iso === addDays(today, -1)) return 'Yesterday'
  const sameYear = iso.slice(0, 4) === today.slice(0, 4)
  return new Intl.DateTimeFormat(undefined, {
    timeZone: 'UTC',
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: sameYear ? undefined : 'numeric',
  }).format(new Date(`${iso}T00:00:00Z`))
}

/** Clock time of an instant in the owner's timezone, e.g. "09:41". */
export function timeLabel(instant: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: ownerTimezone(),
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(instant))
}

/** Date and time of an instant in the owner's timezone, for history entries. */
export function dateTimeLabel(instant: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: ownerTimezone(),
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(instant))
}
