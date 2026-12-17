import { type FormEvent, useState } from 'react'

import { button } from '../../ui/styles.ts'

/** Chat titles are at most 200 characters (the API's limit). */
export const TITLE_MAX = 200

/** The chat's title as a text field, in place of the heading. Enter saves, Escape cancels. */
export function RenameForm({
  title,
  saving,
  onSave,
  onCancel,
}: {
  title: string
  saving: boolean
  onSave: (title: string) => void
  onCancel: () => void
}) {
  const [draft, setDraft] = useState(title)
  const cleaned = draft.split(/\s+/).filter(Boolean).join(' ')
  const canSave = cleaned.length > 0 && !saving

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!canSave) return
    if (cleaned === title) onCancel()
    else onSave(cleaned)
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <input
        aria-label="Chat title"
        autoFocus
        enterKeyHint="done"
        autoComplete="off"
        maxLength={TITLE_MAX}
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Escape') onCancel()
        }}
        className="min-h-12 w-full rounded-2xl border border-line bg-surface px-4 font-display text-3xl leading-tight text-ink focus:border-accent focus:outline-none"
      />
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onCancel} className={button('ghost', { small: true })}>
          Cancel
        </button>
        <button type="submit" disabled={!canSave} className={button('primary', { small: true })}>
          Save
        </button>
      </div>
    </form>
  )
}
