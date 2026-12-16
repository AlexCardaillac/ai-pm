// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'

import { THEME_KEY, applyTheme, storedTheme } from './theme.ts'

function bars(): string[] {
  return [...document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')].map((m) => m.content)
}

beforeEach(() => {
  localStorage.clear()
  delete document.documentElement.dataset.theme
  document.head.innerHTML = `
    <meta name="theme-color" media="(prefers-color-scheme: light)" content="#fdf6f5" />
    <meta name="theme-color" media="(prefers-color-scheme: dark)" content="#15110f" />`
})

describe('theme', () => {
  it('follows the system when nothing is saved, or the value is unknown', () => {
    expect(storedTheme()).toBe('system')
    localStorage.setItem(THEME_KEY, 'purple')
    expect(storedTheme()).toBe('system')
  })

  it('saves a chosen theme and sets it on <html> and the browser bar', () => {
    applyTheme('dark')
    expect(storedTheme()).toBe('dark')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(bars()).toEqual(['#15110f', '#15110f'])
  })

  it('going back to System forgets the choice and restores both bar colours', () => {
    applyTheme('light')
    applyTheme('system')
    expect(localStorage.getItem(THEME_KEY)).toBeNull()
    expect(document.documentElement.dataset.theme).toBeUndefined()
    expect(bars()).toEqual(['#fdf6f5', '#15110f'])
  })

  it('falls back to the system when storage is blocked', () => {
    const blocked = {
      getItem: () => {
        throw new Error('SecurityError')
      },
    }
    expect(storedTheme(blocked)).toBe('system')
  })
})
