import { expect, test as setup } from '@playwright/test'

import { E2E_PASSWORD } from './helpers.ts'

// Log in once and share the session cookie with every test (the login is rate limited).
setup('log in', async ({ page }) => {
  await page.goto('/today')
  await expect(page).toHaveURL(/\/login/)

  await page.getByLabel('Password').fill('wrong')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toHaveText('Wrong password.')

  await page.getByLabel('Password').fill(E2E_PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page).toHaveURL(/\/today$/)
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible()

  await page.context().storageState({ path: 'e2e/.auth/state.json' })
})
