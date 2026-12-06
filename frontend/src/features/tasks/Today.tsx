import type { Task, TodayView } from '../../api/client.ts'
import { TodayCards } from '../../shell/TodayCards.tsx'
import { useToast } from '../../shell/useToast.ts'
import { CachedBanner } from './CachedBanner.tsx'
import { addDays, ownerToday } from './dates.ts'
import { useToday, useTodayChange } from './queries.ts'
import { usePendingQuickAdds } from './quickAdd.ts'
import { parseQuickAdd } from './quickParse.ts'
import { TaskRow } from './TaskRow.tsx'

const SECTIONS: { key: keyof Omit<TodayView, 'date'>; title: string }[] = [
  { key: 'overdue', title: 'Overdue' },
  { key: 'due_today', title: 'Today' },
  { key: 'in_progress', title: 'In progress' },
  { key: 'blocked', title: 'Blocked' },
  { key: 'up_next', title: 'Up next' },
]

function previewTitle(text: string, today: string): string {
  try {
    return parseQuickAdd(text, today).title
  } catch {
    return text
  }
}

export default function Today() {
  const today = useToday()
  const pending = usePendingQuickAdds()
  const change = useTodayChange()
  const toast = useToast()
  const day = today.data?.data.date ?? ownerToday()

  // A sent quick add stays in the outbox until the lists have refreshed; hide it once its task
  // is in the view, so it never shows twice.
  const known = new Set(
    SECTIONS.flatMap(({ key }) => today.data?.data[key] ?? []).map((task) => task.client_id),
  )
  const waiting = pending.filter((item) => !known.has(item.client_id))

  function onError(message: string) {
    return (error: Error) => toast.show({ message: `${message}: ${error.message}` })
  }

  function done(task: Task) {
    change.mutate(
      { id: task.id, patch: { status: 'done' } },
      {
        onSuccess: () =>
          toast.show({
            message: `Done: ${task.title}`,
            action: {
              label: 'Undo',
              run: () => change.mutate({ id: task.id, patch: { status: task.status } }),
            },
          }),
        onError: onError("Couldn't mark it done"),
      },
    )
  }

  function snooze(task: Task) {
    change.mutate(
      { id: task.id, patch: { due_date: addDays(ownerToday(), 1) } },
      {
        onSuccess: () =>
          toast.show({
            message: `Moved to tomorrow: ${task.title}`,
            action: {
              label: 'Undo',
              run: () => change.mutate({ id: task.id, patch: { due_date: task.due_date } }),
            },
          }),
        onError: onError("Couldn't snooze it"),
      },
    )
  }

  const empty =
    waiting.length === 0 && SECTIONS.every(({ key }) => (today.data?.data[key].length ?? 0) === 0)

  return (
    <div className="flex flex-col gap-6 py-6">
      <h1 className="text-2xl font-bold">Today</h1>
      <CachedBanner cachedAt={today.data?.cachedAt ?? null} />
      <TodayCards />
      {today.isError && !today.data && (
        <p role="alert" className="text-sm text-red-600">
          Couldn't load today's tasks. {today.error.message}
        </p>
      )}
      {waiting.length > 0 && (
        <section aria-labelledby="section-pending">
          <h2 id="section-pending" className="mb-2 text-sm font-semibold text-zinc-500">
            Adding…
          </h2>
          <ul className="flex flex-col gap-2">
            {waiting.map((item) => (
              <li
                key={item.client_id}
                data-pending="true"
                className="flex min-h-14 items-center gap-3 rounded-xl bg-white px-4 text-zinc-500 shadow-sm dark:bg-zinc-800"
              >
                <span aria-label="Waiting to sync">⏳</span>
                <span className="truncate">{previewTitle(item.text, day)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {SECTIONS.map(({ key, title }) => {
        const tasks = today.data?.data[key] ?? []
        if (tasks.length === 0) return null
        return (
          <section key={key} aria-labelledby={`section-${key}`}>
            <h2 id={`section-${key}`} className="mb-2 text-sm font-semibold text-zinc-500">
              {title} <span className="font-normal">({tasks.length})</span>
            </h2>
            <ul className="flex flex-col gap-2">
              {tasks.map((task) => (
                <TaskRow key={task.id} task={task} today={day} onDone={done} onSnooze={snooze} />
              ))}
            </ul>
          </section>
        )
      })}
      {today.isSuccess && empty && (
        <p className="py-12 text-center text-zinc-500">Nothing here. Tap + to add a task.</p>
      )}
    </div>
  )
}
