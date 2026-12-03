import { describe, expect, it } from 'vitest'

import table from '../../../../backend/app/features/tasks/tests/quick_parse_cases.json'
import { QuickParseError, dateInZone, parseQuickAdd } from './quickParse.ts'

interface Case {
  name: string
  text: string
  now?: string
  expect?: { title: string; project: string | null; priority: string; due_date: string | null }
  expect_error?: string
}

const cases = table.cases as Case[]

describe('parseQuickAdd (shared table with the Python parser)', () => {
  it('has at least 30 cases', () => {
    expect(cases.length).toBeGreaterThanOrEqual(30)
  })

  it.each(cases.map((c) => [c.name, c] as const))('%s', (_name, c) => {
    const today = dateInZone(new Date(c.now ?? table.default_now), table.timezone)

    if (c.expect_error) {
      let error: unknown
      try {
        parseQuickAdd(c.text, today)
      } catch (caught) {
        error = caught
      }
      expect(error).toBeInstanceOf(QuickParseError)
      expect((error as QuickParseError).code).toBe(c.expect_error)
      return
    }

    const parsed = parseQuickAdd(c.text, today)
    expect({
      title: parsed.title,
      project: parsed.project,
      priority: parsed.priority,
      due_date: parsed.dueDate,
    }).toEqual(c.expect)
  })
})

describe('dateInZone', () => {
  it('uses the given timezone, not the device one', () => {
    const instant = new Date('2026-12-03T14:30:00Z')
    expect(dateInZone(instant, 'Australia/Sydney')).toBe('2026-12-04')
    expect(dateInZone(instant, 'UTC')).toBe('2026-12-03')
  })
})
