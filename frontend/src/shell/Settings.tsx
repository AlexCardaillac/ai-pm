import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'

import { api } from '../api/client.ts'
import { NotificationHistory } from './NotificationHistory.tsx'
import { NotificationSettings } from './NotificationSettings.tsx'
import { useEnabledFeatures } from './enabledFeatures.ts'

/** Shell settings: notifications, the features' panels (chat usage, Google, briefing), install help, log out. */
export default function Settings() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const panels = useEnabledFeatures().flatMap((feature) =>
    feature.settingsPanel ? [{ name: feature.name, Panel: feature.settingsPanel }] : [],
  )

  async function logOut() {
    await api.POST('/api/auth/logout')
    queryClient.clear()
    // Don't leave task lists readable offline after signing out.
    await globalThis.caches?.delete('api')
    await navigate('/login', { replace: true })
  }

  return (
    <div className="flex flex-col gap-6 py-6">
      <h1 className="text-2xl font-bold">Settings</h1>
      <NotificationSettings />
      {panels.map(({ name, Panel }) => (
        <section key={name}>
          <Panel />
        </section>
      ))}
      <NotificationHistory />
      <section className="flex flex-col gap-2 text-sm">
        <h2 className="font-semibold">Install on your phone</h2>
        <p>iPhone: open in Safari, tap Share, then Add to Home Screen.</p>
        <p>Android: open in Chrome, tap ⋮, then Install app.</p>
      </section>
      <button
        type="button"
        onClick={logOut}
        className="min-h-12 rounded-xl border border-zinc-300 font-semibold dark:border-zinc-700"
      >
        Log out
      </button>
      <p className="text-center text-xs text-zinc-500">AI PM {__APP_VERSION__}</p>
    </div>
  )
}
