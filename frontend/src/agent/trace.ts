import type { TraceNode } from '@/api/agent'

export function mergeNode(nodes: TraceNode[], n: TraceNode): TraceNode[] {
  const i = nodes.findIndex((x) => x.id === n.id)
  if (i < 0) return [...nodes, n]
  const next = nodes.slice()
  next[i] = n
  return next
}

const LABELS: Record<string, string> = {
  start: '开始', end: '结束', answer: '回答', llm: '大模型', 'http-request': '接口',
  code: '代码', 'if-else': '条件', 'knowledge-retrieval': '知识检索', 'template-transform': '模板',
  'question-classifier': '问题分类', 'variable-aggregator': '变量聚合', 'parameter-extractor': '参数提取',
  iteration: '迭代', loop: '循环', tool: '工具', 'assigner': '变量赋值',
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
