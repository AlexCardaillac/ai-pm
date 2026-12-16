// Phone screenshots of every screen, light and dark, for reviewing the design. Not a test:
// skipped unless AIPM_SCREENSHOTS is set. Writes to frontend/screenshots/ (git-ignored).
//   PowerShell: $env:AIPM_SCREENSHOTS = '1'; just e2e screenshots
import { type Page, expect, test } from '@playwright/test'

import { unique } from './helpers.ts'

test.skip(!process.env.AIPM_SCREENSHOTS, 'Set AIPM_SCREENSHOTS=1 to take design screenshots.')

const SCHEMES = ['light', 'dark'] as const

async function shoot(page: Page, name: string): Promise<void> {
  for (const colorScheme of SCHEMES) {
    await page.emulateMedia({ colorScheme })
    await page.waitForTimeout(150)
    await page.screenshot({ path: `screenshots/${name}-${colorScheme}.png` })
  }
  await page.emulateMedia({ colorScheme: 'light' })
}

/** A few tasks across the Today sections, through the API like the app does. */
async function seed(page: Page): Promise<{ project: string; taskId: number }> {
  const origin = new URL(page.url()).origin
  const headers = { Origin: origin }
  const view = await (await page.request.get('/api/views/today')).json()
  const today: string = view.date
  const day = (offset: number) => {
    const date = new Date(`${today}T00:00:00Z`)
    date.setUTCDate(date.getUTCDate() + offset)
    return date.toISOString().slice(0, 10)
  }
  const project = `thesis${Math.random().toString(36).slice(2, 5)}`
  const tasks = [
    { title: 'Reply to the reviewers', project, priority: 'high', due_date: day(-1) },
    { title: 'Rerun the K-fits', project, priority: 'medium', due_date: today },
    { title: 'Book the dentist', priority: 'low', due_date: today },
    { title: 'Update the figures', project, priority: 'medium', status: 'in_progress' },
    { title: 'Send the draft to Sam', project, priority: 'high', due_date: day(3) },
  ]
  let taskId = 0
  for (const task of tasks) {
    const response = await page.request.post('/api/tasks', { data: task, headers })
    expect(response.ok()).toBe(true)
    taskId ||= (await response.json()).id
  }
  return { project, taskId }
}

test('design screenshots', async ({ page }) => {
  test.setTimeout(120_000)
  await page.goto('/today')
  const { project, taskId } = await seed(page)

  await page.reload()
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible()
  await shoot(page, '01-today')

  await page.getByRole('textbox', { name: 'New task' }).click()
  await page.getByRole('textbox', { name: 'New task' }).fill('Write the abstract #thesis !h fri')
  await shoot(page, '02-quick-add')
  await page.keyboard.press('Escape')

  await page.goto(`/tasks/${taskId}`)
  await expect(page.getByLabel('Notes')).toBeVisible()
  await shoot(page, '03-task')

  await page.goto('/projects')
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible()
  await shoot(page, '04-projects')

  await page.goto(`/projects/${project}`)
  await shoot(page, '05-project')

  await page.goto('/chat/new')
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeVisible()
  await shoot(page, '06-chat-new')

  await page.getByRole('textbox', { name: 'Message' }).fill(`add ${unique('Call the printer')}`)
  await page.getByRole('button', { name: 'Send' }).click()
  await expect(page.locator('[data-role="assistant"]').last()).toContainText('Added')
  await shoot(page, '07-chat-thread')

  await page.goto('/chat')
  await shoot(page, '08-chat-list')

  await page.goto('/settings')
  await expect(page.getByRole('heading', { name: 'Notifications', exact: true })).toBeVisible()
  await shoot(page, '09-settings')

  await page.context().clearCookies()
  await page.goto('/login')
  await expect(page.getByLabel('Password')).toBeVisible()
  await shoot(page, '10-login')
})
