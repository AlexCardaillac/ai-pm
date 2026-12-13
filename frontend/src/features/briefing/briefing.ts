// Server state for the morning briefing card and its Settings section.
import { useQuery } from '@tanstack/react-query'

import { type Schemas, api, unwrap } from '../../api/client.ts'

export type Briefing = Schemas['BriefingOut']
export type BriefingToday = Schemas['BriefingToday']

export const briefingKeys = {
  today: ['briefing', 'today'] as const,
  settings: ['briefing', 'settings'] as const,
}

export function useBriefingToday() {
  return useQuery({ queryKey: briefingKeys.today, queryFn: () => unwrap(api.GET('/api/briefing/today')) })
}

export function useBriefingSettings() {
  return useQuery({ queryKey: briefingKeys.settings, queryFn: () => unwrap(api.GET('/api/briefing/settings')) })
}

/** Who wrote it, for the card's footer. */
export function sourceLabel(briefing: Pick<Briefing, 'source' | 'model'>): string {
  switch (briefing.source) {
    case 'template':
      return 'Written without a model (template)'
    case 'planning':
    case 'routine':
    case 'fallback':
      return `Written by ${briefing.model ?? `the ${briefing.source} model`}`
  }
}

/** The card shows today's briefing until it is dismissed. */
export function visibleBriefing(today: BriefingToday | undefined): Briefing | null {
  const briefing = today?.briefing
  return briefing && !briefing.dismissed ? briefing : null
}
