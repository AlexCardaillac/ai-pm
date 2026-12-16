import { expect, test } from '@playwright/test'

import { quickAdd, row, unique, waitForServiceWorker } from './helpers.ts'

test.beforeEach(async ({ page }) => {
  await page.goto('/today')
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible()
})

test('quick add: the task is in the list within 5 seconds of tapping the field', async ({ page }) => {
  const title = unique('Reply to reviewers')
  const started = Date.now()

  const field = page.getByRole('textbox', { name: 'New task' })
  await field.click()
  await field.fill(`${title} #e2e !h tmr`)
  await expect(page.getByTestId('quick-add-preview')).toContainText(`${title} · #e2e · high · Tomorrow`)
  await field.press('Enter')
  await expect(row(page, title)).toBeVisible()

  expect(Date.now() - started).toBeLessThan(5_000)
  await expect(row(page, title)).toContainText('#e2e')
  await expect(row(page, title)).toContainText('Tomorrow')
})

test('the Add task shortcut focuses the quick-add field', async ({ page }) => {
  await page.goto('/today?add=1')
  await expect(page.getByRole('textbox', { name: 'New task' })).toBeFocused()
  await expect(page).toHaveURL(/\/today$/)
})

test('done: the round button completes the task, Undo brings it back', async ({ page }) => {
  const title = unique('Water plants')
  await quickAdd(page, `${title} today`)
  await expect(row(page, title)).toBeVisible()

  await page.getByRole('button', { name: `Mark "${title}" done` }).click()

  await expect(row(page, title)).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(row(page, title)).toBeVisible()
})

test('swipe right marks done, swipe left snoozes to tomorrow', async ({ page }) => {
  const doneTitle = unique('Swipe done')
  const snoozeTitle = unique('Swipe snooze')
  await quickAdd(page, `${doneTitle} today`)
  await quickAdd(page, `${snoozeTitle} today`)
  await expect(row(page, doneTitle)).toBeVisible()
  await expect(row(page, snoozeTitle)).toBeVisible()

  // A real touch swipe (Chrome DevTools Protocol), as on the phone.
  const cdp = await page.context().newCDPSession(page)
  async function swipe(title: string, dx: number) {
    const box = await row(page, title).boundingBox()
    if (!box) throw new Error(`no row for ${title}`)
    const y = box.y + box.height / 2
    const x = box.x + box.width / 2
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
    for (let step = 1; step <= 10; step += 1) {
      const point = { x: x + (dx * step) / 10, y }
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [point] })
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  }

  await swipe(doneTitle, 150)
  await expect(page.getByText(`Done: ${doneTitle}`)).toBeVisible()
  await expect(row(page, doneTitle)).toHaveCount(0)

  await swipe(snoozeTitle, -150)
  await expect(page.getByText(`Moved to tomorrow: ${snoozeTitle}`)).toBeVisible()
  const todaySection = page.locator('section[aria-labelledby="section-due_today"]')
  await expect(todaySection.getByText(snoozeTitle)).toHaveCount(0)
  await expect(row(page, snoozeTitle)).toContainText('Tomorrow')
})

test('offline: 2 quick adds are kept, then each appears exactly once on reconnect', async ({
  page,
  context,
}) => {
  await waitForServiceWorker(page)
  const titles = [unique('Offline one'), unique('Offline two')]

  await context.setOffline(true)
  await page.reload() // the app shell and the last Today list come from the service worker
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible()
  await expect(page.getByText(/^Last updated/)).toBeVisible()
  for (const title of titles) await quickAdd(page, title)
  for (const title of titles) {
    await expect(page.locator('li[data-pending="true"]').filter({ hasText: title })).toBeVisible()
  }

  await context.setOffline(false)

  for (const title of titles) await expect(row(page, title)).toHaveCount(1)
  await expect(page.locator('li[data-pending="true"]')).toHaveCount(0)
  for (const title of titles) {
    const found = await page.request.get('/api/tasks', { params: { q: title } })
    expect(await found.json()).toHaveLength(1)
  }
})

test('task screen: edit, add a dependency, see the history', async ({ page }) => {
  const first = unique('Draft section')
  const second = unique('Send draft')
  await quickAdd(page, first)
  await quickAdd(page, second)
  await row(page, second).getByRole('link').click()

  await page.getByLabel('Notes').fill('After the figures')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(page.getByText('Saved')).toBeVisible()

  await page.getByLabel('Find a task this one waits on').fill(first)
  await page.getByRole('button', { name: `+ ${first}` }).click()
  await expect(page.getByRole('link', { name: first })).toBeVisible()

  const history = page.locator('section[aria-labelledby="history"]')
  await expect(history.getByText('Changed notes')).toBeVisible()
  await expect(history.getByText('Changed depends on')).toBeVisible()
  await expect(history.getByText('Created')).toBeVisible()
})

test('projects show open and overdue counts', async ({ page }) => {
  const project = `p${Math.random().toString(36).slice(2, 8)}`
  await quickAdd(page, `${unique('Late thing')} #${project} 2020-01-01`)
  await quickAdd(page, `${unique('Later thing')} #${project}`)
  await expect(page.locator('li[data-task-id]').filter({ hasText: `#${project}` })).toHaveCount(2)

  await page.getByRole('link', { name: 'Projects' }).click()
  await expect(page.getByRole('heading', { name: 'Projects', exact: true })).toBeVisible()
  const item = page.locator(`a[href="/projects/${project}"]`)
  await expect(item).toContainText('2 open')
  await expect(item).toContainText('1 overdue')
})
