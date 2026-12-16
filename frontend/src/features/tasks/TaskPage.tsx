import { type FormEvent, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'

import type { Priority, Status, Task, TaskEvent, TaskPatch } from '../../api/client.ts'
import { useToast } from '../../shell/useToast.ts'
import { Icon } from '../../ui/Icon.tsx'
import { BackButton } from '../../ui/PageHeader.tsx'
import { Segmented } from '../../ui/Segmented.tsx'
import { button, card, field, sectionTitle } from '../../ui/styles.ts'
import { dateTimeLabel } from './dates.ts'
import {
  useDeleteTask,
  useDependencyChange,
  useProjects,
  useTask,
  useTaskHistory,
  useTasks,
  useUpdateTask,
} from './queries.ts'

const STATUSES: { value: Status; label: string }[] = [
  { value: 'todo', label: 'To do' },
  { value: 'in_progress', label: 'In progress' },
  { value: 'blocked', label: 'Blocked' },
  { value: 'done', label: 'Done' },
]
const PRIORITIES: { value: Priority; label: string }[] = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
]

const inputClass = field
const label = 'flex flex-col gap-2 text-sm font-medium text-muted'

/** datetime-local works in the device's timezone; the API wants an instant with an offset. */
function toLocalInput(instant: string | null): string {
  if (!instant) return ''
  const date = new Date(instant)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function fromLocalInput(value: string): string | null {
  return value ? new Date(value).toISOString() : null
}

interface Draft {
  title: string
  notes: string
  project: string
  status: Status
  priority: Priority
  due_date: string
  remind_at: string
}

function draftOf(task: Task): Draft {
  return {
    title: task.title,
    notes: task.notes,
    project: task.project ?? '',
    status: task.status,
    priority: task.priority,
    due_date: task.due_date ?? '',
    remind_at: toLocalInput(task.remind_at),
  }
}

/** Only the fields that changed, in the API's shape. */
function changes(task: Task, draft: Draft): TaskPatch {
  const before = draftOf(task)
  const patch: TaskPatch = {}
  if (draft.title.trim() !== before.title) patch.title = draft.title.trim()
  if (draft.notes !== before.notes) patch.notes = draft.notes
  if (draft.project.trim() !== before.project) patch.project = draft.project.trim() || null
  if (draft.status !== before.status) patch.status = draft.status
  if (draft.priority !== before.priority) patch.priority = draft.priority
  if (draft.due_date !== before.due_date) patch.due_date = draft.due_date || null
  if (draft.remind_at !== before.remind_at) patch.remind_at = fromLocalInput(draft.remind_at)
  return patch
}

export default function TaskPage() {
  const id = Number(useParams().id)
  const task = useTask(id)

  if (task.isPending) return <p className="py-6 text-muted">Loading…</p>
  if (task.isError) {
    return (
      <div className="flex flex-col gap-4 py-6">
        <p role="alert">{task.error.message}</p>
        <Link to="/today" className={button('secondary')}>
          Back to Today
        </Link>
      </div>
    )
  }
  // Keyed by updated_at: a saved change elsewhere resets the form to the server's values.
  return <TaskForm key={task.data.updated_at} task={task.data} />
}

function TaskForm({ task }: { task: Task }) {
  const [draft, setDraft] = useState<Draft>(() => draftOf(task))
  const update = useUpdateTask(task.id)
  const remove = useDeleteTask()
  const projects = useProjects()
  const navigate = useNavigate()
  const toast = useToast()
  const patch = changes(task, draft)
  const dirty = Object.keys(patch).length > 0

  function set<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft((current) => ({ ...current, [key]: value }))
  }

  // mutateAsync, not mutate's callbacks: a save remounts this form (keyed by updated_at),
  // and TanStack Query skips mutate() callbacks of unmounted components.
  async function save(event: FormEvent) {
    event.preventDefault()
    try {
      await update.mutateAsync(patch)
      toast.show({ message: 'Saved' })
    } catch (error) {
      toast.show({ message: `Not saved: ${(error as Error).message}` })
    }
  }

  function del() {
    if (!window.confirm(`Delete "${task.title}"? This can't be undone.`)) return
    remove.mutate(task.id, {
      onSuccess: () => void navigate('/today', { replace: true }),
      onError: (error) => toast.show({ message: `Not deleted: ${error.message}` }),
    })
  }

  return (
    <div className="flex flex-col gap-4 py-6">
      <div className="flex items-center justify-between gap-3 pt-2">
        <BackButton back={{ label: 'Back', onClick: () => void navigate(-1) }} />
        <button type="button" onClick={del} aria-label="Delete task" className={button('danger', { small: true })}>
          <Icon name="trash" className="size-4" />
          Delete
        </button>
      </div>
      <form id="task-form" onSubmit={save} className="flex flex-col gap-4">
        {/* A textarea so a long title wraps; field-sizing fits it to the text where supported. */}
        <textarea
          aria-label="Title"
          rows={2}
          required
          value={draft.title}
          onChange={(e) => set('title', e.target.value.replaceAll('\n', ' '))}
          className="field-sizing-content resize-none rounded-2xl bg-transparent font-display text-4xl leading-tight focus:bg-surface focus:outline-none"
        />
        <section className={`${card} flex flex-col gap-5 p-5`}>
          <Segmented
            legend="Status"
            name="status"
            value={draft.status}
            options={STATUSES}
            onChange={(value) => set('status', value)}
          />
          <Segmented
            legend="Priority"
            name="priority"
            value={draft.priority}
            options={PRIORITIES}
            onChange={(value) => set('priority', value)}
          />
          <label className={label}>
            Project
            <input
              className={inputClass}
              list="project-names"
              value={draft.project}
              onChange={(e) => set('project', e.target.value)}
            />
            <datalist id="project-names">
              {projects.data?.data.map((p) => <option key={p.id} value={p.name} />)}
            </datalist>
          </label>
        </section>
        <section className={`${card} grid grid-cols-2 gap-3 p-5`}>
          <label className={label}>
            Due
            <input type="date" className={inputClass} value={draft.due_date} onChange={(e) => set('due_date', e.target.value)} />
          </label>
          <label className={label}>
            Remind me
            <input
              type="datetime-local"
              className={inputClass}
              value={draft.remind_at}
              onChange={(e) => set('remind_at', e.target.value)}
            />
          </label>
        </section>
        <section className={`${card} p-5`}>
          <label className={label}>
            Notes
            <textarea
              className={`${inputClass} min-h-28 py-3`}
              value={draft.notes}
              onChange={(e) => set('notes', e.target.value)}
            />
          </label>
        </section>
      </form>
      <Dependencies task={task} />
      <History taskId={task.id} />
      {/* Save floats above the tab bar once something changed, within thumb reach. */}
      <div
        className={`fixed inset-x-0 bottom-[calc(4.75rem+env(safe-area-inset-bottom))] z-30 mx-auto flex max-w-xl justify-center px-4 transition ${dirty || update.isPending ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-4 opacity-0'}`}
      >
        <button
          type="submit"
          form="task-form"
          disabled={!dirty || update.isPending}
          className={`${button('primary')} w-full shadow-float`}
        >
          {update.isPending ? 'Saving…' : 'Save'}
        </button>
      </div>
    </div>
  )
}

function Dependencies({ task }: { task: Task }) {
  const [query, setQuery] = useState('')
  const all = useTasks({})
  const matches = useTasks({ q: query.trim() }, { enabled: query.trim().length > 0 })
  const change = useDependencyChange(task.id)
  const toast = useToast()
  const byId = new Map((all.data?.data ?? []).map((t) => [t.id, t]))
  const candidates = (matches.data?.data ?? [])
    .filter((t) => t.id !== task.id && !task.depends_on.includes(t.id))
    .slice(0, 8)

  async function run(dependsOn: number, add: boolean) {
    try {
      await change.mutateAsync({ dependsOn, add })
      if (add) setQuery('')
    } catch (error) {
      toast.show({ message: (error as Error).message })
    }
  }

  return (
    <section aria-labelledby="deps" className={`${card} flex flex-col gap-3 p-5`}>
      <h2 id="deps" className={sectionTitle}>
        Waits on
      </h2>
      {task.depends_on.length === 0 && <p className="text-sm text-muted">Nothing. This task can start any time.</p>}
      <ul className="flex flex-col gap-2">
        {task.depends_on.map((depId) => {
          const dep = byId.get(depId)
          return (
            <li key={depId} className="flex min-h-11 items-center gap-2 rounded-2xl bg-surface-2 pl-3">
              {task.blocked_by.includes(depId) ? (
                <Icon name="link" className="size-4 shrink-0 text-muted" />
              ) : (
                <Icon name="check" className="size-4 shrink-0 text-success" />
              )}
              <Link to={`/tasks/${depId}`} className="flex-1 truncate">
                {dep?.title ?? `Task ${depId}`}
              </Link>
              <button
                type="button"
                aria-label={`Stop waiting on ${dep?.title ?? `task ${depId}`}`}
                className="flex min-h-11 min-w-11 items-center justify-center text-muted"
                onClick={() => void run(depId, false)}
              >
                <Icon name="close" className="size-4" />
              </button>
            </li>
          )
        })}
      </ul>
      <input
        type="search"
        aria-label="Find a task this one waits on"
        placeholder="Add: search tasks…"
        className={inputClass}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      {candidates.length > 0 && (
        <ul className="flex flex-col gap-1">
          {candidates.map((t) => (
            <li key={t.id}>
              <button
                type="button"
                className="min-h-11 w-full truncate rounded-2xl px-3 text-left hover:bg-surface-2 active:bg-surface-2"
                onClick={() => void run(t.id, true)}
              >
                + {t.title}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function describe(event: TaskEvent): string {
  switch (event.type) {
    case 'task.created':
      return event.payload.imported ? 'Imported' : 'Created'
    case 'task.completed':
      return 'Completed'
    case 'task.unblocked':
      return 'Unblocked'
    case 'task.updated': {
      const changed = event.payload.changes
      const fields = changed && typeof changed === 'object' ? Object.keys(changed) : []
      return fields.length ? `Changed ${fields.join(', ').replaceAll('_', ' ')}` : 'Updated'
    }
    default:
      return event.type
  }
}

function History({ taskId }: { taskId: number }) {
  const history = useTaskHistory(taskId)
  return (
    <section aria-labelledby="history" className="flex flex-col gap-3 px-1 pb-20">
      <h2 id="history" className={sectionTitle}>
        History
      </h2>
      <ol className="flex flex-col gap-2 border-l border-line pl-4 text-sm">
        {history.data?.map((event) => (
          <li key={event.id} className="flex justify-between gap-4">
            <span>{describe(event)}</span>
            <time dateTime={event.occurred_at} className="text-muted">
              {dateTimeLabel(event.occurred_at)}
            </time>
          </li>
        ))}
      </ol>
    </section>
  )
}
