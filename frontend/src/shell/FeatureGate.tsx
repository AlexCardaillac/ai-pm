import { Navigate, Outlet } from 'react-router'

import { homePath, useEnabledFeatures } from './enabledFeatures.ts'

/** Wraps one feature's routes: a disabled feature's screen redirects to the first tab. */
export function FeatureGate({ name }: { name: string }) {
  const enabled = useEnabledFeatures()
  if (enabled.some((feature) => feature.name === name)) return <Outlet />
  return <Navigate to={homePath(enabled)} replace />
}
