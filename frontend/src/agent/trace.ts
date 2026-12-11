import type { TraceNode } from '@/api/agent'

export function mergeNode(nodes: TraceNode[], n: TraceNode): TraceNode[] {
  const i = nodes.findIndex((x) => x.id === n.id)
  if (i < 0) return [...nodes, n]
  const next = nodes.slice()
  next[i] = n
  return next
}

// 与设计 §5.6 的对照表一致；表外的类型直接显示原值
const LABELS: Record<string, string> = {
  llm: '大模型', code: '代码', 'http-request': '接口', 'if-else': '条件',
  assigner: '变量', 'variable-assigner': '变量',
  answer: '回复', start: '开始', 'knowledge-retrieval': '知识检索',
}

export function typeLabel(t: string): string {
  return LABELS[t] ?? t
}

export function formatOutput(v: string): { json: boolean; text: string } {
  const s = v.trim()
  if (s.startsWith('{') || s.startsWith('[')) {
    try { return { json: true, text: JSON.stringify(JSON.parse(s), null, 2) } } catch { /* plain text */ }
  }
  return { json: false, text: v }
}
