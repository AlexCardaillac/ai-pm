import type { FeatureManifest } from '../types.ts'
import { ProjectTasks, Projects } from './Projects.tsx'
import { QuickAdd } from './QuickAdd.tsx'
import TaskPage from './TaskPage.tsx'
import Today from './Today.tsx'

export const tasks: FeatureManifest = {
  name: 'tasks',
  routes: [
    { path: '/today', element: <Today /> },
    { path: '/tasks/:id', element: <TaskPage /> },
    { path: '/projects', element: <Projects /> },
    { path: '/projects/:name', element: <ProjectTasks /> },
  ],
  navItems: [
    { to: '/today', label: 'Today', icon: '☀︎', order: 10 },
    { to: '/projects', label: 'Projects', icon: '▦', order: 20 },
  ],
  floatingAction: QuickAdd,
}
