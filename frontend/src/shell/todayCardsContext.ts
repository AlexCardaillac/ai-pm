// The Today screen's card slot. The layout fills it from the features' manifests
// (`todayCards`), and the tasks feature's Today screen renders it (<TodayCards />), so
// neither feature imports the other.
import { type ComponentType, createContext } from 'react'

export const TodayCardsContext = createContext<ComponentType[]>([])
