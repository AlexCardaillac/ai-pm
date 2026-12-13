/** "14:05" today, "Thu 3 Dec" otherwise, in the device's timezone. */
export function timeLabel(iso: string, now: Date = new Date()): string {
  const date = new Date(iso)
  const sameDay = date.toDateString() === now.toDateString()
  return sameDay
    ? date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
}
