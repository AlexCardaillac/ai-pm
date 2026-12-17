// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { STICK_THRESHOLD, useStickToBottom } from './useStickToBottom.ts'

// jsdom has no layout and no ResizeObserver: fake the page height, the scroll position and
// the observer, and make window.scrollTo move the fake position.
let pageHeight = 2000
const viewport = 800
let resized: (() => void) | null = null

class FakeResizeObserver {
  constructor(callback: () => void) {
    resized = callback
  }
  observe() {}
  disconnect() {
    resized = null
  }
}

function setScroll(y: number) {
  Object.defineProperty(window, 'scrollY', { configurable: true, value: y })
}

const scrollTo = vi.fn((options: ScrollToOptions) => {
  setScroll(Math.min(options.top ?? 0, pageHeight - viewport))
})

function grow(by: number) {
  pageHeight += by
  act(() => resized?.())
}

function userScrollsTo(y: number) {
  setScroll(y)
  act(() => {
    window.dispatchEvent(new Event('scroll'))
  })
}

function renderChat() {
  const content = { current: document.createElement('div') }
  return renderHook(() => useStickToBottom(content))
}

beforeEach(() => {
  pageHeight = 2000
  setScroll(0)
  scrollTo.mockClear()
  vi.stubGlobal('ResizeObserver', FakeResizeObserver)
  vi.stubGlobal('innerHeight', viewport)
  window.scrollTo = scrollTo as unknown as typeof window.scrollTo
  Object.defineProperty(document.documentElement, 'scrollHeight', {
    configurable: true,
    get: () => pageHeight,
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const atBottom = () => window.scrollY + viewport === pageHeight

describe('useStickToBottom', () => {
  it('opens at the very bottom', () => {
    renderChat()
    expect(scrollTo).toHaveBeenCalledWith({ top: 2000, behavior: 'instant' })
    expect(atBottom()).toBe(true)
  })

  it('follows the content as it grows', () => {
    renderChat()
    grow(300)
    expect(atBottom()).toBe(true)
    grow(50)
    expect(atBottom()).toBe(true)
  })

  it('lets go when the owner scrolls up, and holds on again near the bottom', () => {
    renderChat()
    userScrollsTo(400)
    grow(300)
    expect(window.scrollY).toBe(400)

    userScrollsTo(pageHeight - viewport - STICK_THRESHOLD)
    grow(300)
    expect(atBottom()).toBe(true)
  })

  it("keeps following when our own scroll is reported after the content grew again", () => {
    renderChat()
    pageHeight += 400 // streamed text, not yet seen by the observer
    userScrollsTo(window.scrollY) // the late report of our last scroll: no move
    act(() => resized?.())
    expect(atBottom()).toBe(true)
  })

  it('stays on when the content shrinks under it', () => {
    renderChat()
    pageHeight -= 100
    userScrollsTo(pageHeight - viewport) // the browser clamps the position: a move up
    grow(300)
    expect(atBottom()).toBe(true)
  })

  it('stick() jumps back to the bottom and follows again', () => {
    const { result } = renderChat()
    userScrollsTo(100)
    act(() => result.current())
    expect(atBottom()).toBe(true)
    grow(200)
    expect(atBottom()).toBe(true)
  })

  it('stops observing when unmounted', () => {
    const { unmount } = renderChat()
    unmount()
    expect(resized).toBeNull()
  })
})
