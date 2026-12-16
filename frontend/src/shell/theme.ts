// The colour theme: follow the system, or always light or dark. Chosen in Settings, kept on this
// device. public/theme.js applies it before the first paint; index.css picks the colours.
import { useState } from 'react'

export type Theme = 'system' | 'light' | 'dark'

export const THEME_KEY = 'aipm.theme' // also in public/theme.js

/** The browser bar colour, the canvas of each theme (index.html, vite.config.ts). */
const BAR = { light: '#fdf6f5', dark: '#15110f' } as const

export function storedTheme(storage: Pick<Storage, 'getItem'> = localStorage): Theme {
  try {
    const value = storage.getItem(THEME_KEY)
    return value === 'light' || value === 'dark' ? value : 'system'
  } catch {
    return 'system'
  }
}

/** Save the choice and apply it to the page: data-theme on <html> and the browser bar colour. */
export function applyTheme(theme: Theme, doc: Document = document, storage: Storage = localStorage) {
  try {
    if (theme === 'system') storage.removeItem(THEME_KEY)
    else storage.setItem(THEME_KEY, theme)
  } catch {
    // Storage blocked: the choice lasts until the page closes.
  }
  if (theme === 'system') delete doc.documentElement.dataset.theme
  else doc.documentElement.dataset.theme = theme
  // One theme-color tag per scheme (media=...): an override sets both to its own colour.
  for (const meta of doc.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
    const scheme = meta.getAttribute('media')?.includes('dark') ? 'dark' : 'light'
    meta.content = BAR[theme === 'system' ? scheme : theme]
  }
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState(storedTheme)
  return [
    theme,
    (next) => {
      applyTheme(next)
      setTheme(next)
    },
  ]
}
