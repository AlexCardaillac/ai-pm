import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Link } from 'react-router'

import { ApiError, api, unwrap } from '../../api/client.ts'
import { Icon } from '../../ui/Icon.tsx'
import { button, pill } from '../../ui/styles.ts'
import type { Task } from './types.ts'

const STATUS: Record<Task['status'], string> = {
  todo: 'To do',
  in_progress: 'In progress',
  blocked: 'Blocked',
  done: 'Done',
}

const PRIORITY: Record<Task['priority'], string> = {
  low: 'Low priority',
  medium: 'Medium priority',
  high: 'High priority',
}

/** "Fri 4 Dec": a due date is a calendar day, read at midday so no timezone moves it. */
function dayLabel(iso: string): string {
  return new Date(`${iso}T12:00:00`).toLocaleDateString(undefined, {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
  })
}

/**
 * The task a chat tool returned, in a sheet over the chat: a quick look without leaving it.
 * Read through the tasks REST API (chat doesn't import the tasks feature), under the tasks
 * feature's query key, so its edits refresh this and the other way round.
 */
export function TaskPreview({ taskId, onClose }: { taskId: number; onClose: () => void }) {
  const task = useQuery({
    queryKey: ['tasks', 'detail', taskId],
    queryFn: () => unwrap(api.GET('/api/tasks/{task_id}', { params: { path: { task_id: taskId } } })),
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 2,
  })
  const close = useRef<HTMLButtonElement>(null)
  // The latest onClose, so the effect below runs once: focus moves in on open and back on close.
  const onCloseRef = useRef(onClose)
  useEffect(() => {
    onCloseRef.current = onClose
  })

  useEffect(() => {
    const opener = document.activeElement
    close.current?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseRef.current()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus()
    }
  }, [])

  const data = task.data
  const gone = task.error instanceof ApiError && task.error.status === 404

  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center">
      {/* The dimmed chat behind: tapping it closes, like the close button. */}
      <button
        type="button"
        aria-label="Close"
        tabIndex={-1}
        onClick={onClose}
        className="absolute inset-0 bg-canvas/70 backdrop-blur-sm"
      />
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="task-preview-title"
        className="relative flex max-h-[80dvh] w-full max-w-xl flex-col gap-4 overflow-y-auto rounded-t-3xl bg-surface p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-float"
      >
        <div className="flex items-start gap-3">
          <h2 id="task-preview-title" className="flex-1 font-display text-2xl leading-tight break-words">
            {data ? data.title : gone ? 'Task not found' : 'Task'}
          </h2>
          <button
            ref={close}
            type="button"
            aria-label="Close preview"
            onClick={onClose}
            className="-mt-1 -mr-2 flex size-11 shrink-0 items-center justify-center rounded-full text-muted active:bg-surface-2"
          >
            <Icon name="close" className="size-5" />
          </button>
        </div>

        {task.isPending && <p className="text-sm text-muted">Loading…</p>}
        {gone && <p className="text-sm text-muted">This task no longer exists. It may have been deleted.</p>}
        {task.isError && !gone && (
          <p role="alert" className="text-sm text-danger">
            Couldn't load this task. {task.error.message}
          </p>
        )}

        {data && (
          <>
            <ul aria-label="Details" className="flex flex-wrap gap-1.5">
              {data.project && (
                <li className={`${pill} bg-accent-soft text-ink`}>
                  <Icon name="folder" className="size-3.5" />
                  {data.project}
                </li>
              )}
              <li className={`${pill} bg-surface-2 text-ink`}>{STATUS[data.status]}</li>
              {data.due_date && (
                <li className={`${pill} bg-surface-2 text-ink`}>
                  <Icon name="calendar" className="size-3.5" />
                  Due {dayLabel(data.due_date)}
                </li>
              )}
              <li className={`${pill} bg-surface-2 text-ink`}>
                <Icon name="flag" className="size-3.5" />
                {PRIORITY[data.priority]}
              </li>
              {data.blocked_by.length > 0 && (
                <li className={`${pill} bg-surface-2 text-ink`}>
                  Waits on {data.blocked_by.length} {data.blocked_by.length === 1 ? 'task' : 'tasks'}
                </li>
              )}
            </ul>
            {data.notes ? (
              <p className="text-sm whitespace-pre-wrap break-words">{data.notes}</p>
            ) : (
              <p className="text-sm text-muted">No notes.</p>
            )}
            <Link to={`/tasks/${data.id}`} className={button('primary')}>
              Open task
            </Link>
          </>
        )}
      </section>
    </div>
  )
}
