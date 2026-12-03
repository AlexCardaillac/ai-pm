import { type FormEvent, type KeyboardEvent, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { useSearchParams } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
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
        className="fixed right-4 bottom-[calc(4.5rem+env(safe-area-inset-bottom))] z-30 flex size-14 items-center justify-center rounded-full bg-sky-600 text-3xl text-white shadow-lg active:scale-95"
      >
        +
      </button>
      <div
        className={`fixed inset-0 z-40 bg-black/30 transition-opacity ${isOpen ? 'opacity-100' : 'pointer-events-none opacity-0'}`}
        onClick={close}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Quick add"
        aria-hidden={!isOpen}
        onKeyDown={onKeyDown}
        className={`fixed inset-x-0 bottom-0 z-50 mx-auto max-w-xl rounded-t-2xl bg-white px-4 pt-4 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-2xl transition-transform dark:bg-zinc-900 ${isOpen ? 'translate-y-0' : 'pointer-events-none translate-y-full'}`}
      >
        <form onSubmit={submit} className="flex flex-col gap-3">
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
              className="min-h-12 flex-1 rounded-xl border border-zinc-300 bg-white px-4 text-base dark:border-zinc-700 dark:bg-zinc-950"
            />
            <button
              type="submit"
              tabIndex={isOpen ? 0 : -1}
              disabled={!parsed?.ok}
              className="min-h-12 rounded-xl bg-sky-600 px-4 font-semibold text-white disabled:opacity-40"
            >
              Add
            </button>
          </div>
          <div className="flex gap-2 overflow-x-auto">
            {HINTS.map((hint) => (
              <button
                key={hint.label}
                type="button"
                tabIndex={isOpen ? 0 : -1}
                onPointerDown={(event) => event.preventDefault() /* keep the keyboard open */}
                onClick={() => addHint(hint.insert)}
                className="min-h-11 rounded-full bg-zinc-100 px-4 font-mono text-sm dark:bg-zinc-800"
              >
                {hint.label}
              </button>
            ))}
          </div>
          <div aria-live="polite" className="min-h-6 text-sm text-zinc-600 dark:text-zinc-400">
            {parsed?.ok === true && (
              <p data-testid="quick-add-preview">
                <strong className="text-zinc-900 dark:text-zinc-100">{parsed.task.title}</strong>
                {parsed.task.project && <> · #{parsed.task.project}</>}
                {parsed.task.priority !== 'medium' && <> · {parsed.task.priority}</>}
                {parsed.task.dueDate && <> · {dueLabel(parsed.task.dueDate, today)}</>}
              </p>
            )}
            {parsed?.ok === false && <p>{parsed.message}</p>}
          </div>
        </form>
      </div>
    </>
  )
}
