// The app shows only the features the server runs (GET /api/features, from FEATURES in its
// .env). The e2e API runs them all, so these tests answer /api/features themselves. The
// service worker is blocked so page.route sees the request.
import { expect, test } from '@playwright/test'

test.use({ serviceWorkers: 'block' })

test('every feature shows when the server runs them all', async ({ page }) => {
  await page.goto('/settings')
  const nav = page.getByRole('navigation')
  await expect(nav.getByRole('link', { name: 'Chat' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Google Calendar' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Morning briefing' })).toBeVisible()
})

test("a feature the server doesn't run is hidden and its screens redirect", async ({ page }) => {
  await page.route('**/api/features', (route) => route.fulfill({ json: { enabled: ['tasks', 'push'] } }))

  await page.goto('/settings')
  await expect(page.getByRole('heading', { name: 'Notifications' }).first()).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Google Calendar' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Morning briefing' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Assistant usage today' })).toHaveCount(0)

  const nav = page.getByRole('navigation')
  await expect(nav.getByRole('link', { name: 'Today' })).toBeVisible()
  await expect(nav.getByRole('link', { name: 'Chat' })).toHaveCount(0)

  await page.goto('/chat')
  await expect(page).toHaveURL(/\/today$/)
  await expect(page.getByRole('heading', { name: 'Morning briefing' })).toHaveCount(0)
})
