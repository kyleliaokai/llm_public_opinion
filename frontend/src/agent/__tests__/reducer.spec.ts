import { describe, it, expect } from 'vitest'
import { newTurn, turnFromMessage, applyChatEvent } from '../reducer'
import type { AgentFile, AgentMessage } from '@/api/agent'
import { node } from './helpers'

const FILE: AgentFile = { id: 'f', filename: 'a.docx', type: 'document', mime_type: 'x', size: 1, url: '/api/agent/files/c/m/f' }

describe('reducer', () => {
  it('builds a turn from a stream', () => {
    const t = newTurn('问')
    applyChatEvent(t, { event: 'meta', data: { conversation_id: 'c', message_id: 'm', task_id: 't', workflow_run_id: 'w' } })
    applyChatEvent(t, { event: 'node', data: { ...node('n1', 'running'), progress: '正在查询' } })
    applyChatEvent(t, { event: 'answer', data: { text: '半' } })
    expect([t.id, t.taskId, t.progress, t.answer, t.trace!.nodes.length, t.status]).toEqual(['m', 't', '正在查询', '半', 1, 'running'])
    applyChatEvent(t, { event: 'end', data: { status: 'succeeded', conversation_id: 'c', message_id: 'm', answer: '全文', files: [FILE], total_tokens: 9, elapsed_s: 1.5 } })
    expect([t.answer, t.files.length, t.status, t.trace!.status, t.trace!.total_tokens]).toEqual(['全文', 1, 'succeeded', 'succeeded', 9])
  })
  it('error then end(failed) keeps the error message', () => {
    const t = newTurn('问')
    applyChatEvent(t, { event: 'error', data: { message: 'Dify：超时' } })
    applyChatEvent(t, { event: 'end', data: { status: 'failed', conversation_id: 'c', message_id: 'm', answer: '', files: [], total_tokens: 0, elapsed_s: 1, error: null } })
    expect([t.error, t.status]).toEqual(['Dify：超时', 'failed'])
  })
  it('answer_replace replaces the answer', () => {
    const t = newTurn('问')
    applyChatEvent(t, { event: 'answer', data: { text: 'a' } })
    applyChatEvent(t, { event: 'answer_replace', data: { text: 'b' } })
    expect(t.answer).toBe('b')
  })
  it('turnFromMessage keeps stored trace or null', () => {
    const m: AgentMessage = { id: 'm', query: 'q', answer: 'a', files: [], feedback: null, created_at: 1, trace: null }
    const t = turnFromMessage(m)
    expect([t.trace, t.status, t.id]).toEqual([null, 'succeeded', 'm'])
  })
})
