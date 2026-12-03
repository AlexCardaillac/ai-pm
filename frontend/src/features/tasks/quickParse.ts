// TypeScript port of backend/app/features/tasks/quick_parse.py, for the quick-add live
// preview and the optimistic task. The server parses again and is the source of truth.
// Both parsers pass the same table: backend/app/features/tasks/tests/quick_parse_cases.json.

export type Priority = 'low' | 'medium' | 'high'

export interface ParsedTask {
  title: string
  project: string | null
  priority: Priority
  /** ISO date, YYYY-MM-DD */
  dueDate: string | null
}

export class QuickParseError extends Error {
  readonly code: string

  constructor(code: string, message: string) {
    super(message)
    this.code = code
  }
}

const PRIORITIES: Record<string, Priority> = {
  '!h': 'high',
  '!high': 'high',
  '!m': 'medium',
  '!med': 'medium',
  '!l': 'low',
  '!low': 'low',
}
// Monday = 0, as in Python's date.weekday().
const WEEKDAYS: Record<string, number> = {
  mon: 0, monday: 0,
  tue: 1, tues: 1, tuesday: 1,
  wed: 2, wednesday: 2,
  thu: 3, thur: 3, thurs: 3, thursday: 3,
  fri: 4, friday: 4,
  sat: 5, saturday: 5,
  sun: 6, sunday: 6,
}
const MAX_DAYS_AHEAD = 3650

const PROJECT = /^#([\p{L}\p{N}\p{M}_-]+)$/u
const DAY_MONTH = /^(\d{1,2})\/(\d{1,2})$/
const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/
const COUNT = /^\d{1,4}$/

// Dates are handled as UTC midnights, so day arithmetic never meets a DST change.
function toDate(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`)
}

function toIso(day: Date): string {
  return day.toISOString().slice(0, 10)
}

function addDays(iso: string, days: number): string {
  const day = toDate(iso)
  day.setUTCDate(day.getUTCDate() + days)
  return toIso(day)
}

function safeDate(year: number, month: number, day: number): string | null {
  const candidate = new Date(Date.UTC(year, month - 1, day))
  candidate.setUTCFullYear(year) // Date.UTC maps years 0-99 to 1900-1999
  const valid =
    year >= 1 &&
    candidate.getUTCFullYear() === year &&
    candidate.getUTCMonth() === month - 1 &&
    candidate.getUTCDate() === day
  return valid ? toIso(candidate) : null
}

function weekday(iso: string): number {
  return (toDate(iso).getUTCDay() + 6) % 7
}

/** The next date with this weekday, strictly after today (1 to 7 days ahead). */
function nextWeekday(today: string, target: number): string {
  return addDays(today, (target - weekday(today) + 7) % 7 || 7)
}

function dayMonth(day: number, month: number, today: string): string | null {
  const year = Number(today.slice(0, 4))
  const thisYear = safeDate(year, month, day)
  if (thisYear !== null && thisYear >= today) return thisYear
  return safeDate(year + 1, month, day)
}

function stripEnd(text: string, chars: string): string {
  let end = text.length
  while (end > 0 && chars.includes(text[end - 1])) end -= 1
  return text.slice(0, end)
}

/** Match a date phrase starting at words[i]; return the date and the words consumed. */
function dateAt(words: string[], i: number, today: string): [string, number] | null {
  const word = words[i]
  if (word === 'today') return [today, 1]
  if (word === 'tomorrow' || word === 'tmr') return [addDays(today, 1), 1]
  if (Object.hasOwn(WEEKDAYS, word)) return [nextWeekday(today, WEEKDAYS[word]), 1]
  if (word === 'next' && words[i + 1] === 'week') return [nextWeekday(today, 0), 2]
  if (
    word === 'in' &&
    i + 2 < words.length &&
    COUNT.test(words[i + 1]) &&
    (words[i + 2] === 'day' || words[i + 2] === 'days') &&
    Number(words[i + 1]) <= MAX_DAYS_AHEAD
  ) {
    return [addDays(today, Number(words[i + 1])), 3]
  }
  const dm = DAY_MONTH.exec(word)
  if (dm) {
    const found = dayMonth(Number(dm[1]), Number(dm[2]), today)
    return found ? [found, 1] : null
  }
  const iso = ISO_DATE.exec(word)
  if (iso) {
    const found = safeDate(Number(iso[1]), Number(iso[2]), Number(iso[3]))
    return found ? [found, 1] : null
  }
  return null
}

/** Parse quick-add text. `today` is the owner's local date, YYYY-MM-DD. */
export function parseQuickAdd(text: string, today: string): ParsedTask {
  const tokens = text.split(/\s+/).filter(Boolean)
  const words = tokens.map((token) => stripEnd(token.toLowerCase(), '.,;:!?'))
  const keep: string[] = []
  let project: string | null = null
  let priority: Priority | null = null
  let due: string | null = null

  let i = 0
  while (i < tokens.length) {
    const token = tokens[i]
    const projectMatch: RegExpExecArray | null = project === null ? PROJECT.exec(stripEnd(token, '.,;:')) : null
    if (projectMatch) {
      project = projectMatch[1]
      i += 1
      continue
    }
    const priorityWord = stripEnd(token.toLowerCase(), '.,;:')
    if (priority === null && Object.hasOwn(PRIORITIES, priorityWord)) {
      priority = PRIORITIES[priorityWord]
      i += 1
      continue
    }
    const found: [string, number] | null = due === null ? dateAt(words, i, today) : null
    if (found) {
      due = found[0]
      i += found[1]
      continue
    }
    keep.push(token)
    i += 1
  }

  const title = keep.join(' ')
  if (!title) {
    throw new QuickParseError('empty_title', 'Add a title, not just #project, !priority or a date')
  }
  return { title, project, priority: priority ?? 'medium', dueDate: due }
}

/** The calendar date of `now` in `timeZone`, as YYYY-MM-DD. */
export function dateInZone(now: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(now)
  const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
  return `${get('year')}-${get('month')}-${get('day')}`
}
