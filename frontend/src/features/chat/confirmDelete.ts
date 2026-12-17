/** Ask before deleting a chat: it can't be undone, and a paused action goes with it. */
export function confirmDeleteThread(title: string): boolean {
  return window.confirm(
    `Delete "${title}"? Its messages and any action waiting for approval go too. This can't be undone.`,
  )
}
