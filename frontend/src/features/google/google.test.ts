import { describe, expect, it } from 'vitest'

import { outcomeMessage, toggleDay } from './google.ts'

describe('outcomeMessage', () => {
  it('says what happened on Google', () => {
    expect(outcomeMessage(null)).toBeNull()
    expect(outcomeMessage('connected')).toBe('Google Calendar is connected.')
    expect(outcomeMessage('denied')).toBe('Google access was not granted.')
    expect(outcomeMessage('error')).toMatch(/didn't connect/)
    expect(outcomeMessage('something-else')).toMatch(/didn't connect/)
  })
})

describe('toggleDay', () => {
  it('adds a day in order and removes it again', () => {
    expect(toggleDay([0, 4], 2)).toEqual([0, 2, 4])
    expect(toggleDay([0, 2, 4], 2)).toEqual([0, 4])
  })
})
