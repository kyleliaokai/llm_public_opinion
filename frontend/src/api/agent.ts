import { ApiError, apiPost, apiRequest, buildUrl, detailOf } from './client'
import { parseSSE } from '@/agent/sse'

export interface AgentFile { id: string; filename: string; type: string; mime_type: string; size: number; url: string }
export type NodeStatus = 'running' | 'succeeded' | 'failed' | 'stopped'
export interface TraceNode {
  id: string; node_id: string; title: string; node_type: string; index: number
  status: NodeStatus; elapsed_s: number | null
  progress?: string | null; tokens?: number | null
  outputs: Record<string, string>; error?: string | null
}
export interface Trace {
  message_id: string; conversation_id: string; workflow_run_id: string; query: string
  status: 'running' | 'succeeded' | 'stopped' | 'failed'
  elapsed_s: number | null; total_tokens: number; nodes: TraceNode[]; created_at: string
}
export interface AgentMessage {
  id: string; query: string; answer: string; files: AgentFile[]
  feedback: 'like' | 'dislike' | null; created_at: number; trace: Trace | null
}
export interface Conversation { id: string; name: string; updated_at: number }
export interface ChatEnd {
  status: 'succeeded' | 'stopped' | 'failed'
  conversation_id: string; message_id: string; answer: string; files: AgentFile[]
  total_tokens: number; elapsed_s: number | null; error?: string | null
}
export type ChatEvent =
  | { event: 'meta'; data: { conversation_id: string; message_id: string; task_id: string; workflow_run_id: string } }
  | { event: 'node'; data: TraceNode }
  | { event: 'answer'; data: { text: string } }
  | { event: 'answer_replace'; data: { text: string } }
  | { event: 'end'; data: ChatEnd }
  | { event: 'error'; data: { message: string } }

const BASE = '/api/agent'

// 智能体接口不依赖演示模式，GET 也走不带 X-Demo-Mode 的 apiRequest。
export const agentApi = {
  authStatus: () => apiRequest<{ required: boolean; ok: boolean }>(`${BASE}/auth`),
  login: (code: string) => apiPost<{ ok: boolean }>(`${BASE}/auth`, { code }),
  logout: () => apiPost<{ ok: boolean }>(`${BASE}/logout`, {}),
  parameters: () => apiRequest<Record<string, unknown>>(`${BASE}/parameters`),
  conversations: (lastId?: string) =>
    apiRequest<{ items: Conversation[]; has_more: boolean }>(buildUrl(`${BASE}/conversations`, { last_id: lastId })),
  messages: (cid: string) =>
    apiRequest<{ items: AgentMessage[] }>(`${BASE}/conversations/${encodeURIComponent(cid)}/messages`),
  // 所有专家共用同一份对话记录，删除对所有人生效
  deleteConversation: (cid: string) =>
    apiRequest<{ ok: boolean }>(`${BASE}/conversations/${encodeURIComponent(cid)}`, { method: 'DELETE' }),
  stop: (taskId: string) => apiPost<{ ok: boolean }>(`${BASE}/stop`, { task_id: taskId }),
  feedback: (mid: string, rating: 'like' | 'dislike' | null, content?: string) =>
    apiPost<{ ok: boolean }>(`${BASE}/messages/${encodeURIComponent(mid)}/feedback`, { rating, content }),
}

export async function* streamChat(
  query: string, conversationId: string | null, signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const res = await fetch(`${BASE}/chat`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, conversation_id: conversationId }),
  })
  if (!res.ok) {
    let body: any = null
    try { body = await res.json() } catch { /* non-JSON error page */ }
    throw new ApiError(res.status, detailOf(body, res.status))
  }
  if (!res.body) throw new ApiError(res.status, '响应没有数据流')
  for await (const { event, data } of parseSSE(res.body)) {
    yield { event, data: JSON.parse(data) } as ChatEvent
  }
}
