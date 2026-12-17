// Notification settings and history against the e2e API, which runs the worker's scheduler
// in-process with no VAPID keys: rules fire and pushes are recorded as failed ("Push isn't
// set up"), so nothing is sent anywhere. A real push is checked on the owner's phone.
import { type Page, expect, test } from '@playwright/test'

import { unique } from './helpers.ts'

async function setQuietHours(page: Page, start: string, end: string): Promise<void> {
  await page.goto('/settings')
  await page.getByLabel('Quiet hours start').fill(start)
  await page.getByLabel('Quiet hours end').fill(end)
  await page.getByRole('button', { name: 'Save quiet hours' }).click()
  await expect(page.getByRole('button', { name: 'Save quiet hours' })).toHaveCount(0)
}

/** Flip a rule switch and wait for the save. The switch flips at once, before the PATCH
 * returns, so a reload or navigation straight after it can cancel the save. */
async function setRule(page: Page, label: string, enabled: boolean): Promise<void> {
  const saved = page.waitForResponse(
    (response) => response.url().endsWith('/api/settings') && response.request().method() === 'PATCH',
  )
  const control = page.getByRole('switch', { name: label })
  await (enabled ? control.check() : control.uncheck())
  expect((await saved).ok()).toBe(true)
}

test('quiet hours and rule switches are saved', async ({ page }) => {
  await page.goto('/settings')
  await expect(page.getByText('Times are in Australia/Sydney')).toBeVisible()
  await expect(page.getByRole('switch', { name: 'Task reminders' })).toBeChecked()
  await setRule(page, 'Task reminders', false)
  await page.reload()
  await expect(page.getByRole('switch', { name: 'Task reminders' })).not.toBeChecked()
  await setRule(page, 'Task reminders', true)

  await setQuietHours(page, '22:00', '06:30')
  await expect(page.getByText('Quiet from 22:00 to 06:30.')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Quiet hours start')).toHaveValue('22:00')
  await expect(page.getByLabel('Quiet hours end')).toHaveValue('06:30')
})

test('an approval push shows in the history and opens its approval', async ({ page }) => {
  await setQuietHours(page, '00:00', '00:00') // off, whatever the time of the run
  const title = unique('Push me')
  await page.goto('/chat/new')
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.fill(`add ${title}`)
  await box.press('Enter')
  await expect(page.locator('[data-role="assistant"]').last()).toContainText('Added')
  await box.fill(`delete ${title}`)
  // Send stays disabled until the first answer's stream has closed: Enter before that sends nothing.
  await expect(page.getByRole('button', { name: 'Send' })).toBeEnabled()
  await box.press('Enter')
  await expect(page.getByRole('region', { name: 'Approval needed' })).toBeVisible()
  const thread = new URL(page.url()).pathname.split('/').pop() ?? ''

  // The worker polls events every 5 s.
  const item = page.locator('li[data-status]').filter({ hasText: `Approve: Delete "${title}"` })
  await expect(async () => {
    await page.goto('/settings')
    await expect(item).toBeVisible({ timeout: 1000 })
  }).toPass({ timeout: 20_000 })
  await expect(item).toHaveAttribute('data-status', 'failed')
  await expect(item).toContainText("Push isn't set up")

  await item.getByRole('link').click()
  await expect(page).toHaveURL(new RegExp(`/approvals#${thread}$`))
  const highlighted = page.locator('[data-highlighted]')
  await expect(highlighted).toHaveCount(1)
  await expect(highlighted).toContainText(title)
})

test('Enable push says what is missing on the server', async ({ page }) => {
  // Headless Chromium reports notification permission as denied whatever is granted, so
  // stand in for the permission prompt; everything after it (key, subscribe) is the app's.
  await page.addInitScript(() => {
    Object.defineProperty(Notification, 'permission', { get: () => 'default' })
    Notification.requestPermission = () => Promise.resolve('granted')
  })
  await page.goto('/settings')
  await expect(page.getByTestId('push-state')).toHaveText('Push is off for this device.')
  await page.getByRole('button', { name: 'Enable push' }).click()
  await expect(page.getByRole('alert')).toContainText("Push isn't set up")
})

test("Settings shows the API's version, marked dev outside a release", async ({ page }) => {
  const health = (await (await page.request.get('/api/health')).json()) as { version: string }
  await page.goto('/settings')
  await expect(page.getByTestId('app-version')).toHaveText(`AI PM ${health.version} (dev)`)
})

test('the theme chosen in Settings applies at once and survives a reload', async ({ page }) => {
  const canvas = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
  await page.goto('/settings')
  const light = await canvas() // the e2e browser's system scheme is light

  await page.getByText('Dark', { exact: true }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  expect(await canvas()).toBe('rgb(21, 17, 15)')

  await page.reload()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await expect(page.getByRole('radio', { name: 'Dark' })).toBeChecked()
  expect(await canvas()).toBe('rgb(21, 17, 15)')

  await page.getByText('System', { exact: true }).click()
  await expect(page.locator('html')).not.toHaveAttribute('data-theme')
  expect(await canvas()).toBe(light)
})
