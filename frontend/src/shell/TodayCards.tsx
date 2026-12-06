import { use } from 'react'

import { TodayCardsContext } from './todayCardsContext.ts'

/** The cards other features show at the top of Today (for example the morning briefing). */
export function TodayCards() {
  const cards = use(TodayCardsContext)
  return cards.map((Card, index) => <Card key={index} />)
}
