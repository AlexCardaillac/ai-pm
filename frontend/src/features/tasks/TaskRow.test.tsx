// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import type { Task } from '../../api/client.ts'
import { withoutTask } from './queries.ts'
import { SWIPE_THRESHOLD, TaskRow } from './TaskRow.tsx'

const task: Task = {
  id: 7,
  client_id: '00000000-0000-4000-8000-000000000007',
  title: 'Reply to reviewers',
  notes: '',
  project: 'banq',
  project_id: 1,
  status: 'todo',
  priority: 'high',
  due_date: '2026-12-02',
  remind_at: null,
  source: 'quick_add',
  created_at: '2026-12-01T00:00:00Z',
  updated_at: '2026-12-01T00:00:00Z',
  completed_at: null,
  depends_on: [],
  blocked_by: [],
}

beforeAll(() => {
  // jsdom has no pointer capture.
  HTMLElement.prototype.setPointerCapture = () => {}
})

afterEach(cleanup)

function renderRow() {
  const onDone = vi.fn()
  const onSnooze = vi.fn()
  render(
    <MemoryRouter>
      <ul>
        <TaskRow task={task} today="2026-12-03" onDone={onDone} onSnooze={onSnooze} />
      </ul>
    </MemoryRouter>,
  )
  const surface = screen.getByRole('link').parentElement as HTMLElement
  return { onDone, onSnooze, surface }
}

function drag(element: HTMLElement, dx: number, dy = 0) {
  fireEvent.pointerDown(element, { clientX: 100, clientY: 100, pointerId: 1 })
  fireEvent.pointerMove(element, { clientX: 100 + dx / 2, clientY: 100 + dy / 2, pointerId: 1 })
  fireEvent.pointerMove(element, { clientX: 100 + dx, clientY: 100 + dy, pointerId: 1 })
  fireEvent.pointerUp(element, { clientX: 100 + dx, clientY: 100 + dy, pointerId: 1 })
}

describe('TaskRow', () => {
  it('swipe right past the threshold marks done', () => {
    const { onDone, onSnooze, surface } = renderRow()
    drag(surface, SWIPE_THRESHOLD + 10)
    expect(onDone).toHaveBeenCalledExactlyOnceWith(task)
    expect(onSnooze).not.toHaveBeenCalled()
  })

  it('swipe left past the threshold snoozes', () => {
    const { onDone, onSnooze, surface } = renderRow()
    drag(surface, -(SWIPE_THRESHOLD + 10))
    expect(onSnooze).toHaveBeenCalledExactlyOnceWith(task)
    expect(onDone).not.toHaveBeenCalled()
  })

  it('a short or vertical drag does nothing', () => {
    const { onDone, onSnooze, surface } = renderRow()
    drag(surface, SWIPE_THRESHOLD - 20)
    drag(surface, 150, 300) // mostly vertical: a scroll
    expect(onDone).not.toHaveBeenCalled()
    expect(onSnooze).not.toHaveBeenCalled()
  })

  it('has buttons for done and snooze, for keyboards and taps', () => {
    const { onDone, onSnooze } = renderRow()
    fireEvent.click(screen.getByRole('button', { name: 'Mark "Reply to reviewers" done' }))
    fireEvent.click(screen.getByRole('button', { name: 'Snooze "Reply to reviewers" to tomorrow' }))
    expect(onDone).toHaveBeenCalledOnce()
    expect(onSnooze).toHaveBeenCalledOnce()
  })

  it('shows project, due date and overdue state', () => {
    renderRow()
    const link = screen.getByRole('link')
    expect(link.textContent).toContain('#banq')
    expect(link.textContent).toContain('Yesterday')
    expect(link.getAttribute('href')).toBe('/tasks/7')
  })
})

describe('withoutTask', () => {
  it('removes the task from every section and keeps the rest', () => {
    const other = { ...task, id: 8 }
    const view = {
      date: '2026-12-03',
      overdue: [task],
      due_today: [other],
      in_progress: [],
      blocked: [],
      up_next: [],
    }
    expect(withoutTask(view, 7)).toEqual({ ...view, overdue: [], due_today: [other] })
  })
})
