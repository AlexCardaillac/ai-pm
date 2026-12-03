import { Link, useParams } from 'react-router'

import { CachedBanner } from './CachedBanner.tsx'
import { dueLabel, ownerToday } from './dates.ts'
import { useProjects, useTasks } from './queries.ts'

export function Projects() {
  const projects = useProjects()
  return (
    <div className="flex flex-col gap-4 py-6">
      <h1 className="text-2xl font-bold">Projects</h1>
      <CachedBanner cachedAt={projects.data?.cachedAt ?? null} />
      {projects.isError && !projects.data && <p role="alert">{projects.error.message}</p>}
      {projects.data?.data.length === 0 && (
        <p className="text-zinc-500">No projects yet. Add one with #name in quick add.</p>
      )}
      <ul className="flex flex-col gap-2">
        {projects.data?.data.map((project) => (
          <li key={project.id}>
            <Link
              to={`/projects/${encodeURIComponent(project.name)}`}
              className="flex min-h-14 items-center justify-between rounded-xl bg-white px-4 shadow-sm dark:bg-zinc-800"
            >
              <span className="font-medium">#{project.name}</span>
              <span className="flex gap-3 text-sm text-zinc-500">
                <span>{project.open_count} open</span>
                {project.overdue_count > 0 && (
                  <span className="font-semibold text-red-600 dark:text-red-400">
                    {project.overdue_count} overdue
                  </span>
                )}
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

  return (
    <div className="flex flex-col gap-4 py-6">
      <Link to="/projects" className="text-sm text-sky-600">
        ← Projects
      </Link>
      <h1 className="text-2xl font-bold">#{name}</h1>
      <CachedBanner cachedAt={tasks.data?.cachedAt ?? null} />
      {[
        { title: 'Open', items: open },
        { title: 'Done', items: done },
      ].map(({ title, items }) =>
        items.length === 0 ? null : (
          <section key={title}>
            <h2 className="mb-2 text-sm font-semibold text-zinc-500">{title}</h2>
            <ul className="flex flex-col gap-2">
              {items.map((task) => (
                <li key={task.id}>
                  <Link
                    to={`/tasks/${task.id}`}
                    className="flex min-h-12 items-center justify-between gap-3 rounded-xl bg-white px-4 shadow-sm dark:bg-zinc-800"
                  >
                    <span className={`truncate ${task.status === 'done' ? 'text-zinc-500 line-through' : ''}`}>
                      {task.title}
                    </span>
                    {task.due_date && <span className="shrink-0 text-xs text-zinc-500">{dueLabel(task.due_date, today)}</span>}
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ),
      )}
    </div>
  )
}
