import type { Task, TodayView } from '../../api/client.ts'
import { TodayCards } from '../../shell/TodayCards.tsx'
import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { PageHeader } from '../../ui/PageHeader.tsx'
import { card, sectionTitle } from '../../ui/styles.ts'
import { CachedBanner } from './CachedBanner.tsx'
import { addDays, ownerToday } from './dates.ts'
import { QuickAddField } from './QuickAdd.tsx'
import { useToday, useTodayChange } from './queries.ts'
import { usePendingQuickAdds } from './quickAdd.ts'
import { parseQuickAdd } from './quickParse.ts'
import { type TodaySection, greeting, longDate, summaryHeadline, summaryStats } from './summary.ts'
import { TaskRow } from './TaskRow.tsx'

const SECTIONS: { key: TodaySection; title: string }[] = [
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
    <div className="flex flex-col gap-5 py-6">
      <PageHeader title="Today" eyebrow={`${greeting()} · ${longDate(day)}`} />
      <QuickAddField />
      <CachedBanner cachedAt={today.data?.cachedAt ?? null} />
      {today.data && <Summary view={today.data.data} />}
      <TodayCards />
      {today.isError && !today.data && (
        <p role="alert" className="text-sm text-danger">
          Couldn't load today's tasks. {today.error.message}
        </p>
      )}
      {waiting.length > 0 && (
        <section aria-labelledby="section-pending" className="flex flex-col gap-2">
          <h2 id="section-pending" className={sectionTitle}>
            Adding…
          </h2>
          <ul className={`${card} flex flex-col divide-y divide-line overflow-hidden`}>
            {waiting.map((item) => (
              <li
                key={item.client_id}
                data-pending="true"
                className="flex min-h-14 items-center gap-3 px-4 text-muted"
              >
                <span aria-label="Waiting to sync" className="flex size-11 items-center justify-center">
                  <Icon name="clock" className="size-5 animate-pulse" />
                </span>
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
          <section key={key} aria-labelledby={`section-${key}`} className="flex scroll-mt-4 flex-col gap-2">
            <h2 id={`section-${key}`} className={key === 'overdue' ? sectionTitle.replace('text-muted', 'text-danger') : sectionTitle}>
              {title} <span className="font-normal">({tasks.length})</span>
            </h2>
            <ul className={`${card} flex flex-col divide-y divide-line overflow-hidden`}>
              {tasks.map((task) => (
                <TaskRow key={task.id} task={task} today={day} onDone={done} onSnooze={snooze} />
              ))}
            </ul>
          </section>
        )
      })}
      {today.isSuccess && empty && (
        <p className="py-12 text-center text-muted">Nothing here. Add a task above.</p>
      )}
    </div>
  )
}

/** The blush card at the top: three counts (each jumps to its section) and where to start. */
function Summary({ view }: { view: TodayView }) {
  function jump(section: TodaySection) {
    document.getElementById(`section-${section}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  return (
    <section aria-label="Summary" className="flex flex-col gap-4 rounded-3xl bg-accent-soft p-5">
      <ul className="grid grid-cols-3 gap-2">
        {summaryStats(view).map((stat) => (
          <li key={stat.section}>
            <button
              type="button"
              disabled={stat.count === 0}
              aria-label={`${stat.count} ${stat.label.toLowerCase()}`}
              onClick={() => jump(stat.section)}
              className="flex w-full flex-col items-start rounded-2xl bg-surface/70 px-3 py-2 text-left disabled:opacity-60"
            >
              <span
                className={`font-display text-4xl leading-tight ${stat.section === 'overdue' && stat.count > 0 ? 'text-danger' : ''}`}
              >
                {stat.count}
              </span>
              <span className="text-xs text-muted">{stat.label}</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="text-sm font-medium">{summaryHeadline(view)}</p>
    </section>
  )
}
