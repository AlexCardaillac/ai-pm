// Which features the server runs (FEATURES in its .env), so the shell shows only their screens.
import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'

import { api, unwrap } from '../api/client.ts'
import { features } from '../features/index.ts'
import type { FeatureManifest } from '../features/types.ts'

export const featuresQueryKey = ['features'] as const

/**
 * The manifests the server has enabled, in the app's order. While that isn't known (loading,
 * or offline with nothing cached) every feature shows, as before: this only hides screens, and
 * the server refuses a disabled feature's requests anyway.
 */
export function enabledManifests(
  all: readonly FeatureManifest[],
  enabled: readonly string[] | undefined,
): FeatureManifest[] {
  return enabled ? all.filter((feature) => enabled.includes(feature.name)) : [...all]
}

/** Where to send someone who opened a disabled feature's screen: the first tab, or Settings. */
export function homePath(enabled: readonly FeatureManifest[]): string {
  const first = enabled.flatMap((feature) => feature.navItems).sort((a, b) => a.order - b.order)[0]
  return first?.to ?? '/settings'
}

/** The enabled features. `ask: false` (signed out, or still checking) doesn't call the server. */
export function useEnabledFeatures({ ask = true }: { ask?: boolean } = {}): FeatureManifest[] {
  const { data } = useQuery({
    queryKey: featuresQueryKey,
    queryFn: () => unwrap(api.GET('/api/features')),
    enabled: ask,
    staleTime: 5 * 60_000,
  })
  return useMemo(() => enabledManifests(features, data?.enabled), [data])
}
