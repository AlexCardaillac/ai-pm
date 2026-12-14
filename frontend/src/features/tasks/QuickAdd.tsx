import { type FormEvent, type KeyboardEvent, type ReactNode, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { useSearchParams } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { chip, field, pill } from '../../ui/styles.ts'
import { dueLabel, ownerToday } from './dates.ts'
import { quickAdd } from './quickAdd.ts'
import { type ParsedTask, QuickParseError, parseQuickAdd } from './quickParse.ts'

// Each chip inserts its text; "#" leaves the cursor right after it for the project name.
const HINTS = [
  { label: '#project', insert: '#' },
  { label: '!h', insert: '!h ' },
  { label: 'tmr', insert: 'tmr ' },
  { label: 'fri', insert: 'fri ' },
]

type Preview = { ok: true; task: ParsedTask } | { ok: false; message: string } | null

function preview(text: string, today: string): Preview {
  if (!text.trim()) return null
  try {
    return { ok: true, task: parseQuickAdd(text, today) }
  } catch (error) {
    if (error instanceof QuickParseError) return { ok: false, message: error.message }
    throw error
  }
}

/**
 * The floating + and its bottom sheet. The sheet is always in the page (hidden), so the tap
 * on + can focus the field directly: iOS only opens the keyboard for focus in a user gesture.
 */
export function QuickAdd() {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const [params, setParams] = useSearchParams()
  const toast = useToast()
  const today = ownerToday()
  const parsed = preview(text, today)

  // The manifest's "Add task" shortcut opens /today?add=1 with the sheet up.
  const fromShortcut = params.get('add') === '1'
  const isOpen = open || fromShortcut

  function show() {
    flushSync(() => setOpen(true))
    input.current?.focus()
  }

  function close() {
    setOpen(false)
    input.current?.blur()
    if (fromShortcut) {
      setParams(
        (current) => {
          current.delete('add')
          return current
        },
        { replace: true },
      )
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!parsed?.ok) return
    const saved = text
    setText('')
    close()
    try {
      await quickAdd(saved)
    } catch (error) {
      setText(saved)
      toast.show({ message: `Couldn't save on this device: ${String(error)}`, duration: 0 })
    }
  }

  function addHint(insert: string) {
    setText((current) => (current.trim() ? `${current.trimEnd()} ${insert}` : insert))
    input.current?.focus()
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === 'Escape') close()
  }

  return (
    <>
      <button
        type="button"
        aria-label="Add task"
        onClick={show}
        className="fixed right-4 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-30 flex size-15 items-center justify-center rounded-full bg-coral text-on-accent shadow-float active:scale-95 [@media(min-width:36rem)]:right-[calc(50%-17rem)]"
      >
        <Icon name="plus" className="size-7" />
      </button>
      <div
        className={`fixed inset-0 z-40 bg-ink/30 transition-opacity ${isOpen ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
        onClick={close}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Quick add"
        aria-hidden={!isOpen}
        onKeyDown={onKeyDown}
        className={`fixed inset-x-0 bottom-0 z-50 mx-auto max-w-xl rounded-t-[2rem] bg-surface px-5 pt-3 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-float transition-transform ${isOpen ? 'translate-y-0' : 'pointer-events-none translate-y-full'}`}
      >
        <span aria-hidden="true" className="mx-auto mb-3 block h-1 w-10 rounded-full bg-line" />
        <form onSubmit={submit} className="flex flex-col gap-4">
          <h2 className="font-display text-3xl font-normal">New task</h2>
          <div className="flex gap-2">
            <input
              ref={input}
              aria-label="New task"
              placeholder="Reply to reviewers #banq !h fri"
              enterKeyHint="done"
              autoComplete="off"
              tabIndex={isOpen ? 0 : -1}
              value={text}
              onChange={(event) => setText(event.target.value)}
              className={`${field} flex-1 rounded-full bg-canvas`}
            />
            <button
              type="submit"
              aria-label="Add"
              tabIndex={isOpen ? 0 : -1}
              disabled={!parsed?.ok}
              className="flex size-12 shrink-0 items-center justify-center rounded-full bg-ink text-canvas transition active:scale-95 disabled:opacity-30"
            >
              <Icon name="arrowUp" className="size-5" />
            </button>
          </div>
          <div className="-mx-5 flex gap-2 overflow-x-auto px-5">
            {HINTS.map((hint) => (
              <button
                key={hint.label}
                type="button"
                tabIndex={isOpen ? 0 : -1}
                onPointerDown={(event) => event.preventDefault() /* keep the keyboard open */}
                onClick={() => addHint(hint.insert)}
                className={`${chip} font-mono`}
              >
                {hint.label}
              </button>
            ))}
          </div>
          <div aria-live="polite" className="min-h-7 text-sm text-muted">
            {parsed?.ok === true && (
              <p data-testid="quick-add-preview" className="flex flex-wrap items-center gap-1.5">
                <strong className="mr-1 font-semibold text-ink">{parsed.task.title}</strong>
                {parsed.task.project && <PreviewPill>#{parsed.task.project}</PreviewPill>}
                {parsed.task.priority !== 'medium' && (
                  <PreviewPill tone={parsed.task.priority === 'high' ? 'high' : undefined}>
                    {parsed.task.priority}
                  </PreviewPill>
                )}
                {parsed.task.dueDate && (
                  <PreviewPill>
                    <Icon name="calendar" className="size-3.5" />
                    {dueLabel(parsed.task.dueDate, today)}
                  </PreviewPill>
                )}
              </p>
            )}
            {parsed?.ok === false && <p>{parsed.message}</p>}
          </div>
        </form>
      </div>
    </>
  )
}

/** One parsed field. The hidden " · " keeps the preview readable as one sentence. */
function PreviewPill({ children, tone }: { children: ReactNode; tone?: 'high' }) {
  return (
    <>
      <span className="sr-only"> · </span>
      <span className={`${pill} ${tone === 'high' ? 'bg-danger-soft text-danger' : 'bg-surface-2 text-ink'}`}>
        {children}
      </span>
    </>
  )
}
