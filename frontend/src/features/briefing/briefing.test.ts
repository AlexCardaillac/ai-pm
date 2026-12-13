import { describe, expect, it } from 'vitest'

import { type Briefing, sourceLabel, visibleBriefing } from './briefing.ts'

const briefing: Briefing = {
  id: 1,
  date: '2026-12-07',
  text: 'Grant report first.',
  source: 'planning',
  model: 'gemini-3.8-flash',
  created_at: '2026-12-06T20:30:00Z',
  dismissed: false,
}

describe('sourceLabel', () => {
  it('names the model, or says it is the template', () => {
    expect(sourceLabel(briefing)).toBe('Written by gemini-3.8-flash')
    expect(sourceLabel({ source: 'template', model: null })).toBe('Written without a model (template)')
  })
})

describe('visibleBriefing', () => {
  it('hides a missing or dismissed briefing', () => {
    expect(visibleBriefing(undefined)).toBeNull()
    expect(visibleBriefing({ date: '2026-12-07', briefing: null })).toBeNull()
    expect(visibleBriefing({ date: '2026-12-07', briefing: { ...briefing, dismissed: true } })).toBeNull()
    expect(visibleBriefing({ date: '2026-12-07', briefing })).toBe(briefing)
  })
})
