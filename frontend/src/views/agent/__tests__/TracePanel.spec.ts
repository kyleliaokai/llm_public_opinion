import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import type { TraceNode } from '@/api/agent'
import type { UiTurn } from '@/agent/reducer'
import TracePanel from '../TracePanel.vue'

function node(id: string, node_type: string, outputs: Record<string, string>): TraceNode {
  return { id, node_id: id, title: id, node_type, index: 1, status: 'succeeded', elapsed_s: 0.1, outputs }
}

function turn(nodes: TraceNode[]): UiTurn {
  return {
    key: 'k', id: 'm', query: '问', answer: '', files: [], feedback: null, status: 'succeeded', error: null,
    taskId: null, progress: null, startedAt: 0,
    trace: {
      message_id: 'm', conversation_id: 'c', workflow_run_id: 'w', query: '问', status: 'succeeded',
      elapsed_s: 11.6, total_tokens: 3461, nodes, created_at: '',
    },
  }
}

describe('TracePanel', () => {
  const nodes = [
    node('n-llm', 'llm', { text: '模型写的总结', finish_reason: 'stop' }),
    node('n-code', 'code', { today: '代码节点的输出' }),
  ]

  it('大模型节点不用点击就展开 text，代码节点默认收起', () => {
    const w = mount(TracePanel, { props: { turn: turn(nodes) } })
    expect(w.text()).toContain('模型写的总结')
    expect(w.text()).not.toContain('stop') // 大模型的其他字段只露出字段名
    expect(w.text()).not.toContain('代码节点的输出')
    expect(w.text()).toContain('11.6 s · 3,461 tokens')
  })

  it('点击行可以收起大模型节点、展开代码节点', async () => {
    const w = mount(TracePanel, { props: { turn: turn(nodes) } })
    const rows = w.findAll('button.row')
    await rows[0].trigger('click')
    await rows[1].trigger('click')
    expect(w.text()).not.toContain('模型写的总结')
    expect(w.text()).toContain('代码节点的输出')
  })
})
