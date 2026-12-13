import { expect, test } from '@playwright/test'

import { waitForServiceWorker } from './helpers.ts'

// Chrome's own installability check (manifest, icons, service worker, secure context).
// localhost counts as secure; on the phone the same build is served over HTTPS.
test('Chrome finds the app installable', async ({ page }) => {
  await page.goto('/today')
  await waitForServiceWorker(page)
  const cdp = await page.context().newCDPSession(page)

  const manifest = await cdp.send('Page.getAppManifest')
  const { installabilityErrors } = await cdp.send('Page.getInstallabilityErrors')

  expect(manifest.errors).toEqual([])
  expect(installabilityErrors).toEqual([])
})
