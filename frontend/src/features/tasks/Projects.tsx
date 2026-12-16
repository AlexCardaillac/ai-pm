import { Link, useParams } from 'react-router'

import { PageHeader } from '../../ui/PageHeader.tsx'
import { card, pill, sectionTitle } from '../../ui/styles.ts'
import { CachedBanner } from './CachedBanner.tsx'
import { dueLabel, ownerToday } from './dates.ts'
import { useProjects, useTasks } from './queries.ts'

const TILES = [
  'bg-tile-rose text-tile-rose-ink',
  'bg-tile-olive text-tile-olive-ink',
  'bg-tile-taupe text-tile-taupe-ink',
  'bg-tile-mauve text-tile-mauve-ink',
]

/** A stable tile colour per project, from its name. */
function tileFor(name: string): string {
  let hash = 0
  for (const char of name.toLowerCase()) hash = (hash * 31 + (char.codePointAt(0) ?? 0)) >>> 0
  return TILES[hash % TILES.length] ?? TILES[0]!
}

function Tile({ name, large = false }: { name: string; large?: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={`flex shrink-0 items-center justify-center rounded-2xl font-display ${large ? 'size-14 text-3xl' : 'size-11 text-2xl'} ${tileFor(name)}`}
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  )
}

export function Projects() {
  const projects = useProjects()
  return (
    <div className="flex flex-col gap-5 py-6">
      <PageHeader title="Projects" eyebrow="Add one with #name in quick add" />
      <CachedBanner cachedAt={projects.data?.cachedAt ?? null} />
      {projects.isError && !projects.data && <p role="alert">{projects.error.message}</p>}
      {projects.data?.data.length === 0 && (
        <p className="py-12 text-center text-muted">No projects yet. Add one with #name in quick add.</p>
      )}
      <ul className="grid grid-cols-2 gap-3">
        {projects.data?.data.map((project) => (
          <li key={project.id}>
            <Link
              to={`/projects/${encodeURIComponent(project.name)}`}
              className={`${card} flex h-full min-h-36 flex-col justify-between gap-4 p-4 active:scale-[0.98]`}
            >
              <Tile name={project.name} />
              <span className="flex flex-col gap-1">
                <span className="truncate font-semibold">#{project.name}</span>
                <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
                  <span>{project.open_count} open</span>
                  {project.overdue_count > 0 && (
                    <span className={`${pill} bg-danger-soft font-semibold text-danger`}>
                      {project.overdue_count} overdue
                    </span>
                  )}
                </span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function ProjectTasks() {
  const name = useParams().name ?? ''
  const tasks = useTasks({ project: name })
  const today = ownerToday()
  const open = (tasks.data?.data ?? []).filter((task) => task.status !== 'done')
  const done = (tasks.data?.data ?? []).filter((task) => task.status === 'done')
  const overdue = open.filter((task) => task.due_date !== null && task.due_date < today).length

  return (
    <div className="flex flex-col gap-5 py-6">
      <PageHeader
        compact
        back={{ to: '/projects', label: 'Projects' }}
        title={
          <span className="flex items-center gap-3">
            <Tile name={name} large />
            <span className="min-w-0 truncate">#{name}</span>
          </span>
        }
        eyebrow={tasks.data ? `${open.length} open${overdue ? ` · ${overdue} overdue` : ''} · ${done.length} done` : undefined}
      />
      <CachedBanner cachedAt={tasks.data?.cachedAt ?? null} />
      {[
        { title: 'Open', items: open },
        { title: 'Done', items: done },
      ].map(({ title, items }) =>
        items.length === 0 ? null : (
          <section key={title} className="flex flex-col gap-2">
            <h2 className={sectionTitle}>{title}</h2>
            <ul className={`${card} flex flex-col divide-y divide-line overflow-hidden`}>
              {items.map((task) => {
                const late = task.status !== 'done' && task.due_date !== null && task.due_date < today
                return (
                  <li key={task.id}>
                    <Link to={`/tasks/${task.id}`} className="flex min-h-14 items-center justify-between gap-3 px-4">
                      <span className={`truncate ${task.status === 'done' ? 'text-muted line-through' : ''}`}>
                        {task.title}
                      </span>
                      {task.due_date && (
                        <span
                          className={`shrink-0 text-xs ${late ? `${pill} bg-danger-soft font-semibold text-danger` : 'text-muted'}`}
                        >
                          {dueLabel(task.due_date, today)}
                        </span>
                      )}
                    </Link>
                  </li>
                )
              })}
            </ul>
          </section>
        ),
      )}
    </div>
  )
}
