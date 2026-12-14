import { Icon } from '../../ui/Icon.tsx'
import type { FeatureManifest, RouteHandle } from '../types.ts'
import { ProjectTasks, Projects } from './Projects.tsx'
import { QuickAdd } from './QuickAdd.tsx'
import TaskPage from './TaskPage.tsx'
import Today from './Today.tsx'

// The task screen's Save bar sits where the + would.
const ownSaveBar: RouteHandle = { hideFloatingAction: true }

export const tasks: FeatureManifest = {
  name: 'tasks',
  routes: [
    { path: '/today', element: <Today /> },
    { path: '/tasks/:id', element: <TaskPage />, handle: ownSaveBar },
    { path: '/projects', element: <Projects /> },
    { path: '/projects/:name', element: <ProjectTasks /> },
  ],
  navItems: [
    { to: '/today', label: 'Today', icon: <Icon name="sun" />, order: 10 },
    { to: '/projects', label: 'Projects', icon: <Icon name="folder" />, order: 20 },
  ],
  floatingAction: QuickAdd,
}
