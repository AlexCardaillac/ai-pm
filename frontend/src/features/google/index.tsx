import type { FeatureManifest } from '../types.ts'
import { GooglePanel } from './GooglePanel.tsx'

/** Google Calendar: no screens of its own, a panel in Settings, and the agent's calendar tools. */
export const google: FeatureManifest = {
  name: 'google',
  routes: [],
  navItems: [],
  settingsPanel: GooglePanel,
}
