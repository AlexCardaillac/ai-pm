import { Icon } from '../../ui/Icon.tsx'
import type { FeatureManifest } from '../types.ts'
import Approvals from './Approvals.tsx'
import ChatList from './ChatList.tsx'
import ChatThread from './ChatThread.tsx'
import { UsagePanel } from './UsagePanel.tsx'

export const chat: FeatureManifest = {
  name: 'chat',
  routes: [
    { path: '/chat', element: <ChatList /> },
    { path: '/chat/:id', element: <ChatThread /> },
    { path: '/approvals', element: <Approvals /> },
  ],
  navItems: [{ to: '/chat', label: 'Chat', icon: <Icon name="chat" />, order: 30 }],
  settingsPanel: UsagePanel,
}
