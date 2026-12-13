import { type PointerEvent, type ReactNode, useRef, useState } from 'react'
import { Link } from 'react-router'

import type { Task } from '../../api/client.ts'
import { dueLabel } from './dates.ts'

/** How far a swipe must travel, in px, to count. */
export const SWIPE_THRESHOLD = 80

const PRIORITY_MARK: Record<Task['priority'], string> = {
  high: 'bg-red-500',
  medium: 'bg-amber-400',
  low: 'bg-zinc-300 dark:bg-zinc-600',
}

interface Gesture {
  x: number
  y: number
  horizontal: boolean | null
}

interface Props {
  task: Task
  today: string
  onDone: (task: Task) => void
  onSnooze: (task: Task) => void
}

/**
 * Swipe right marks done, swipe left snoozes to tomorrow, tap opens the task. The round
 * button and the snooze button do the same for keyboards and anyone who doesn't swipe.
 */
export function TaskRow({ task, today, onDone, onSnooze }: Props) {
  const [offset, setOffset] = useState(0)
  const gesture = useRef<Gesture | null>(null)
  const swiped = useRef(false)

  function down(event: PointerEvent) {
    gesture.current = { x: event.clientX, y: event.clientY, horizontal: null }
    swiped.current = false
  }

  function move(event: PointerEvent) {
    const start = gesture.current
    if (!start) return
    const dx = event.clientX - start.x
    const dy = event.clientY - start.y
    if (start.horizontal === null && Math.hypot(dx, dy) > 8) {
      start.horizontal = Math.abs(dx) > Math.abs(dy)
      if (start.horizontal) event.currentTarget.setPointerCapture(event.pointerId)
    }
    if (start.horizontal) setOffset(dx)
  }

  function up() {
    const start = gesture.current
    gesture.current = null
    if (start?.horizontal) {
      swiped.current = true
      if (offset >= SWIPE_THRESHOLD) onDone(task)
      else if (offset <= -SWIPE_THRESHOLD) onSnooze(task)
    }
    setOffset(0)
  }

  const overdue = task.due_date !== null && task.due_date < today
  const hint: ReactNode =
    offset > 0 ? (
      <span className="text-emerald-600">✓ Done</span>
    ) : offset < 0 ? (
      <span className="ml-auto text-sky-600">Tomorrow →</span>
    ) : null

  return (
    <li className="relative overflow-hidden rounded-xl bg-zinc-100 dark:bg-zinc-900" data-task-id={task.id}>
      <div aria-hidden="true" className="absolute inset-0 flex items-center px-5 text-sm font-semibold">
        {hint}
      </div>
      <div
        className="relative flex touch-pan-y items-center gap-2 rounded-xl bg-white px-2 shadow-sm select-none dark:bg-zinc-800"
        style={{
          transform: `translateX(${offset}px)`,
          transition: offset === 0 ? 'transform 150ms' : 'none',
        }}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={() => {
          gesture.current = null
          setOffset(0)
        }}
        onClickCapture={(event) => {
          if (swiped.current) {
            event.preventDefault()
            event.stopPropagation()
            swiped.current = false
          }
        }}
      >
        <button
          type="button"
          aria-label={`Mark "${task.title}" done`}
          className="flex min-h-11 min-w-11 items-center justify-center"
          onClick={() => onDone(task)}
        >
          <span className="size-6 rounded-full border-2 border-zinc-400" />
        </button>
        <Link
          to={`/tasks/${task.id}`}
          draggable={false} // a native link drag would cancel the swipe on desktop
          className="flex min-h-14 min-w-0 flex-1 flex-col justify-center py-2"
        >
          <span className="truncate">{task.title}</span>
          <span className="flex items-center gap-2 text-xs text-zinc-500">
            <span aria-label={`${task.priority} priority`} className={`size-2 rounded-full ${PRIORITY_MARK[task.priority]}`} />
            {task.project && <span>#{task.project}</span>}
            {task.due_date && (
              <span className={overdue ? 'font-semibold text-red-600 dark:text-red-400' : ''}>
                {dueLabel(task.due_date, today)}
              </span>
            )}
            {task.blocked_by.length > 0 && <span>⛓ waiting on {task.blocked_by.length}</span>}
          </span>
        </Link>
        <button
          type="button"
          aria-label={`Snooze "${task.title}" to tomorrow`}
          className="flex min-h-11 min-w-11 items-center justify-center text-zinc-500"
          onClick={() => onSnooze(task)}
        >
          ⏭
        </button>
      </div>
    </li>
  )
}
