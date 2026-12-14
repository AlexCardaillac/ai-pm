import { describe, expect, it } from 'vitest'

import type { Task, TodayView } from '../../api/client.ts'
import { greeting, summaryHeadline, summaryStats } from './summary.ts'

function task(id: number, title: string): Task {
  return {
    id,
    client_id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
    title,
    notes: '',
    project: null,
    project_id: null,
    status: 'todo',
    priority: 'medium',
    due_date: null,
    remind_at: null,
    source: 'quick_add',
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
    completed_at: null,
    depends_on: [],
    blocked_by: [],
  }
}

function view(parts: Partial<Omit<TodayView, 'date'>>): TodayView {
  return { date: '2026-12-14', overdue: [], due_today: [], in_progress: [], blocked: [], up_next: [], ...parts }
}

describe('Today summary', () => {
  it('counts overdue, due today and in progress, in that order', () => {
    const stats = summaryStats(
      view({ overdue: [task(1, 'a')], due_today: [task(2, 'b'), task(3, 'c')], blocked: [task(4, 'd')] }),
    )
    expect(stats.map((stat) => [stat.section, stat.count])).toEqual([
      ['overdue', 1],
      ['due_today', 2],
      ['in_progress', 0],
    ])
  })

  it('suggests the first overdue task, then today, then in progress, then up next', () => {
    expect(summaryHeadline(view({ overdue: [task(1, 'Late')], due_today: [task(2, 'Now')] }))).toBe(
      'Start with: Late',
    )
    expect(summaryHeadline(view({ due_today: [task(2, 'Now')], up_next: [task(3, 'Soon')] }))).toBe(
      'Start with: Now',
    )
    expect(summaryHeadline(view({ up_next: [task(3, 'Soon')] }))).toBe('Start with: Soon')
  })

  it('says the day is clear when nothing is listed', () => {
    expect(summaryHeadline(view({ blocked: [task(4, 'Stuck')] }))).toBe('Nothing planned. Enjoy the quiet.')
  })
})

describe('greeting', () => {
  // 2026-12-14 in Sydney is UTC+11.
  it.each([
    ['2026-12-13T19:30:00Z', 'Good morning'], // 06:30
    ['2026-12-14T00:59:00Z', 'Good morning'], // 11:59
    ['2026-12-14T01:00:00Z', 'Good afternoon'], // 12:00
    ['2026-12-14T07:00:00Z', 'Good evening'], // 18:00
    ['2026-12-14T16:00:00Z', 'Good evening'], // 03:00
  ])('at %s in Sydney says %s', (instant, expected) => {
    expect(greeting(new Date(instant), 'Australia/Sydney')).toBe(expected)
  })
})
