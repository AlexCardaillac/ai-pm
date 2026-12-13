// The morning briefing against the e2e API: its keyword fake model can't write prose, so the
// briefing falls back to the template, which is the no-LLM path the checklist asks for.
import { expect, test } from '@playwright/test'

test('Send briefing now puts it on Today, where it can be dismissed', async ({ page }) => {
  await page.goto('/settings')
  await page.getByRole('button', { name: 'Send briefing now' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Briefing sent.' })).toBeVisible()
  // It is in the notification history (as failed: the e2e API has no VAPID keys).
  await expect(page.getByRole('listitem').filter({ hasText: 'Morning briefing' }).first()).toBeVisible()

  await page.goto('/today')
  const card = page.getByRole('region', { name: 'Morning briefing' })
  await expect(card).toBeVisible()
  await expect(card.getByTestId('briefing-text')).not.toBeEmpty()
  await expect(card).toContainText('Written')

  await card.getByRole('button', { name: 'Dismiss briefing' }).click()
  await expect(card).toHaveCount(0)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Today' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Morning briefing' })).toHaveCount(0)
})

test('the briefing time is saved', async ({ page }) => {
  await page.goto('/settings')
  await page.getByLabel('Briefing time').fill('06:45')
  await page.getByRole('button', { name: 'Save briefing time' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'The briefing comes at 06:45' })).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Briefing time')).toHaveValue('06:45')

  await page.getByLabel('Briefing time').fill('07:30') // back to the default
  await page.getByRole('button', { name: 'Save briefing time' }).click()
  await expect(page.getByRole('button', { name: 'Save briefing time' })).toHaveCount(0)
})
