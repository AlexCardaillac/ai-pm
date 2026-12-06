// The Google panel in Settings against the e2e API, which has a fake OAuth client and no way
// to swap a code for tokens. Google's consent page is intercepted, so nothing leaves the
// machine; the real connect is checked on the owner's phone.
import { expect, test } from '@playwright/test'

test('Google shows as not connected, and Connect goes to the calendar-only consent page', async ({ page }) => {
  await page.route('https://accounts.google.com/**', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<h1>Fake Google consent</h1>' }),
  )
  await page.goto('/settings')
  await expect(page.getByTestId('google-status')).toHaveText('Not connected')

  await page.getByRole('button', { name: 'Connect Google' }).click()
  await expect(page.getByRole('heading', { name: 'Fake Google consent' })).toBeVisible()
  const consent = new URL(page.url())
  expect(consent.origin + consent.pathname).toBe('https://accounts.google.com/o/oauth2/v2/auth')
  expect(consent.searchParams.get('scope')).toBe('https://www.googleapis.com/auth/calendar.events')
  expect(consent.searchParams.get('redirect_uri')).toBe('http://localhost:4174/api/google/callback')
})

test("coming back from Google says how it went, then tidies the address", async ({ page }) => {
  await page.goto('/api/google/callback?error=access_denied')
  await expect(page).toHaveURL(/\/settings$/)
  await expect(page.getByRole('status').filter({ hasText: 'Google access was not granted.' })).toBeVisible()

  await page.goto('/api/google/callback?state=made-up&code=fake')
  await expect(page).toHaveURL(/\/settings$/)
  await expect(page.getByRole('status').filter({ hasText: "Google didn't connect" })).toBeVisible()
  await expect(page.getByTestId('google-status')).toHaveText('Not connected')
})

test('working hours are saved', async ({ page }) => {
  await page.goto('/settings')
  await page.getByLabel('Working hours end').fill('16:00')
  await page.getByRole('button', { name: 'Sat' }).click()
  await page.getByRole('button', { name: 'Save working hours' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Working hours saved.' })).toBeVisible()

  await page.reload()
  await expect(page.getByLabel('Working hours end')).toHaveValue('16:00')
  await expect(page.getByRole('button', { name: 'Sat' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Sun' })).toHaveAttribute('aria-pressed', 'false')

  // Put the defaults back for the other tests.
  await page.getByLabel('Working hours end').fill('17:30')
  await page.getByRole('button', { name: 'Sat' }).click()
  await page.getByRole('button', { name: 'Save working hours' }).click()
  await expect(page.getByRole('button', { name: 'Save working hours' })).toHaveCount(0)
})
