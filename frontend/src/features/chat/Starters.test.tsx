// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Starters } from './Starters.tsx'

afterEach(cleanup)

function renderStarters(disabled = false) {
  const onSend = vi.fn()
  const onFill = vi.fn()
  render(<Starters disabled={disabled} onSend={onSend} onFill={onFill} />)
  return { onSend, onFill }
}

describe('Starters', () => {
  it('"Plan my day" is sent at once, on the planning model', () => {
    const { onSend, onFill } = renderStarters()
    fireEvent.click(screen.getByRole('button', { name: 'Plan my day' }))
    expect(onSend).toHaveBeenCalledWith('Plan my day', true)
    expect(onFill).not.toHaveBeenCalled()
  })

  it('ordinary starters use the routine model', () => {
    const { onSend } = renderStarters()
    fireEvent.click(screen.getByRole('button', { name: "What's blocked?" }))
    expect(onSend).toHaveBeenCalledWith("What's blocked, and what is it waiting on?", false)
  })

  it('"Find two hours for…" fills the message box instead of sending', () => {
    const { onSend, onFill } = renderStarters()
    fireEvent.click(screen.getByRole('button', { name: 'Find two hours for…' }))
    expect(onFill).toHaveBeenCalledWith('Find two hours this week for ')
    expect(onSend).not.toHaveBeenCalled()
  })

  it('offline, the chips are disabled', () => {
    renderStarters(true)
    for (const chip of screen.getAllByRole('button')) expect((chip as HTMLButtonElement).disabled).toBe(true)
  })
})
