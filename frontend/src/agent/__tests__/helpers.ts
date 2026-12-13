import type { TraceNode } from '@/api/agent'

export function node(id: string, status: TraceNode['status']): TraceNode {
  return { id, node_id: id, title: id, node_type: 'llm', index: 1, status, elapsed_s: null, outputs: {} }
}
