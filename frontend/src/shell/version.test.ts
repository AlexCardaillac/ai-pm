import { describe, expect, it } from 'vitest'

import { versionLabel } from './version.ts'

describe('versionLabel', () => {
  it('shows the release when the server and the app agree', () => {
    expect(versionLabel({ server: '1.0.3', app: '1.0.3', release: true })).toBe('AI PM 1.0.3')
  })

  it('marks a build made outside a release', () => {
    expect(versionLabel({ server: '0.1.0', app: '0.1.0', release: false })).toBe('AI PM 0.1.0 (dev)')
  })

  it("adds the app's version when it differs from the server's", () => {
    expect(versionLabel({ server: '1.0.4', app: '1.0.3', release: true })).toBe('AI PM 1.0.4 · app 1.0.3')
  })

  it("falls back to the app's version while the server is unknown (offline)", () => {
    expect(versionLabel({ server: null, app: '1.0.3', release: true })).toBe('AI PM 1.0.3')
  })
})
