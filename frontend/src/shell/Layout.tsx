import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo } from 'react'
import { NavLink, Navigate, Outlet, useLocation, useMatches, useNavigate } from 'react-router'

import { onUnauthorized } from '../api/client.ts'
import type { FeatureManifest, RouteHandle } from '../features/types.ts'
import { onOutboxDrop, startOutbox } from '../lib/outbox.ts'
import { meQueryKey, useAuth } from './auth.ts'
import { useEnabledFeatures } from './enabledFeatures.ts'
import { useOnline } from './online.ts'
import { onOpenUrl } from './push.ts'
import { TodayCardsContext } from './todayCardsContext.ts'
import { useToast } from './useToast.ts'

/** What the enabled features add to the frame: tabs, Today cards and the floating button. */
function frameParts(features: FeatureManifest[]) {
  return {
    navItems: features
      .flatMap((feature) => feature.navItems)
      .concat([{ to: '/settings', label: 'Settings', icon: '⚙︎', order: 100 }])
      .sort((a, b) => a.order - b.order),
    todayCards: features.flatMap((feature) => feature.todayCards ?? []),
    FloatingAction: features.find((feature) => feature.floatingAction)?.floatingAction,
  }
}

function hidesFloatingAction(handle: unknown): boolean {
  return typeof handle === 'object' && handle !== null && (handle as RouteHandle).hideFloatingAction === true
}

/** The signed-in frame: content, the feature's floating button and the bottom navigation. */
export default function Layout() {
  const auth = useAuth()
  const online = useOnline()
  const location = useLocation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()
  const hideFloatingAction = useMatches().some((match) => hidesFloatingAction(match.handle))
  const features = useEnabledFeatures({ ask: auth !== 'checking' && auth !== 'signed-out' })
  const { navItems, todayCards, FloatingAction } = useMemo(() => frameParts(features), [features])

  useEffect(() => startOutbox(), [])

  // A tapped push routes the open app to its screen (src/sw.ts), without a reload.
  useEffect(() => onOpenUrl((url) => void navigate(url)), [navigate])

  useEffect(
    () =>
      onOutboxDrop(({ error }) =>
        toast.show({ message: `Not saved: ${error.message}`, duration: 0 }),
      ),
    [toast],
  )

  useEffect(
    () =>
      onUnauthorized(() => {
        queryClient.removeQueries({ queryKey: meQueryKey })
        void navigate(`/login?next=${encodeURIComponent(location.pathname + location.search)}`)
      }),
    [queryClient, navigate, location],
  )

  if (auth === 'checking') return null
  if (auth === 'signed-out') {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }

  return (
    <div className="mx-auto flex min-h-dvh max-w-xl flex-col pt-[env(safe-area-inset-top)]">
      {!online && (
        <p className="bg-amber-100 px-4 py-2 text-center text-sm text-amber-900 dark:bg-amber-900 dark:text-amber-100">
          Offline. New tasks are kept and sent when you reconnect.
        </p>
      )}
      <main className="flex-1 px-4 pb-[calc(9rem+env(safe-area-inset-bottom))]">
        <TodayCardsContext value={todayCards}>
          <Outlet />
        </TodayCardsContext>
      </main>
      {FloatingAction && !hideFloatingAction && <FloatingAction />}
      <nav className="fixed inset-x-0 bottom-0 z-30 border-t border-zinc-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95">
        <ul className="mx-auto flex max-w-xl">
          {navItems.map((item) => (
            <li key={item.to} className="flex-1">
              <NavLink
                to={item.to}
                className={({ isActive }) =>
                  `flex min-h-14 flex-col items-center justify-center text-xs ${isActive ? 'font-semibold text-sky-600 dark:text-sky-400' : 'text-zinc-500'}`
                }
              >
                <span aria-hidden="true" className="text-lg leading-none">
                  {item.icon}
                </span>
                {item.label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  )
}
