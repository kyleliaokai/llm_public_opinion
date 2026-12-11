import { describe, it, expect } from 'vitest'
import { mergeNode, typeLabel, formatOutput } from '../trace'
import { node } from './helpers'

describe('trace', () => {
  it('merges by id keeping start order', () => {
    const a = node('a', 'running'), b = node('b', 'running')
    expect(mergeNode(mergeNode([a, b], node('a', 'succeeded')), node('c', 'running')).map((n) => `${n.id}:${n.status}`))
      .toEqual(['a:succeeded', 'b:running', 'c:running'])
  })
  it('labels match the spec exactly; anything else shows the raw type', () => {
    const types = ['llm', 'code', 'http-request', 'if-else', 'assigner', 'variable-assigner', 'answer', 'start', 'knowledge-retrieval']
    expect(types.map(typeLabel)).toEqual(['大模型', '代码', '接口', '条件', '变量', '变量', '回复', '开始', '知识检索'])
    expect(['end', 'tool', 'template-transform', 'weird'].map(typeLabel)).toEqual(['end', 'tool', 'template-transform', 'weird'])
  })
  it('pretty-prints json outputs only', () => {
    expect(formatOutput('{"a":1}')).toEqual({ json: true, text: '{\n  "a": 1\n}' })
    expect(formatOutput('广东：2185')).toEqual({ json: false, text: '广东：2185' })
  })
})
