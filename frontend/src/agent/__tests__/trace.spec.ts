import { describe, it, expect } from 'vitest'
import { mergeNode, typeLabel, formatOutput } from '../trace'
import { node } from './helpers'

describe('trace', () => {
  it('merges by id keeping start order', () => {
    const a = node('a', 'running'), b = node('b', 'running')
    expect(mergeNode(mergeNode([a, b], node('a', 'succeeded')), node('c', 'running')).map((n) => `${n.id}:${n.status}`))
      .toEqual(['a:succeeded', 'b:running', 'c:running'])
  })
  it('labels', () => {
    expect([typeLabel('llm'), typeLabel('http-request'), typeLabel('if-else'), typeLabel('weird')]).toEqual(['大模型', '接口', '条件', 'weird'])
  })
  it('pretty-prints json outputs only', () => {
    expect(formatOutput('{"a":1}')).toEqual({ json: true, text: '{\n  "a": 1\n}' })
    expect(formatOutput('广东：2185')).toEqual({ json: false, text: '广东：2185' })
  })
})
