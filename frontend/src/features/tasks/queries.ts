// Server state for the tasks feature (TanStack Query). Every key starts with "tasks" or
// "projects", so one invalidation refreshes every view after a change.
import { type QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  type Task,
  type TaskPatch,
  type TodayView,
  type WithCacheInfo,
  api,
  unwrap,
  unwrapWithCacheInfo,
} from '../../api/client.ts'

export const keys = {
  all: ['tasks'] as const,
  today: ['tasks', 'today'] as const,
  list: (params: TaskFilters) => ['tasks', 'list', params] as const,
  detail: (id: number) => ['tasks', 'detail', id] as const,
  history: (id: number) => ['tasks', 'history', id] as const,
  projects: ['projects'] as const,
}

export interface TaskFilters {
  status?: Task['status']
  project?: string
  q?: string
}

export function invalidateTasks(queryClient: QueryClient): Promise<void> {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: keys.all }),
    queryClient.invalidateQueries({ queryKey: keys.projects }),
  ]).then(() => undefined)
}

export function useToday() {
  return useQuery({
    queryKey: keys.today,
    queryFn: () => unwrapWithCacheInfo(api.GET('/api/views/today')),
  })
}

export function useTasks(filters: TaskFilters, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: keys.list(filters),
    queryFn: () => unwrapWithCacheInfo(api.GET('/api/tasks', { params: { query: filters } })),
    enabled: options.enabled,
  })
}

export function useTask(id: number) {
  return useQuery({
    queryKey: keys.detail(id),
    queryFn: () => unwrap(api.GET('/api/tasks/{task_id}', { params: { path: { task_id: id } } })),
  })
}

export function useTaskHistory(id: number) {
  return useQuery({
    queryKey: keys.history(id),
    queryFn: () =>
      unwrap(api.GET('/api/tasks/{task_id}/history', { params: { path: { task_id: id } } })),
  })
}

export function useProjects() {
  return useQuery({
    queryKey: keys.projects,
    queryFn: () => unwrapWithCacheInfo(api.GET('/api/projects')),
  })
}

export function patchTask(id: number, body: TaskPatch): Promise<Task> {
  return unwrap(api.PATCH('/api/tasks/{task_id}', { params: { path: { task_id: id } }, body }))
}

const SECTIONS = ['overdue', 'due_today', 'in_progress', 'blocked', 'up_next'] as const

/** The Today view without one task: the optimistic step of done and snooze. */
export function withoutTask(view: TodayView, id: number): TodayView {
  const next = { ...view }
  for (const section of SECTIONS) next[section] = view[section].filter((task) => task.id !== id)
  return next
}

/**
 * Change a task from the Today list: it leaves the list at once (optimistic), comes back if
 * the server refuses, and every view refreshes afterwards.
 */
export function useTodayChange() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: TaskPatch }) => patchTask(id, patch),
    onMutate: async ({ id }) => {
      await queryClient.cancelQueries({ queryKey: keys.today })
      const previous = queryClient.getQueryData<WithCacheInfo<TodayView>>(keys.today)
      if (previous) {
        queryClient.setQueryData(keys.today, { ...previous, data: withoutTask(previous.data, id) })
      }
      return { previous }
    },
    onError: (_error, _variables, context) => {
      if (context?.previous) queryClient.setQueryData(keys.today, context.previous)
    },
    onSettled: () => invalidateTasks(queryClient),
  })
}

export function useUpdateTask(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (patch: TaskPatch) => patchTask(id, patch),
    onSuccess: (task) => queryClient.setQueryData(keys.detail(id), task),
    onSettled: () => invalidateTasks(queryClient),
  })
}

export function useDeleteTask() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      unwrap(api.DELETE('/api/tasks/{task_id}', { params: { path: { task_id: id } } })),
    onSettled: () => invalidateTasks(queryClient),
  })
}

export function useDependencyChange(id: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ dependsOn, add }: { dependsOn: number; add: boolean }) =>
      add
        ? unwrap(
            api.POST('/api/tasks/{task_id}/dependencies', {
              params: { path: { task_id: id } },
              body: { depends_on_id: dependsOn },
            }),
          )
        : unwrap(
            api.DELETE('/api/tasks/{task_id}/dependencies/{depends_on_id}', {
              params: { path: { task_id: id, depends_on_id: dependsOn } },
            }),
          ),
    onSuccess: (task) => queryClient.setQueryData(keys.detail(id), task),
    onSettled: () => invalidateTasks(queryClient),
  })
}
