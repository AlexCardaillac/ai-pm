// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { SWIPE_THRESHOLD } from '../../ui/useSwipe.ts'
import { ChatRow } from './ChatRow.tsx'
import { RenameForm } from './RenameForm.tsx'
import type { Thread } from './types.ts'

const thread: Thread = {
  id: '00000000-0000-4000-8000-000000000001',
  title: 'Sonar paper tasks',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  pending_approval: null,
  running: false,
  titling: false,
}

beforeAll(() => {
  // jsdom has no pointer capture.
  HTMLElement.prototype.setPointerCapture = () => {}
})

afterEach(cleanup)

function drag(element: HTMLElement, dx: number) {
  fireEvent.pointerDown(element, { clientX: 200, clientY: 100, pointerId: 1 })
  fireEvent.pointerMove(element, { clientX: 200 + dx / 2, clientY: 100, pointerId: 1 })
  fireEvent.pointerMove(element, { clientX: 200 + dx, clientY: 100, pointerId: 1 })
  fireEvent.pointerUp(element, { clientX: 200 + dx, clientY: 100, pointerId: 1 })
}

function renderRow(row: Thread = thread) {
  const onDelete = vi.fn()
  render(
    <MemoryRouter>
      <ul>
        <ChatRow thread={row} onDelete={onDelete} />
      </ul>
    </MemoryRouter>,
  )
  return { onDelete, link: screen.getByRole('link') }
}

describe('ChatRow', () => {
  it('swipe left past the threshold asks to delete', () => {
    const { onDelete, link } = renderRow()
    drag(link, -(SWIPE_THRESHOLD + 10))
    expect(onDelete).toHaveBeenCalledWith(thread)
  })

  it('a short swipe, or a swipe right, does nothing', () => {
    const { onDelete, link } = renderRow()
    drag(link, -(SWIPE_THRESHOLD - 20))
    drag(link, SWIPE_THRESHOLD + 10)
    expect(onDelete).not.toHaveBeenCalled()
    expect(link.style.transform).toBe('translateX(0px)')
  })

  it("a running chat doesn't swipe", () => {
    const { onDelete, link } = renderRow({ ...thread, running: true })
    drag(link, -(SWIPE_THRESHOLD + 10))
    expect(onDelete).not.toHaveBeenCalled()
  })
})

describe('RenameForm', () => {
  function renderForm(title = 'Sonar paper tasks') {
    const onSave = vi.fn()
    const onCancel = vi.fn()
    render(<RenameForm title={title} saving={false} onSave={onSave} onCancel={onCancel} />)
    const input = screen.getByRole('textbox', { name: 'Chat title' })
    const save = screen.getByRole('button', { name: 'Save' })
    return { onSave, onCancel, input, save }
  }

  it('saves the new title with its spaces tidied', () => {
    const { onSave, input, save } = renderForm()
    fireEvent.change(input, { target: { value: '  Paper   revisions ' } })
    fireEvent.click(save)
    expect(onSave).toHaveBeenCalledWith('Paper revisions')
  })

  it("can't save a blank title", () => {
    const { onSave, input, save } = renderForm()
    fireEvent.change(input, { target: { value: '   ' } })
    expect(save).toHaveProperty('disabled', true)
    fireEvent.submit(input)
    expect(onSave).not.toHaveBeenCalled()
  })

  it('an unchanged title or Escape cancels', () => {
    const { onSave, onCancel, input, save } = renderForm()
    fireEvent.click(save)
    fireEvent.keyDown(input, { key: 'Escape' })
    expect(onSave).not.toHaveBeenCalled()
    expect(onCancel).toHaveBeenCalledTimes(2)
  })
})
