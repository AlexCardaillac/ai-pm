import type { ReactNode } from 'react'
import { Link } from 'react-router'

import type { Task } from '../../api/client.ts'
import { Icon } from '../../ui/Icon.tsx'
import { pill } from '../../ui/styles.ts'
import { useSwipe } from '../../ui/useSwipe.ts'
import { dueLabel } from './dates.ts'

export { SWIPE_THRESHOLD } from '../../ui/useSwipe.ts'

const PRIORITY_MARK: Record<Task['priority'], string> = {
  high: 'bg-danger',
  medium: 'bg-coral/60',
  low: 'bg-line',
}

/** The tick circle's ring: high priority stands out before you read the row. */
const PRIORITY_RING: Record<Task['priority'], string> = {
  high: 'border-danger',
  medium: 'border-muted/60',
  low: 'border-line',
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
  const { offset, handlers, style } = useSwipe({ onRight: () => onDone(task), onLeft: () => onSnooze(task) })

  const overdue = task.due_date !== null && task.due_date < today
  const hint: ReactNode =
    offset > 0 ? (
      <span className="flex items-center gap-2 text-success">
        <Icon name="check" className="size-5" /> Done
      </span>
    ) : offset < 0 ? (
      <span className="ml-auto flex items-center gap-2 text-accent">
        Tomorrow <Icon name="arrowRight" className="size-5" />
      </span>
    ) : null

  return (
    <li className="relative overflow-hidden" data-task-id={task.id}>
      <div
        aria-hidden="true"
        className={`absolute inset-0 flex items-center px-5 text-sm font-semibold ${offset > 0 ? 'bg-success-soft' : offset < 0 ? 'bg-accent-soft' : ''}`}
      >
        {hint}
      </div>
      <div
        className="relative flex touch-pan-y items-center gap-1 bg-surface px-2 select-none"
        style={style}
        {...handlers}
      >
        <button
          type="button"
          aria-label={`Mark "${task.title}" done`}
          className="group flex min-h-11 min-w-11 items-center justify-center"
          onClick={() => onDone(task)}
        >
          <span
            className={`flex size-6 items-center justify-center rounded-full border-2 text-transparent transition group-active:bg-success group-active:text-surface ${PRIORITY_RING[task.priority]}`}
          >
            <Icon name="check" className="size-4" />
          </span>
        </button>
        <Link
          to={`/tasks/${task.id}`}
          draggable={false} // a native link drag would cancel the swipe on desktop
          className="flex min-h-16 min-w-0 flex-1 flex-col justify-center gap-1 py-2.5"
        >
          <span className="truncate font-medium">{task.title}</span>
          <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
            <span aria-label={`${task.priority} priority`} className={`size-2 rounded-full ${PRIORITY_MARK[task.priority]}`} />
            {task.project && <span className={`${pill} bg-surface-2 text-ink`}>#{task.project}</span>}
            {task.due_date && (
              <span className={overdue ? `${pill} bg-danger-soft font-semibold text-danger` : `${pill} px-1`}>
                {dueLabel(task.due_date, today)}
              </span>
            )}
            {task.blocked_by.length > 0 && (
              <span className="flex items-center gap-1">
                <Icon name="link" className="size-3.5" /> waiting on {task.blocked_by.length}
              </span>
            )}
          </span>
        </Link>
        <button
          type="button"
          aria-label={`Snooze "${task.title}" to tomorrow`}
          className="flex min-h-11 min-w-11 items-center justify-center rounded-full text-muted active:bg-surface-2"
          onClick={() => onSnooze(task)}
        >
          <Icon name="snooze" className="size-5" />
        </button>
      </div>
    </li>
  )
}
