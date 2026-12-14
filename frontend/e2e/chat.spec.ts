// Chat against the e2e API's keyword fake model (scripts/e2e_server.py, AGENT_FAKE_MODEL):
// "add <title>" adds a task, "delete <words>" finds one and asks to delete it, anything else
// suggests next tasks. No real model is called.
import { type Page, expect, test } from '@playwright/test'

import { row, unique } from './helpers.ts'

async function newChat(page: Page): Promise<void> {
  await page.goto('/chat')
  await page.getByRole('link', { name: 'New chat' }).click()
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeVisible()
}

async function say(page: Page, text: string): Promise<void> {
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.fill(text)
  await box.press('Enter')
}

function assistant(page: Page) {
  return page.locator('[data-role="assistant"]')
}

test('chat adds a task with a tool chip, and a rejected delete leaves it alone', async ({ page }) => {
  const title = unique('Chat task')
  await newChat(page)
  // The thread screen has its own message box, so the quick-add + is hidden.
  await expect(page.getByRole('button', { name: 'Add task' })).toHaveCount(0)

  await say(page, `add ${title}`)
  await expect(assistant(page).last()).toContainText(`Added "${title}".`)
  await expect(page.locator('[data-tool="add_task"][data-state="ok"]')).toBeVisible()
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/)

  await say(page, `delete ${title}`)
  const card = page.getByRole('region', { name: 'Approval needed' })
  await expect(card).toContainText(`Delete "${title}"`)
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled()

  await card.getByRole('button', { name: 'Reject…' }).click()
  await card.getByRole('textbox').fill('keep it')
  await card.getByRole('button', { name: 'Reject' }).click()
  await expect(card).toHaveCount(0)
  await expect(assistant(page).last()).toContainText("OK, I didn't do that")
  await expect(assistant(page).last()).toContainText('keep it')

  await page.goto('/today')
  await expect(row(page, title)).toBeVisible()
})

test('the Approvals screen approves an action from another chat', async ({ page }) => {
  const title = unique('Approve me')
  await newChat(page)
  await say(page, `add ${title}`)
  await expect(assistant(page).last()).toContainText('Added')
  await say(page, `delete ${title}`)
  await expect(page.getByRole('region', { name: 'Approval needed' })).toBeVisible()

  await page.goto('/chat')
  await page.getByRole('link', { name: /for your approval/ }).click()
  await expect(page).toHaveURL(/\/approvals$/)
  const card = page.getByRole('region', { name: 'Approval needed' }).filter({ hasText: title })
  await card.getByRole('button', { name: 'Approve' }).click()

  await expect(page.getByRole('status').filter({ hasText: `Deleted "${title}".` })).toBeVisible()
  await expect(card).toHaveCount(0)
  await page.goto('/today')
  await expect(row(page, title)).toHaveCount(0)
})

test('history reloads with its tool chips, and usage shows in Settings', async ({ page }) => {
  const title = unique('Reload')
  await newChat(page)
  await say(page, `add ${title}`)
  await expect(assistant(page).last()).toContainText('Added')

  await page.reload()
  await expect(page.locator('li').filter({ hasText: `add ${title}` })).toBeVisible()
  await expect(page.locator('[data-tool="add_task"][data-state="ok"]')).toBeVisible()

  await page.goto('/settings')
  await expect(page.getByText('Assistant usage today')).toBeVisible()
  await expect(page.getByText(/fake-routine: \d+ requests?/)).toBeVisible()
})

test('the Chat shortcut opens a new chat', async ({ page }) => {
  await page.goto('/chat/new')
  await expect(page.getByRole('heading', { name: 'New chat' })).toBeVisible()
  await say(page, 'what should I do?')
  await expect(assistant(page).last()).toBeVisible()
  await expect(page.locator('[data-tool="suggest_next_tasks"]')).toBeVisible()
})

/** Today's planning-model requests, from the usage API. */
async function planningUsed(page: Page): Promise<number> {
  const usage = (await (await page.request.get('/api/chat/usage')).json()) as { planning_used: number }
  return usage.planning_used
}

test('a starter chip on a new chat asks the planning model', async ({ page }) => {
  const before = await planningUsed(page)

  await page.goto('/chat/new')
  await page.getByRole('button', { name: 'Plan my day' }).click()
  await expect(page).toHaveURL(/\/chat\/[0-9a-f-]{36}$/)
  await expect(assistant(page).last()).toBeVisible()
  await expect(page.locator('[data-tool="suggest_next_tasks"]')).toBeVisible()
  await expect.poll(() => planningUsed(page)).toBeGreaterThan(before)
})

test('"Find two hours for…" fills the message box', async ({ page }) => {
  await page.goto('/chat/new')
  await page.getByRole('button', { name: 'Find two hours for…' }).click()
  const message = page.getByRole('textbox', { name: 'Message' })
  await expect(message).toHaveValue('Find two hours this week for ')
  await expect(message).toBeFocused()
})
