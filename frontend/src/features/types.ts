// The frontend half of a feature module (docs/PLAN.md, Feature modules). The shell reads only
// these manifests, through src/features/index.ts, and never imports a feature directly.
import type { ComponentType, ReactNode } from 'react'
import type { RouteObject } from 'react-router'

import type { Task } from '../api/client.ts'

export interface NavItem {
  to: string
  label: string
  icon: ReactNode
  /** Lower comes first in the bottom navigation. */
  order: number
}

export interface FeatureManifest {
  name: string
  /** Routes rendered inside the signed-in layout. */
  routes: RouteObject[]
  navItems: NavItem[]
  /** A section of the Settings screen. */
  settingsPanel?: ComponentType
  /** Small markers a feature adds to task rows (for example "in calendar"). */
  taskBadges?: ComponentType<{ task: Task }>[]
  /** The floating button shown on every screen (tasks: quick add). At most one feature. */
  floatingAction?: ComponentType
}
