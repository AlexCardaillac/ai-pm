// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { type ChipTool, ToolChips } from './parts.tsx'

afterEach(cleanup)

const added: ChipTool = {
  call_id: 'c1',
  name: 'add_task',
  ok: true,
  summary: 'Draft intro',
  task: { id: 7, project: 'Sonar paper' },
}

describe('ToolChips', () => {
  it("shows a task's project, and opens the task when tapped", () => {
    const open = vi.fn()
    render(<ToolChips tools={[added]} onOpenTask={open} />)
    const chip = screen.getByRole('button', { name: /Draft intro/ })
    expect(chip.textContent).toContain('Sonar paper')
    fireEvent.click(chip)
    expect(open).toHaveBeenCalledWith(7)
  })

  it('opens a task without a project too, and shows no project', () => {
    const open = vi.fn()
    render(<ToolChips tools={[{ ...added, task: { id: 8, project: null } }]} onOpenTask={open} />)
    fireEvent.click(screen.getByRole('button', { name: /Draft intro/ }))
    expect(open).toHaveBeenCalledWith(8)
    expect(document.querySelector('[data-project]')).toBeNull()
  })

  it('leaves other chips as plain labels', () => {
    render(
      <ToolChips
        tools={[
          { call_id: 'a', name: 'list_tasks', ok: true, summary: '2 results', task: null },
          { call_id: 'b', name: 'add_task', ok: false, summary: 'No such project', task: null },
          { call_id: 'c', name: 'add_task', ok: null, summary: null },
        ]}
        onOpenTask={vi.fn()}
      />,
    )
    expect(screen.queryAllByRole('button')).toHaveLength(0)
    expect(screen.getAllByRole('listitem')).toHaveLength(3)
  })

  it('shows the project but no button where nothing can open a preview', () => {
    render(<ToolChips tools={[added]} />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(screen.getByRole('listitem').textContent).toContain('Sonar paper')
  })
})
