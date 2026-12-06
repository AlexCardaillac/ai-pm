import { expect, it } from 'vitest'

import { hhmm, statusLabel } from './notifications.ts'

it('shows times as HH:MM', () => {
  expect(hhmm('21:30:00')).toBe('21:30')
})

it('says why a notification did or did not buzz', () => {
  expect(statusLabel({ status: 'sent', hold_reason: null, error: null })).toBe('Sent')
  expect(statusLabel({ status: 'pending', hold_reason: 'quiet_hours', error: null })).toBe('Held: quiet hours')
  expect(statusLabel({ status: 'pending', hold_reason: 'daily_limit', error: null })).toBe(
    'Held for the briefing (daily limit)',
  )
  expect(statusLabel({ status: 'summarized', hold_reason: 'daily_limit', error: null })).toBe('Sent in the briefing')
  expect(statusLabel({ status: 'summarized', hold_reason: null, error: null })).toBe('Sent in a summary')
  expect(statusLabel({ status: 'failed', hold_reason: null, error: 'No device has push turned on' })).toBe(
    'Failed: No device has push turned on',
  )
})
