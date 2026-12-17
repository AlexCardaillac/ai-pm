import { type CSSProperties, type MouseEvent, type PointerEvent, useRef, useState } from 'react'

/** How far a swipe must travel, in px, to count. */
export const SWIPE_THRESHOLD = 80

interface Gesture {
  x: number
  y: number
  horizontal: boolean | null
}

interface Options {
  /** Swiped right past the threshold. Without it, the row doesn't move right. */
  onRight?: () => void
  /** Swiped left past the threshold. Without it, the row doesn't move left. */
  onLeft?: () => void
}

/**
 * A horizontal swipe on a list row. Spread `handlers` and `style` on the sliding surface
 * (with `touch-pan-y` so vertical scrolling still works); `offset` says which way it is
 * going, for the hint behind it. A click that ends a swipe is swallowed, so a swiped link
 * doesn't open.
 */
export function useSwipe({ onRight, onLeft }: Options) {
  const [offset, setOffset] = useState(0)
  const gesture = useRef<Gesture | null>(null)
  const swiped = useRef(false)

  function clamp(dx: number): number {
    if (dx > 0 && !onRight) return 0
    if (dx < 0 && !onLeft) return 0
    return dx
  }

  const handlers = {
    onPointerDown(event: PointerEvent) {
      gesture.current = { x: event.clientX, y: event.clientY, horizontal: null }
      swiped.current = false
    },
    onPointerMove(event: PointerEvent) {
      const start = gesture.current
      if (!start) return
      const dx = event.clientX - start.x
      const dy = event.clientY - start.y
      if (start.horizontal === null && Math.hypot(dx, dy) > 8) {
        start.horizontal = Math.abs(dx) > Math.abs(dy)
        if (start.horizontal) event.currentTarget.setPointerCapture(event.pointerId)
      }
      if (start.horizontal) setOffset(clamp(dx))
    },
    onPointerUp() {
      const start = gesture.current
      gesture.current = null
      if (start?.horizontal) {
        swiped.current = true
        if (offset >= SWIPE_THRESHOLD) onRight?.()
        else if (offset <= -SWIPE_THRESHOLD) onLeft?.()
      }
      setOffset(0)
    },
    onPointerCancel() {
      gesture.current = null
      setOffset(0)
    },
    onClickCapture(event: MouseEvent) {
      if (swiped.current) {
        event.preventDefault()
        event.stopPropagation()
        swiped.current = false
      }
    },
  }

  const style: CSSProperties = {
    transform: `translateX(${offset}px)`,
    transition: offset === 0 ? 'transform 150ms' : 'none',
  }

  return { offset, handlers, style }
}
