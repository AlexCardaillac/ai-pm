import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { SKIP_WAITING, applyUpdate } from './applyUpdate.ts'

function fakeContainer(waiting: { postMessage: (message: unknown) => void } | null) {
  const target = new EventTarget()
  return {
    container: {
      getRegistration: async () => ({ waiting }) as unknown as ServiceWorkerRegistration,
      addEventListener: target.addEventListener.bind(target),
      removeEventListener: target.removeEventListener.bind(target),
    },
    takeControl: () => target.dispatchEvent(new Event('controllerchange')),
  }
}

describe('applyUpdate', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('asks the waiting worker to take over, then reloads when it does', async () => {
    const postMessage = vi.fn()
    const { container, takeControl } = fakeContainer({ postMessage })
    const reload = vi.fn()

    const done = applyUpdate(container, reload)
    await vi.advanceTimersByTimeAsync(0)
    expect(postMessage).toHaveBeenCalledWith(SKIP_WAITING)
    expect(reload).not.toHaveBeenCalled()

    takeControl()
    await done
    expect(reload).toHaveBeenCalledOnce()
  })

  it('reloads anyway when the new worker never reports taking control', async () => {
    const { container } = fakeContainer({ postMessage: vi.fn() })
    const reload = vi.fn()

    const done = applyUpdate(container, reload, 3000)
    await vi.advanceTimersByTimeAsync(2999)
    expect(reload).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    await done
    expect(reload).toHaveBeenCalledOnce()
  })

  it('reloads at once when no worker is waiting', async () => {
    const { container } = fakeContainer(null)
    const reload = vi.fn()

    await applyUpdate(container, reload)
    expect(reload).toHaveBeenCalledOnce()
  })
})
