import { type RefObject, useCallback, useEffect, useRef } from 'react'

/** How close to the bottom (px) still counts as "at the bottom". */
export const STICK_THRESHOLD = 80

function distanceFromBottom(): number {
  const page = document.documentElement
  return page.scrollHeight - window.scrollY - window.innerHeight
}

function scrollToBottom(): void {
  // Instant: a smooth scroll fires scroll events on the way down, which would read as the
  // owner scrolling up, and it lags behind streamed text.
  window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })
}

/**
 * Keeps the window scrolled to the very bottom while `content` grows (a chat): from the
 * start, and for as long as the owner stays near the bottom. Scrolling up to read lets go;
 * scrolling back down, or calling the returned `stick()` (on send), holds on again.
 * The window is the scroller, so the shell's bottom padding (room for the fixed message box
 * and navigation) is included: the last line ends above them, not behind them.
 */
export function useStickToBottom(content: RefObject<HTMLElement | null>): () => void {
  const stuck = useRef(true)
  // Where the page was at the last scroll we know of (ours or the owner's).
  const lastY = useRef(0)
  const toBottom = useCallback(() => {
    scrollToBottom()
    lastY.current = window.scrollY
  }, [])

  useEffect(() => {
    const element = content.current
    if (!element) return
    const follow = () => {
      if (stuck.current) toBottom()
    }
    lastY.current = window.scrollY
    const onScroll = () => {
      const movedUp = window.scrollY < lastY.current
      lastY.current = window.scrollY
      const near = distanceFromBottom() <= STICK_THRESHOLD
      // Only moving up lets go. A scroll event can arrive after the content has grown again
      // (our own scroll is reported a frame later): the page is then far from the bottom
      // without anyone having scrolled away. Content shrinking moves up too, but stays near.
      if (near) stuck.current = true
      else if (movedUp) stuck.current = false
    }
    const observer = new ResizeObserver(follow)
    observer.observe(element)
    window.addEventListener('scroll', onScroll, { passive: true })
    // The phone keyboard or a rotation changes the viewport, not the content.
    window.addEventListener('resize', follow)
    follow()
    return () => {
      observer.disconnect()
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', follow)
    }
  }, [content, toBottom])

  return useCallback(() => {
    stuck.current = true
    toBottom()
  }, [toBottom])
}
