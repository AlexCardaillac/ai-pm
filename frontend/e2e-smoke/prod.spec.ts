import { type Page, expect, test } from '@playwright/test'

import { quickAdd, row, unique, waitForServiceWorker } from '../e2e/helpers.ts'

declare global {
  interface Window {
    cspViolations: string[]
  }
}

/** Record Content-Security-Policy violations from the first script on. */
async function watchCsp(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.cspViolations = []
    document.addEventListener('securitypolicyviolation', (event) => {
      window.cspViolations.push(`${event.violatedDirective} ${event.blockedURI}`)
    })
  })
}

test('the production stack logs in, adds a task and runs under its CSP', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text())
  })
  await watchCsp(page)

  const response = await page.goto('/today')
  expect(response?.headers()['content-security-policy']).toContain("default-src 'self'")
  await expect(page).toHaveURL(/\/login/)
  await page.getByLabel('Password').fill(process.env.SMOKE_PASSWORD ?? '')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible()

  const title = unique('Smoke test')
  await quickAdd(page, `${title} today`)
  await expect(row(page, title)).toBeVisible()
  await waitForServiceWorker(page)

  for (const path of ['/projects', '/chat', '/approvals', '/settings', '/today']) {
    await page.goto(path)
    await expect(page.getByRole('main')).toBeVisible()
  }
  await expect(row(page, title)).toBeVisible()

  expect(await page.evaluate(() => window.cspViolations)).toEqual([])
  // The first /today load is an expected 401 before login.
  expect(consoleErrors.filter((text) => !text.includes('401'))).toEqual([])
})
