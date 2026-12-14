import { describe, expect, it } from 'vitest'

import type { FeatureManifest } from '../features/types.ts'
import { enabledManifests, homePath } from './enabledFeatures.ts'

const manifest = (name: string, to: string, order: number): FeatureManifest => ({
  name,
  routes: [],
  navItems: [{ to, label: name, icon: '•', order }],
})
const tasks = manifest('tasks', '/today', 10)
const chat = manifest('chat', '/chat', 20)
const google: FeatureManifest = { name: 'google', routes: [], navItems: [] }
const all = [tasks, chat, google]

describe('enabledManifests', () => {
  it('keeps only what the server runs, in the app order', () => {
    expect(enabledManifests(all, ['google', 'tasks', 'push'])).toEqual([tasks, google])
  })

  it('shows everything while the answer is unknown', () => {
    expect(enabledManifests(all, undefined)).toEqual(all)
  })

  it('shows nothing when the server runs none of them', () => {
    expect(enabledManifests(all, ['push'])).toEqual([])
  })
})

describe('homePath', () => {
  it('is the first tab', () => {
    expect(homePath([chat, tasks])).toBe('/today')
  })

  it('is Settings when no enabled feature has a tab', () => {
    expect(homePath([google])).toBe('/settings')
  })
})
