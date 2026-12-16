import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'

import { api } from '../api/client.ts'
import { PageHeader } from '../ui/PageHeader.tsx'
import { button, card } from '../ui/styles.ts'
import { NotificationHistory } from './NotificationHistory.tsx'
import { NotificationSettings } from './NotificationSettings.tsx'
import { ThemeSettings } from './ThemeSettings.tsx'
import { useEnabledFeatures } from './enabledFeatures.ts'
import { useServerVersion, versionLabel } from './version.ts'

/** Shell settings: notifications, appearance, the features' panels (chat usage, Google, briefing), install help, log out. */
export default function Settings() {
  const navigate = useNavigate()
  const serverVersion = useServerVersion()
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
    <div className="flex flex-col gap-4 py-6">
      <PageHeader title="Settings" />
      <div className={`${card} p-5`}>
        <NotificationSettings />
      </div>
      <div className={`${card} p-5`}>
        <ThemeSettings />
      </div>
      {panels.map(({ name, Panel }) => (
        <section key={name} className={`${card} p-5`}>
          <Panel />
        </section>
      ))}
      <div className={`${card} p-5`}>
        <NotificationHistory />
      </div>
      <section className={`${card} flex flex-col gap-2 p-5 text-sm`}>
        <h2 className="font-display text-2xl font-normal">Install on your phone</h2>
        <p>iPhone: open in Safari, tap Share, then Add to Home Screen.</p>
        <p>Android: open in Chrome, tap ⋮, then Install app.</p>
      </section>
      <button type="button" onClick={logOut} className={button('secondary')}>
        Log out
      </button>
      <p data-testid="app-version" className="text-center text-xs text-muted">
        {versionLabel({ server: serverVersion, app: __APP_VERSION__, release: __APP_RELEASE__ })}
      </p>
    </div>
  )
}
