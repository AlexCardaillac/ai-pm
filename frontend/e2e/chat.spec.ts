// Chat against the e2e API's keyword fake model (scripts/e2e_server.py, AGENT_FAKE_MODEL):
// "add <title>" adds a task ("add <title> to project <name>" puts it in a project), "delete
// <words>" finds one and asks to delete it, anything else suggests next tasks. No real model
// is called.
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

// --- managing conversations ---------------------------------------------------------------

/** The Chat list row for a conversation. */
function chatRow(page: Page, title: string) {
  return page.locator('li[data-thread-id]').filter({ hasText: title })
}

test('a new chat gets a generated title, and can be renamed', async ({ page }) => {
  const title = unique('Titled')
  await newChat(page)
  await say(page, title) // suggests next tasks: no task is added (Up next shows only 10)
  await expect(page.locator('[data-tool="suggest_next_tasks"]')).toBeVisible()
  // The fake model names chats "About <first four words>"; it replaces the trimmed message.
  await expect(page.getByRole('heading', { name: `About ${title}` })).toBeVisible()

  const renamed = unique('Renamed chat')
  await page.getByRole('button', { name: 'Rename chat' }).click()
  const field = page.getByRole('textbox', { name: 'Chat title' })
  await expect(field).toHaveValue(`About ${title}`)
  await field.fill(renamed)
  await field.press('Enter')
  await expect(page.getByRole('heading', { name: renamed })).toBeVisible()

  await page.reload()
  await expect(page.getByRole('heading', { name: renamed })).toBeVisible()
  await page.goto('/chat')
  await expect(chatRow(page, renamed)).toBeVisible()
})

test('deleting a chat from its screen asks first, and removes its approval', async ({ page }) => {
  const title = unique('Delete chat')
  await newChat(page)
  await say(page, `add ${title}`)
  await expect(assistant(page).last()).toContainText('Added')
  await say(page, `delete ${title}`)
  await expect(page.getByRole('region', { name: 'Approval needed' })).toBeVisible()
  // Named after the first message by the fake model ("About <first four words>").
  const heading = `About add ${title}`
  await expect(page.getByRole('heading', { name: heading })).toBeVisible()

  // Dismissing the question keeps the chat.
  page.once('dialog', (dialog) => void dialog.dismiss())
  await page.getByRole('button', { name: 'Delete chat', exact: true }).click()
  await expect(page.getByRole('heading', { name: heading })).toBeVisible()

  page.once('dialog', (dialog) => {
    expect(dialog.message()).toContain("This can't be undone")
    void dialog.accept()
  })
  await page.getByRole('button', { name: 'Delete chat', exact: true }).click()
  await expect(page).toHaveURL(/\/chat$/)
  await expect(chatRow(page, heading)).toHaveCount(0)
  const approvals = (await (await page.request.get('/api/approvals')).json()) as { thread_title: string }[]
  expect(approvals.map((approval) => approval.thread_title)).not.toContain(heading)
  // The task the chat added is the owner's: it stays. Then tidy it away (Up next shows only 10).
  await page.goto('/today')
  await expect(row(page, title)).toBeVisible()
  const tasks = (await (await page.request.get('/api/tasks')).json()) as { id: number; title: string }[]
  const task = tasks.find((candidate) => candidate.title === title)
  if (!task) throw new Error(`no task ${title}`)
  const origin = new URL(page.url()).origin
  expect((await page.request.delete(`/api/tasks/${task.id}`, { headers: { Origin: origin } })).ok()).toBe(true)
})

test('swiping a chat left in the list deletes it after confirming', async ({ page }) => {
  const title = unique('Swipe chat')
  await newChat(page)
  await say(page, title)
  await expect(assistant(page).last()).toBeVisible()
  await page.goto('/chat')
  // Its title is the message, or "About <message>" once generated: both hold the unique part.
  const target = chatRow(page, title.split(' ').at(-1) ?? title)
  await expect(target).toHaveCount(1)
  // A running chat doesn't swipe; the list refreshes once the run has finished on the server.
  await expect(target).not.toContainText('Working')

  // A real touch swipe (Chrome DevTools Protocol), as on the phone.
  const cdp = await page.context().newCDPSession(page)
  const box = await target.boundingBox()
  if (!box) throw new Error('no row to swipe')
  const y = box.y + box.height / 2
  const x = box.x + box.width / 2
  page.once('dialog', (dialog) => void dialog.accept())
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] })
  for (let step = 1; step <= 10; step += 1) {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x - 15 * step, y }] })
  }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })

  await expect(target).toHaveCount(0)
  await expect(page).toHaveURL(/\/chat$/)
})

/** Scrolled to the very bottom of the page (the shell's padding below the messages included). */
async function atBottom(page: Page): Promise<boolean> {
  return page.evaluate(
    () => window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 2,
  )
}

function messages(page: Page) {
  return page.getByRole('list', { name: 'Messages' })
}

/** Sends a message and waits for the whole answer (one or more assistant bubbles). */
async function sayAndWait(page: Page, text: string): Promise<void> {
  const before = await assistant(page).count()
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.fill(text)
  // Right after an answer the screen may still be refreshing the chat, with Send disabled.
  await expect(page.getByRole('button', { name: 'Send' })).toBeEnabled()
  await box.press('Enter')
  await expect(messages(page).getByText(text)).toBeVisible()
  await expect.poll(() => assistant(page).count()).toBeGreaterThan(before)
  await expect(page.getByLabel('Thinking')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled()
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeEnabled()
}

test('a chat opens scrolled to the bottom and follows new messages', async ({ page }) => {
  // A short screen, so a few messages overflow it.
  await page.setViewportSize({ width: 390, height: 480 })
  const title = unique('Scroll chat')
  await newChat(page)
  for (let turn = 1; turn <= 4; turn += 1) {
    await sayAndWait(page, `${title} turn ${turn}`)
    await expect.poll(() => atBottom(page)).toBe(true)
  }
  const url = page.url()
  expect(await page.evaluate(() => document.documentElement.scrollHeight > window.innerHeight * 1.5)).toBe(true)

  // Scrolled up to read: a reload or a visit from the list opens at the bottom again.
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  await page.reload()
  await expect(messages(page).getByText(`${title} turn 4`)).toBeVisible()
  await expect.poll(() => atBottom(page)).toBe(true)
  await expect(messages(page).getByText(`${title} turn 4`)).toBeInViewport()

  await page.goto('/chat')
  await chatRow(page, title.split(' ').at(-1) ?? title).click()
  await expect(page).toHaveURL(url)
  await expect(messages(page).getByText(`${title} turn 4`)).toBeVisible()
  await expect.poll(() => atBottom(page)).toBe(true)

  // Scrolled up, then sending a message: back to the bottom, following the answer.
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  await sayAndWait(page, `${title} turn 5`)
  await expect.poll(() => atBottom(page)).toBe(true)
})

test("a task chip shows the task's project and opens a preview of it", async ({ page }) => {
  const title = unique('Preview me')
  const project = unique('Chat project')
  await newChat(page)
  await say(page, `add ${title} to project ${project}`)
  const chip = page.locator('[data-tool="add_task"][data-state="ok"]')
  await expect(chip).toContainText(title)
  await expect(chip).toContainText(project)

  // Tap: a sheet over the chat with the task's details.
  await chip.getByRole('button').click()
  const sheet = page.getByRole('dialog', { name: title })
  await expect(sheet).toBeVisible()
  await expect(sheet.getByRole('list', { name: 'Details' })).toContainText(project)
  await expect(sheet).toContainText('To do')
  await expect(sheet).toContainText('Medium priority')
  await page.keyboard.press('Escape')
  await expect(sheet).toHaveCount(0)

  // Tapping the dimmed chat closes it too; "Open task" goes to the task's screen.
  await chip.getByRole('button').click()
  await page.getByRole('button', { name: 'Close', exact: true }).click({ position: { x: 20, y: 20 } })
  await expect(sheet).toHaveCount(0)
  await chip.getByRole('button').click()
  await sheet.getByRole('link', { name: 'Open task' }).click()
  await expect(page).toHaveURL(/\/tasks\/\d+$/)
  await expect(page.getByRole('textbox', { name: 'Title' })).toHaveValue(title)

  // Tidy away the task (Up next shows only 10).
  const taskId = new URL(page.url()).pathname.split('/').at(-1)
  const origin = new URL(page.url()).origin
  expect((await page.request.delete(`/api/tasks/${taskId}`, { headers: { Origin: origin } })).ok()).toBe(true)
})
