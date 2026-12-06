import type { FeatureManifest } from '../types.ts'
import { BriefingCard } from './BriefingCard.tsx'
import { BriefingPanel } from './BriefingPanel.tsx'

/** The morning briefing: a card on Today and its section in Settings. */
export const briefing: FeatureManifest = {
  name: 'briefing',
  routes: [],
  navItems: [],
  settingsPanel: BriefingPanel,
  todayCards: [BriefingCard],
}
