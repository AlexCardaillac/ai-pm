// The enabled frontend features, in navigation order. The shell reads only this list.
import { chat } from './chat/index.tsx'
import { tasks } from './tasks/index.tsx'
import type { FeatureManifest } from './types.ts'

export const features: FeatureManifest[] = [tasks, chat]
