import { describe, expect, it } from 'vitest'

import { OPEN_URL_MESSAGE, isOpenUrlMessage, parsePushPayload, pickWindow, safePath } from './pushMessage.ts'

describe('parsePushPayload', () => {
  it('reads the backend payload', () => {
    const data = JSON.stringify({ title: 'Due tomorrow', body: 'Fits', url: '/today', tag: 'tasks.due_tomorrow' })
    expect(parsePushPayload(data)).toEqual({
      title: 'Due tomorrow',
      body: 'Fits',
      url: '/today',
      tag: 'tasks.due_tomorrow',
    })
  })

  it('falls back for missing or broken data', () => {
    expect(parsePushPayload(null)).toEqual({ title: 'AI PM', body: '', url: '/today', tag: 'aipm' })
    expect(parsePushPayload('plain words').body).toBe('plain words')
    expect(parsePushPayload('{"title": 3}').title).toBe('AI PM')
  })

  it('never opens another site', () => {
    expect(parsePushPayload(JSON.stringify({ url: 'https://evil.example' })).url).toBe('/today')
    expect(safePath('//evil.example/x')).toBe('/today')
    expect(safePath('/approvals#abc')).toBe('/approvals#abc')
  })
})

describe('pickWindow', () => {
  const origin = 'https://app.example'
  it('prefers a focused window of ours', () => {
    const windows = [
      { url: 'https://other.example/', focused: true },
      { url: `${origin}/today`, focused: false },
      { url: `${origin}/chat`, focused: true },
    ]
    expect(pickWindow(windows, origin)?.url).toBe(`${origin}/chat`)
  })

  it('takes any window of ours, or none', () => {
    expect(pickWindow([{ url: `${origin}/today`, focused: false }], origin)?.url).toBe(`${origin}/today`)
    expect(pickWindow([{ url: 'https://other.example/', focused: true }], origin)).toBeUndefined()
  })
})

it('recognizes the open-url message', () => {
  expect(isOpenUrlMessage({ type: OPEN_URL_MESSAGE, url: '/approvals' })).toBe(true)
  expect(isOpenUrlMessage({ type: 'SKIP_WAITING' })).toBe(false)
  expect(isOpenUrlMessage(null)).toBe(false)
})
