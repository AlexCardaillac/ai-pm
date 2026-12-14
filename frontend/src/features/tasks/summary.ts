import type { TodayView } from '../../api/client.ts'
import { ownerTimezone } from '../../shell/auth.ts'

export type TodaySection = keyof Omit<TodayView, 'date'>

/** The numbers on the Today summary card, and the section each one jumps to. */
export interface SummaryStat {
  section: TodaySection
  label: string
  count: number
}

export function summaryStats(view: TodayView): SummaryStat[] {
  return [
    { section: 'overdue', label: 'Overdue', count: view.overdue.length },
    { section: 'due_today', label: 'Due today', count: view.due_today.length },
    { section: 'in_progress', label: 'In progress', count: view.in_progress.length },
  ]
}

/** One line under the numbers: what to start with, or that the day is clear. */
export function summaryHeadline(view: TodayView): string {
  const first = view.overdue[0] ?? view.due_today[0] ?? view.in_progress[0] ?? view.up_next[0]
  if (!first) return 'Nothing planned. Enjoy the quiet.'
  return `Start with: ${first.title}`
}

/** "Good morning" and so on, by the hour in the owner's timezone. */
export function greeting(now: Date = new Date(), timeZone: string = ownerTimezone()): string {
  const hour = Number(
    new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', hourCycle: 'h23' }).format(now),
  )
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 18) return 'Good afternoon'
  return 'Good evening'
}

/** The owner's date as "Monday 14 December". */
export function longDate(iso: string): string {
  return new Intl.DateTimeFormat(undefined, {
    timeZone: 'UTC',
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(new Date(`${iso}T00:00:00Z`))
}
