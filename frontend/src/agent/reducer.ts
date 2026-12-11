import type { AgentFile, AgentMessage, ChatEvent, Trace } from '@/api/agent'
import { mergeNode } from './trace'

export interface UiTurn {
  key: string
  id: string | null
  query: string
  answer: string
  files: AgentFile[]
  feedback: 'like' | 'dislike' | null
  status: 'running' | 'succeeded' | 'stopped' | 'failed'
  error: string | null
  taskId: string | null
  trace: Trace | null
  progress: string | null
  startedAt: number
}

let seq = 0

export function newTurn(query: string): UiTurn {
  return {
    key: `t${Date.now()}-${seq++}`, id: null, query, answer: '', files: [], feedback: null,
    status: 'running', error: null, taskId: null, trace: null, progress: null, startedAt: Date.now(),
  }
}

/** 历史消息转成一轮；有执行过程记录时按记录还原已停止、失败，没有记录的按成功显示。 */
export function turnFromMessage(m: AgentMessage): UiTurn {
  const s = m.trace?.status
  const status = s === 'stopped' || s === 'failed' ? s : 'succeeded'
  return {
    key: m.id, id: m.id, query: m.query, answer: m.answer, files: m.files, feedback: m.feedback,
    status, error: status === 'failed' ? '运行失败' : null, taskId: null, trace: m.trace, progress: null,
    startedAt: m.created_at * 1000,
  }
}

function ensureTrace(t: UiTurn, conversationId = ''): Trace {
  if (!t.trace) {
    t.trace = {
      message_id: t.id ?? '', conversation_id: conversationId, workflow_run_id: '', query: t.query,
      status: 'running', elapsed_s: null, total_tokens: 0, nodes: [], created_at: new Date(t.startedAt).toISOString(),
    }
  }
  return t.trace
}

export function applyChatEvent(t: UiTurn, ev: ChatEvent): void {
  switch (ev.event) {
    case 'meta': {
      t.id = ev.data.message_id
      t.taskId = ev.data.task_id
      const tr = ensureTrace(t, ev.data.conversation_id)
      tr.message_id = ev.data.message_id
      tr.conversation_id = ev.data.conversation_id
      tr.workflow_run_id = ev.data.workflow_run_id
      break
    }
    case 'node': {
      const tr = ensureTrace(t)
      tr.nodes = mergeNode(tr.nodes, ev.data)
      if (ev.data.progress) t.progress = ev.data.progress
      break
    }
    case 'answer':
      t.answer += ev.data.text
      break
    case 'answer_replace':
      t.answer = ev.data.text
      break
    case 'error':
      t.error = ev.data.message
      break
    case 'end': {
      const d = ev.data
      t.id = d.message_id
      t.answer = d.answer
      t.files = d.files
      t.status = d.status
      t.progress = null
      t.taskId = null
      if (d.error) t.error = d.error
      const tr = ensureTrace(t, d.conversation_id)
      tr.status = d.status
      tr.total_tokens = d.total_tokens
      tr.elapsed_s = d.elapsed_s
      break
    }
  }
}
