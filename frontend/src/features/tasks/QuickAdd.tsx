import { type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'

import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { card, chip, pill } from '../../ui/styles.ts'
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
 * Quick add, as a field at the top of Today: type with the grammar (#project !h fri) and press
 * Enter. The hint chips and the live preview show while the field is in use.
 */
export function QuickAddField() {
  const [text, setText] = useState('')
  const [focused, setFocused] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const [params, setParams] = useSearchParams()
  const toast = useToast()
  const today = ownerToday()
  const parsed = preview(text, today)
  const active = focused || text.trim() !== ''

  // The manifest's "Add task" shortcut opens /today?add=1: focus the field, then drop the flag.
  const fromShortcut = params.get('add') === '1'
  useEffect(() => {
    if (!fromShortcut) return
    input.current?.focus()
    setParams(
      (current) => {
        current.delete('add')
        return current
      },
      { replace: true },
    )
  }, [fromShortcut, setParams])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!parsed?.ok) return
    const saved = text
    setText('')
    input.current?.blur() // close the keyboard, so the new task shows in the list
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
    if (event.key === 'Escape') input.current?.blur()
  }

  return (
    <form
      onSubmit={submit}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setFocused(false)
      }}
      className={`${card} flex flex-col gap-3 p-2 transition ${active ? 'ring-2 ring-accent/40' : ''}`}
    >
      <div className="flex items-center gap-1">
        <Icon name="plus" className="ml-2 size-5 shrink-0 text-accent" />
        <input
          ref={input}
          aria-label="New task"
          placeholder="Add a task…"
          enterKeyHint="done"
          autoComplete="off"
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={onKeyDown}
          className="min-h-11 min-w-0 flex-1 bg-transparent px-2 text-base placeholder:text-muted focus:outline-none"
        />
        <button
          type="submit"
          aria-label="Add"
          disabled={!parsed?.ok}
          className="flex size-11 shrink-0 items-center justify-center rounded-full bg-ink text-canvas transition active:scale-95 disabled:opacity-30"
        >
          <Icon name="arrowUp" className="size-5" />
        </button>
      </div>
      {active && (
        <div className="flex flex-col gap-3 px-2 pb-2">
          <div className="-mx-4 flex gap-2 overflow-x-auto px-4">
            {HINTS.map((hint) => (
              <button
                key={hint.label}
                type="button"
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
            {!parsed && <p>#project, !h for high priority, and a day such as tmr, fri or 27/11.</p>}
          </div>
        </div>
      )}
    </form>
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
