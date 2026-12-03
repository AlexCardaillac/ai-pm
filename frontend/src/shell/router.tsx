import { Navigate, type RouteObject, createBrowserRouter } from 'react-router'

import { features } from '../features/index.ts'
import Layout from './Layout.tsx'
import Login from './Login.tsx'
import Settings from './Settings.tsx'

export const routes: RouteObject[] = [
  { path: '/login', element: <Login /> },
  {
    element: <Layout />,
    children: [
      { index: true, element: <Navigate to="/today" replace /> },
      ...features.flatMap((feature) => feature.routes),
      { path: '/settings', element: <Settings /> },
      { path: '*', element: <Navigate to="/today" replace /> },
    ],
  },
]

export function createRouter() {
  return createBrowserRouter(routes)
}
