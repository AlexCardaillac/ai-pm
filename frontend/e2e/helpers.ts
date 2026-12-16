import { type Page, expect } from '@playwright/test'

/** Matches scripts/e2e_server.py. A throwaway test value, not a secret. */
export const E2E_PASSWORD = 'e2e-password'

/** A title no other test uses, so tests don't depend on each other's data. */
export function unique(label: string): string {
  return `${label} ${Math.random().toString(36).slice(2, 8)}`
}

/** Type into the quick-add field at the top of Today and press Enter. */
export async function quickAdd(page: Page, text: string): Promise<void> {
  if (!new URL(page.url()).pathname.startsWith('/today')) await page.goto('/today')
  const field = page.getByRole('textbox', { name: 'New task' })
  await field.click()
  await expect(field).toBeFocused()
  await field.fill(text)
  await field.press('Enter')
}

/** The Today row for a task (not a pending quick add). */
export function row(page: Page, title: string) {
  return page.locator('li[data-task-id]').filter({ hasText: title })
}

/** Wait until the service worker controls the page, so offline loads use it. */
export async function waitForServiceWorker(page: Page): Promise<void> {
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready
  })
  if (!(await page.evaluate(() => Boolean(navigator.serviceWorker.controller)))) {
    await page.reload()
    await page.waitForFunction(() => Boolean(navigator.serviceWorker.controller))
  }
}
