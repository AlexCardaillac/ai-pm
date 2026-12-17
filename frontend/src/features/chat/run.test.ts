import { describe, expect, it } from 'vitest'

import { type LiveRun, applyEvent, endRun, startRun, toChatEvent, toolLabel } from './run.ts'
import type { ChatEvent } from './types.ts'

function play(events: ChatEvent[], run: LiveRun = startRun('Hi')): LiveRun {
  return events.reduce(applyEvent, run)
}

describe('applyEvent', () => {
  it('appends tokens and finishes on done', () => {
    const run = play([
      { event: 'token', data: { text: 'Hel' } },
      { event: 'token', data: { text: 'lo' } },
      { event: 'done', data: {} },
    ])
    expect(run).toMatchObject({ userText: 'Hi', text: 'Hello', status: 'done' })
  })

  it('turns a tool chip into ok or failed when the tool ends', () => {
    const run = play([
      { event: 'tool_start', data: { call_id: 'a', name: 'list_tasks', args: {} } },
      { event: 'tool_start', data: { call_id: 'b', name: 'add_task', args: { title: 'x' } } },
      { event: 'tool_end', data: { call_id: 'a', name: 'list_tasks', ok: true, summary: '2 results' } },
    ])
    expect(run.tools).toEqual([
      { call_id: 'a', name: 'list_tasks', ok: true, summary: '2 results', task: null },
      { call_id: 'b', name: 'add_task', ok: null, summary: null, task: null },
    ])
    const failed = applyEvent(run, {
      event: 'tool_end',
      data: { call_id: 'b', name: '', ok: false, summary: 'No such project' },
    })
    expect(failed.tools[1]).toEqual({
      call_id: 'b',
      name: 'add_task',
      ok: false,
      summary: 'No such project',
      task: null,
    })
  })

  it('keeps the task a tool returned, for the chip', () => {
    const run = play([
      { event: 'tool_start', data: { call_id: 'a', name: 'add_task', args: {} } },
      {
        event: 'tool_end',
        data: { call_id: 'a', name: 'add_task', ok: true, summary: 'Draft intro', task: { id: 7, project: 'Sonar paper' } },
      },
    ])
    expect(run.tools[0]?.task).toEqual({ id: 7, project: 'Sonar paper' })
  })

  it('keeps the approval when done follows it', () => {
    const actions = [{ name: 'delete_task', args: { task_id: 3 }, description: 'Delete "Figures" (task 3)' }]
    const run = play([
      { event: 'approval_required', data: { actions } },
      { event: 'done', data: {} },
    ])
    expect(run.status).toBe('approval')
    expect(run.approval).toEqual(actions)
  })

  it('records errors', () => {
    const run = play([{ event: 'error', data: { code: 'rate_limited', message: 'Quota used up' } }])
    expect(run).toMatchObject({ status: 'error', error: { code: 'rate_limited', message: 'Quota used up' } })
  })
})

describe('endRun', () => {
  it('marks a stream that stopped without done as disconnected', () => {
    expect(endRun(startRun('Hi')).status).toBe('disconnected')
    expect(endRun(play([{ event: 'done', data: {} }])).status).toBe('done')
  })
})

describe('toChatEvent', () => {
  it('parses known events and ignores the rest', () => {
    expect(toChatEvent({ event: 'token', data: '{"text":"a"}' })).toEqual({ event: 'token', data: { text: 'a' } })
    expect(toChatEvent({ event: 'message', data: '{}' })).toBeNull()
    expect(toChatEvent({ event: 'token', data: 'not json' })).toBeNull()
  })
})

describe('toolLabel', () => {
  it('turns any tool name into words', () => {
    expect(toolLabel('suggest_next_tasks')).toBe('Suggest next tasks')
    expect(toolLabel('')).toBe('Tool')
  })
})
